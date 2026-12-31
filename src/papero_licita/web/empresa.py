"""O painel da empresa: contratos ganhos, licitações em disputa, documentos com validade, equipe e avisos."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import re
import secrets
import shutil
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

import requests
from fastapi import Body, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from .. import abertas, aditivo, atestados, balanco, cadastro, casa_pncp, concorrentes, gestao, indicadores, lance, nomes, ocr, orcamento, orgao, pagamentos, pca, pncp, precos, radar, raiox, ramo, reajuste, sancoes, vendas
from ..assunto import trocas
from ..contratos import CAMPOS, Indice, cnpj_valido, coletar
from ..habilitacao import TIPOS, rotulo
from . import copia, correio, integra, zap
from .banco import BRASILIA, Banco, SemSaldo, email_valido
from .config import Config
from .fila import Fila, resumir, titulo

log = logging.getLogger("papero")
ESQUEMA = """
create table if not exists zap_prazos(usuario integer not null references usuarios on delete cascade, chave text not null, quando real not null, primary key(usuario, chave));
create table if not exists empresas(id text primary key, conta integer not null references usuarios on delete cascade, cnpj text not null,
  nome text not null, criado real not null, lida real, unique(conta, cnpj));
create table if not exists carteira(id text primary key, empresa text not null references empresas on delete cascade, controle text not null,
  base text not null, termos text, termos_em real, leitura text not null default '', dados text not null default '{}',
  ajustes text not null default '{}', fora integer not null default 0, unique(empresa, controle));
create table if not exists papeis(id text primary key, empresa text not null references empresas on delete cascade, tipo text not null,
  nome text not null default '', validade text, criado real not null);
create table if not exists atestados(id text primary key, empresa text not null references empresas on delete cascade, dados text not null, arquivo text not null default '', contrato text not null default '', criado real not null);
create table if not exists mesa(analise text primary key references analises on delete cascade, empresa text references empresas on delete set null,
  decisao text not null default '', responsavel text not null default '', nota text not null default '', acompanha integer not null default 1,
  foto text, conferida real, mudou real);
create table if not exists avisos(id integer primary key, conta integer not null references usuarios on delete cascade, chave text not null,
  criado real not null, nivel text not null, titulo text not null, texto text not null, link text not null, lido integer not null default 0,
  enviado integer not null default 0, unique(conta, chave));
create table if not exists resolvidos(conta integer not null references usuarios on delete cascade, chave text not null, quem text not null, quando real not null, primary key(conta, chave));
create table if not exists atribuidos(empresa text not null references empresas on delete cascade, item text not null, email text not null, primary key(empresa, item));
create table if not exists equipe(conta integer not null references usuarios on delete cascade, email text not null, criado real not null, primary key(conta, email));
create table if not exists historico(id integer primary key, conta integer not null references usuarios on delete cascade, quando real not null, quem text not null, empresa text not null default '', fez text not null, link text not null default '');
create index if not exists historico_conta on historico(conta, id);
create table if not exists pedidos(id text primary key, contrato text not null references carteira on delete cascade, empresa text not null references empresas on delete cascade, desde text not null, dados text not null, criado real not null, mudou real not null, unique(contrato, desde));
create table if not exists vistas(empresa text not null references empresas on delete cascade, controle text not null, estado text not null, quem text not null default '', quando real not null, primary key(empresa, controle));
create table if not exists notas(id text primary key, contrato text not null references carteira on delete cascade, empresa text not null references empresas on delete cascade, numero text not null, dados text not null, criado real not null, unique(contrato, numero));
create table if not exists vigiados(empresa text not null references empresas on delete cascade, cnpj text not null, nome text not null, criado real not null, primary key(empresa, cnpj));
create table if not exists interessados(id integer primary key, quando real not null, nome text not null, contato text not null, cnpj text not null, recado text not null);
"""  # fmt: skip
# de que assunto é cada prazo da agenda: serve para cada pessoa da equipe cuidar de uma parte
ASSUNTOS = {"contratos": "Contratos e vigência", "pagamentos": "Pagamentos em atraso", "reajuste": "Reajuste", "documentos": "Certidões e documentos", "licitacoes": "Licitações e sessões", "esclarecimentos": "Perguntas ao órgão", "radar": "Radar"}
ASSUNTO_DE = {"contrato": "contratos", "acabou": "contratos", "conferir": "contratos", "garantia": "contratos", "aditivo": "contratos", "receber": "pagamentos", "sancao": "documentos", "reajuste": "reajuste", "cobrar": "reajuste", "papel": "documentos", "sessao": "licitacoes", "decidir": "licitacoes", "pedido": "esclarecimentos", "radar": "radar"}
# o que vai no papel timbrado e na assinatura dos ofícios
OFICIO = {"razao": 160, "cidade": 80, "uf": 2, "endereco": 200, "contato": 160, "assina": 120, "cargo": 120}
NOME_DECISAO = {"": "sem decisão", "vamos": "vamos disputar", "talvez": "em estudo", "nao": "não vamos"}
DECISOES = tuple(NOME_DECISAO)
NOME_MESA = {"decisao": "decisão", "responsavel": "responsável", "nota": "anotação", "acompanha": "mudanças no PNCP", "sessao": "data da disputa", "lance": "conta do preço mínimo"}
NOME_AJUSTE = {"fim": "fim da vigência", "reajuste": "data-base do reajuste", "garantia_ate": "garantia até", "vigente": "em vigor", "responsavel": "responsável", "nota": "anotação", "adit_base": "valor para o limite de aditivo", "adit_mais": "acréscimos já feitos", "adit_menos": "supressões já feitas", "prazo_pag": "dias para pagar", "juros": "juros ao mês no atraso (%)", "multa": "multa no atraso (%)", "ind_pag": "índice do atraso"}
AJUSTES = {"fim": "data", "reajuste": "data", "garantia_ate": "data", "vigente": "sim", "responsavel": "texto", "nota": "texto", "adit_base": "numero", "adit_mais": "numero", "adit_menos": "numero", "prazo_pag": "numero", "juros": "numero", "multa": "numero", "ind_pag": "texto"}
TETO = {"prazo_pag": 180, "juros": 20, "multa": 20}  # o que passa disso é erro de digitação
MAX_NOTAS = 20_000  # por empresa
PAPEIS = {"admin": "Administra", "edita": "Edita", "ve": "Só vê"}
# o que quem só vê pode mandar: sair, os próprios avisos, a própria saída da equipe
LIVRES = re.compile(r"/api/(?:sair|avisos|avisos/lidos|agenda|zap|analises/[\w-]+/email|equipe/aceitar|equipe/[^/]+@[^/]+)$")
HISTORICO_DIAS = 730
VISITAS = 300  # CNPJs preparados por noite, no máximo
MAX_LEITURAS = 150  # contratos em vigor lidos por empresa


def hoje() -> date:
    return datetime.now(BRASILIA).date()


def link_pncp(controle: str) -> str:
    m = re.fullmatch(r"(\d{14})-2-(\d{1,6})/(\d{4})", controle)
    return f"https://pncp.gov.br/app/contratos/{m[1]}/{m[3]}/{int(m[2])}" if m else ""


class Gestao:
    def __init__(self, banco: Banco, guarda: Path | None = None):
        self.indice: Indice | None = None  # quem abre é o Vigia
        self.banco, self.guarda = banco, guarda  # guarda: onde ficam os índices de reajuste já baixados
        with banco.abre() as b:
            for linha in ESQUEMA.split(";"):
                if linha.strip():
                    b.execute(linha)
            tem = {r["name"] for r in b.execute("pragma table_info(usuarios)")}
            for coluna in ("conta_de integer", "avisos integer not null default 1", "agenda text", "resumo_em real not null default 0", "zap text not null default ''", "zap_codigo text not null default ''", "zap_expira real not null default 0", "zap_em real not null default 0", "cuida text not null default '{}'"):
                if coluna.split()[0] not in tem:
                    b.execute("alter table usuarios add column " + coluna)
            for tabela, coluna in (("empresas", "radar text not null default '{}'"), ("empresas", "oficio text not null default '{}'"), ("empresas", "balanco text not null default '{}'"), ("mesa", "sessao text not null default ''"), ("avisos", "para text not null default ''"), ("equipe", "papel text not null default 'edita'"), ("equipe", "empresas text not null default ''"), ("avisos", "empresa text not null default ''"), ("mesa", "lance text not null default ''")):
                if coluna.split()[0] not in {r["name"] for r in b.execute(f"pragma table_info({tabela})")}:
                    b.execute(f"alter table {tabela} add column {coluna}")

    # --- quem é quem: o membro da equipe vê os dados da conta de quem o convidou
    def como_conta(self, u: dict) -> dict:
        """`papel`: o que a pessoa pode fazer. `so`: as únicas empresas que ela vê, ou None se vê todas."""
        u = {**u, "meu_id": u["id"], "meu_email": u["email"], "membro": False, "papel": "dono", "so": None}
        if u.get("conta_de"):
            with self.banco.ler() as b:
                d = b.execute("select * from usuarios where id=?", (u["conta_de"],)).fetchone()
                ainda = d and b.execute("select papel, empresas from equipe where conta=? and email=?", (d["id"], u["email"])).fetchone()
            if ainda:
                return {**dict(d), "meu_id": u["id"], "meu_email": u["email"], "membro": True, "avisos": u["avisos"],
                        "papel": ainda["papel"], "so": frozenset(json.loads(ainda["empresas"])) if ainda["empresas"] else None}
        return u

    def convites(self, email: str, uid: int) -> list[dict]:
        with self.banco.ler() as b:
            return [dict(r) for r in b.execute(
                "select e.conta, u.email de from equipe e join usuarios u on u.id=e.conta left join usuarios m on m.email=e.email where e.email=? and e.conta<>? and coalesce(m.conta_de,0)<>e.conta", (email, uid))]  # fmt: skip

    def equipe(self, conta: int) -> list[dict]:
        with self.banco.ler() as b:
            return [{"email": r["email"], "aceito": bool(r["conta_de"] == conta), "papel": r["papel"], "empresas": json.loads(r["empresas"] or "[]")} for r in b.execute(
                "select e.email, e.papel, e.empresas, m.conta_de from equipe e left join usuarios m on m.email=e.email where e.conta=? order by e.criado", (conta,))]  # fmt: skip

    def convidar(self, conta: int, email: str, limite: int, papel: str = "edita", empresas: list[str] = ()) -> bool:
        with self.banco.abre() as b:
            if b.execute("select count(*) from equipe where conta=? and email<>?", (conta, email)).fetchone()[0] + 1 >= limite:
                raise SemSaldo
            return b.execute("insert or ignore into equipe(conta,email,criado,papel,empresas) values(?,?,?,?,?)", (conta, email, time.time(), papel, json.dumps(empresas) if empresas else "")).rowcount > 0

    def mudar_papel(self, conta: int, email: str, papel: str, empresas: list[str]) -> bool:
        with self.banco.abre() as b:
            return b.execute("update equipe set papel=?, empresas=? where conta=? and email=?", (papel, json.dumps(empresas) if empresas else "", conta, email)).rowcount > 0

    # --- quem fez o quê
    def anotar(self, conta: int, quem: str, fez: str, empresa: str = "", link: str = "") -> None:
        with self.banco.abre() as b:
            b.execute("insert into historico(conta,quando,quem,empresa,fez,link) values(?,?,?,?,?,?)", (conta, time.time(), quem, empresa or "", fez[:400], link))

    def historico(self, u: dict, link: str = "", antes: int = 0, n: int = 100) -> list[dict]:
        with self.banco.ler() as b:
            so = "" if u["so"] is None else f" and empresa in ({','.join('?' * len(u['so']))})"
            return [dict(r) for r in b.execute(f"select id, quando, quem, empresa, fez, link from historico where conta=? and (?='' or link=?) and (?=0 or id<?){so} order by id desc limit ?",
                                              (u["id"], link, link, antes, antes, *(u["so"] or ()), n))]  # fmt: skip

    def desligar(self, conta: int, email: str) -> None:
        with self.banco.abre() as b:
            b.execute("delete from equipe where conta=? and email=?", (conta, email))
            b.execute("update usuarios set conta_de=null where email=? and conta_de=?", (email, conta))

    def aceitar(self, uid: int, email: str, conta: int) -> bool:
        with self.banco.abre() as b:
            if not b.execute("select 1 from equipe where conta=? and email=?", (conta, email)).fetchone():
                return False
            # quem já lidera uma equipe não some dentro de outra
            if b.execute("select 1 from usuarios where conta_de=?", (uid,)).fetchone():
                return False
            b.execute("update usuarios set conta_de=? where id=?", (conta, uid))
            return True

    # --- empresas
    def empresas(self, conta: int, so: frozenset | None = None) -> list[dict]:
        with self.banco.ler() as b:
            return [dict(r) for r in b.execute("select * from empresas where conta=? order by criado", (conta,)) if so is None or r["id"] in so]

    def pode_ver(self, a: dict | None, u: dict) -> bool:
        """A análise é da conta e de uma empresa que a pessoa vê. Sem empresa definida, só quem vê todas."""
        if not a or a["usuario"] != u["id"]:
            return False
        if u["so"] is None:
            return True
        with self.banco.ler() as b:
            r = b.execute("select coalesce((select empresa from mesa where analise=?), (select empresa from carteira where leitura=?)) e", (a["id"], a["id"])).fetchone()
        return r["e"] in u["so"]

    def nova_empresa(self, conta: int, cnpj: str, nome: str, limite: int) -> str:
        with self.banco.abre() as b:
            if e := b.execute("select id from empresas where conta=? and substr(cnpj,1,8)=?", (conta, cnpj[:8])).fetchone():
                return e["id"]
            if b.execute("select count(*) from empresas where conta=?", (conta,)).fetchone()[0] >= limite:
                raise SemSaldo
            i = secrets.token_urlsafe(9)
            b.execute("insert into empresas(id,conta,cnpj,nome,criado) values(?,?,?,?,?)", (i, conta, cnpj, nome[:160], time.time()))
            return i

    def apagar_empresa(self, i: str) -> list[str]:
        with self.banco.abre() as b:
            ls = [r["leitura"] for r in b.execute("select leitura from carteira where empresa=? and leitura<>''", (i,))]
            b.execute("delete from empresas where id=?", (i,))
            return ls

    # --- contratos
    def guardar_contratos(self, empresa: str, linhas: list[dict]) -> None:
        with self.banco.abre() as b:
            for c in linhas:
                b.execute("insert into carteira(id,empresa,controle,base) values(?,?,?,?) on conflict(empresa,controle) do update set base=excluded.base",
                          (secrets.token_urlsafe(9), empresa, c["controle"], json.dumps(c, ensure_ascii=False)))  # fmt: skip

    def campos(self, tabela: str, i: str, **v) -> None:
        assert tabela in ("carteira", "mesa", "empresas", "papeis", "usuarios")
        chave = "analise" if tabela == "mesa" else "id"
        with self.banco.abre() as b:
            b.execute(f"update {tabela} set {', '.join(k + '=?' for k in v)} where {chave}=?", (*v.values(), i))

    def contratos(self, empresa: str, dia: date | None = None) -> list[dict]:
        with self.banco.ler() as b:
            rs = b.execute("select * from carteira where empresa=?", (empresa,)).fetchall()
        return [abrir_contrato(dict(r), dia or hoje()) for r in rs]

    def radar(self, empresa: str) -> dict:
        with self.banco.ler() as b:
            r = b.execute("select radar from empresas where id=?", (empresa,)).fetchone()
        return json.loads(r["radar"]) if r else {}

    # --- pedidos ao órgão
    def pedidos(self, empresa: str) -> list[dict]:
        with self.banco.ler() as b:
            rs = b.execute("select * from pedidos where empresa=? order by criado desc", (empresa,)).fetchall()
        return [{**json.loads(r["dados"]), "id": r["id"], "contrato": r["contrato"], "desde": r["desde"], "criado": r["criado"], "mudou": r["mudou"]} for r in rs]

    def com_pedidos(self, empresa: str, cs: list[dict]) -> None:
        ps = self.pedidos(empresa)
        for c in cs:
            c["pedidos"] = [p for p in ps if p["contrato"] == c["id"]]

    # --- notas a receber
    def notas(self, empresa: str) -> list[dict]:
        with self.banco.ler() as b:
            rs = b.execute("select * from notas where empresa=? order by criado", (empresa,)).fetchall()
        return [{**json.loads(r["dados"]), "id": r["id"], "contrato": r["contrato"], "numero": r["numero"]} for r in rs]

    def com_notas(self, empresa: str, cs: list[dict], dia: date) -> None:
        """Em cada contrato, quanto há em atraso e a nota mais antiga."""
        por: dict[str, list[dict]] = {}
        for n in self.notas(empresa):
            por.setdefault(n["contrato"], []).append(n)
        for c in cs:
            if ns := por.get(c["id"]):
                c["receber"] = {**pagamentos.resumir(ns, dia), "desde": min((n["vencimento"] for n in ns if pagamentos.situacao(n, dia)["estado"] == "atrasada"), default=None)}

    def vigiados(self, empresa: str) -> list[dict]:
        with self.banco.ler() as b:
            return [dict(r) for r in b.execute("select cnpj, nome from vigiados where empresa=? order by nome", (empresa,))]

    def sancoes(self, e: dict, dia: date) -> list[dict]:
        """As sanções em vigor da empresa e dos parceiros que ela pôs na lista."""
        if not self.indice:
            return []
        quem = [{"cnpj": e["cnpj"], "nome": e["nome"], "propria": True}, *({**p, "propria": False} for p in self.vigiados(e["id"]))]
        achou = sancoes.procurar(self.indice, [q["cnpj"] for q in quem], dia)
        return [{**q, "sancoes": achou.get(q["cnpj"], [])} for q in quem]

    def balanco(self, empresa: str) -> dict:
        with self.banco.ler() as b:
            r = b.execute("select balanco from empresas where id=?", (empresa,)).fetchone()
        return json.loads(r["balanco"]) if r else {}

    # --- documentos
    def papeis(self, empresa: str) -> list[dict]:
        with self.banco.ler() as b:
            rs = [dict(r) for r in b.execute("select * from papeis where empresa=? order by validade is null, validade", (empresa,))]
        return [{**r, "rotulo": rotulo(r["tipo"]) + (f" ({r['nome']})" if r["nome"] else "")} for r in rs]

    def novo_papel(self, empresa: str, tipo: str, nome: str, validade: str | None, trocar: str = "") -> str:
        i = secrets.token_urlsafe(9)
        with self.banco.abre() as b:
            if trocar:
                b.execute("delete from papeis where id=? and empresa=?", (trocar, empresa))
            b.execute("insert into papeis values(?,?,?,?,?,?)", (i, empresa, tipo, nome[:120], validade, time.time()))
        return i

    # --- atestados
    def atestados(self, empresa: str) -> list[dict]:
        with self.banco.ler() as b:
            rs = b.execute("select * from atestados where empresa=? order by criado desc", (empresa,)).fetchall()
        return [{**json.loads(r["dados"]), "id": r["id"], "arquivo": bool(r["arquivo"]), "contrato": r["contrato"]} for r in rs]

    # --- licitações
    def licitacoes(self, conta: int, empresa: str | None = None, papeis: list[dict] | None = None, dia: date | None = None) -> list[dict]:
        dia = dia or hoje()
        with self.banco.ler() as b:
            rs = b.execute("""select a.id, a.nome, a.estado, a.erro, a.criado, a.resumo, a.marcas, a.endereco, m.empresa, m.decisao, m.responsavel, m.nota,
                m.acompanha, m.conferida, m.mudou, m.sessao informada, m.lance from analises a left join mesa m on m.analise=a.id
                where a.usuario=? and a.estado not in ('apagada','recebendo') and a.endereco not like 'contrato:%' order by a.criado desc limit 1000""", (conta,)).fetchall()  # fmt: skip
        out = []
        for r in rs:
            if empresa and r["empresa"] not in (empresa, None):
                continue
            x = {**dict(r), "resumo": json.loads(r["resumo"]), "marcas": json.loads(r["marcas"]), "decisao": r["decisao"] or "", "responsavel": r["responsavel"] or "", "nota": r["nota"] or "", "lance": json.loads(r["lance"]) if r["lance"] else None}
            x["sessao"], x["o_que"], x["outra_data"] = gestao.data_da_disputa(x["resumo"], dia)
            if x["informada"]:  # a pessoa corrigiu, ou o edital avulso não dizia
                x["sessao"], x["o_que"], x["outra_data"] = x["informada"], "Sessão em", None
            x["limite_pedido"] = d.isoformat() if (d := reajuste.limite_pedido(x["sessao"])) else None
            x["tipos"] = x["resumo"].get("tipos") or []
            x["pncp"] = bool(x.pop("endereco"))
            x["acompanha"] = bool(x["pncp"] and x["acompanha"])
            if papeis is not None:
                x["cruzado"] = gestao.cruzar(x["tipos"], papeis, gestao.dia(x["sessao"]), dia)
            out.append(x)
        return out

    # --- agenda e avisos
    def estimar(self, cs: list[dict], dia: date) -> None:
        """Põe em cada contrato que fez ano sem reajuste quanto isso daria por mês, pelo índice lido nele ou pelo IPCA."""
        series: dict[str, dict | None] = {}
        for c in cs:
            c["mao"] = raiox.mao_de_obra(c)
            if not self.guarda or not c["eh_contrato"] or c["termos"] is None and not c["manual"] or c["s"]["estado"] != "vigente" or not raiox.fez_ano(c["s"], dia):
                continue
            lido = c["dados"].get("reajuste") or ""
            if lido and lido not in reajuste.SERIES:
                continue  # índice que não calculamos: melhor não dizer um número
            k = lido or "IPCA"
            if k not in series:
                series[k] = reajuste.guardada(k, self.guarda)
            if e := raiox.estimar(c, c["s"], series[k], dia):
                c["estimativa"] = {**e, "indice": k, "lido": bool(lido)}

    def itens(self, conta: int, so: frozenset | None = None) -> list[dict]:
        """A agenda de todas as empresas que a pessoa vê, sem o que já foi resolvido."""
        out, es = {}, self.empresas(conta, so)
        for e in es:
            for i in self.agenda(conta, e["id"]):  # licitação sem empresa definida aparece em todas
                if not i["resolvido"] and i["chave"] not in out:
                    out[i["chave"]] = {**i, "empresa": e["nome"], "titulo": (e["nome"] + ": " if len(es) > 1 else "") + i["titulo"]}
        return list(out.values())

    def agenda(self, conta: int, empresa: str, dia: date | None = None) -> list[dict]:
        dia = dia or hoje()
        papeis = self.papeis(empresa)
        cs = [c for c in self.contratos(empresa, dia) if not c["fora"]]
        self.estimar(cs, dia)
        self.com_pedidos(empresa, cs)
        self.com_notas(empresa, cs, dia)
        for c in cs:
            c["limite"] = aditivo.limite(c, c["termos"], c["ajustes"]) if c["s"]["estado"] == "vigente" else None
        lics = self.licitacoes(conta, empresa, papeis, dia)
        e = next((e for e in self.empresas(conta) if e["id"] == empresa), None)
        itens = gestao.agenda(cs, papeis, lics, dia, self.radar(empresa).get("segue"), self.sancoes(e, dia) if e else [])
        with self.banco.ler() as b:
            feitos = {r["chave"] for r in b.execute("select chave from resolvidos where conta=?", (conta,))}
            dados = {r["item"]: r["email"] for r in b.execute("select item, email from atribuidos where empresa=?", (empresa,))}
            cuida = json.loads(b.execute("select cuida from usuarios where id=?", (conta,)).fetchone()["cuida"])
        do_caso = {c["id"]: c["ajustes"].get("responsavel") for c in cs} | {x["id"]: x["responsavel"] for x in lics}
        da_equipe = set(self.pessoas(conta, empresa))
        for i in itens:
            i["resolvido"] = i["chave"] in feitos
            # vale quem foi posto no prazo; depois, no contrato ou licitação; depois, quem cuida do assunto
            quem = next((q for q in (dados.get(i["item"]), do_caso.get(i["item"].split(":", 1)[1]), cuida.get(ASSUNTO_DE[i["tipo"]])) if q), "")
            i["responsavel"], i["para"] = quem, quem if quem in da_equipe else ""
        return itens

    def pessoas(self, conta: int, empresa: str) -> list[str]:
        """E-mail de quem criou a conta e de quem aceitou o convite e vê esta empresa."""
        with self.banco.ler() as b:
            dono = b.execute("select email from usuarios where id=?", (conta,)).fetchone()["email"]
        return [dono, *(p["email"] for p in self.equipe(conta) if p["aceito"] and (not p["empresas"] or empresa in p["empresas"]))]

    def avisar(self, conta: int, chave: str, nivel: str, titulo: str, texto: str, link: str, enviado: bool = False, empresa: str = "", para: str = "") -> None:
        with self.banco.abre() as b:
            b.execute("insert or ignore into avisos(conta,chave,criado,nivel,titulo,texto,link,enviado,empresa,para) values(?,?,?,?,?,?,?,?,?,?)",
                      (conta, chave, time.time(), nivel, titulo[:300], texto[:1500], link, int(enviado), empresa or "", para))  # fmt: skip

    def avisar_da_agenda(self, conta: int, empresa: str, primeira: bool = False) -> None:
        """Cada prazo avisa uma vez por faixa (120, 60, 30 e 15 dias, por exemplo), não todo dia."""
        es = self.empresas(conta)
        de = next((e["nome"] + ": " for e in es if e["id"] == empresa), "") if len(es) > 1 else ""
        for i in self.agenda(conta, empresa):
            if i["faixa"] and not i["resolvido"]:
                self.avisar(conta, f"{i['chave']}:{i['faixa']}", i["nivel"], de + i["titulo"], i["texto"], i["link"], enviado=primeira, empresa=empresa, para=i["para"])

    def novidades(self, conta: int, so: frozenset | None = None) -> list[dict]:
        """Só o que veio de fora: licitação nova, mudança em licitação ou contrato. Os prazos já estão na agenda."""
        with self.banco.ler() as b:
            return [dict(r) for r in b.execute("select id,criado,nivel,titulo,texto,link,empresa from avisos where conta=? and lido=0 and (chave like 'mudou:%' or chave like 'termo:%' or chave like 'novas:%' or chave like 'gancho:%') order by criado desc limit 50", (conta,)) if so is None or r["empresa"] in so]  # fmt: skip


def abrir_contrato(r: dict, dia: date) -> dict:
    base, ajustes = json.loads(r["base"]), json.loads(r["ajustes"])
    termos = json.loads(r["termos"]) if r["termos"] else None
    dados = json.loads(r["dados"])
    ate = base.get("assinatura") or base.get("inicio") or ""
    if dados.get("data_base", "") > ate:  # orçamento depois da assinatura é erro de digitação do contrato
        dados.pop("data_base")
    do_edital = not dados.get("data_base") and (dados.get("orcamento") or {}).get("data")
    if do_edital:
        dados["data_base"] = do_edital
    dados["base_onde"] = f"data do orçamento, lida no {'edital' if do_edital else 'contrato'}" if dados.get("data_base") else ""
    # a data-base lida no contrato vale como sugestão; o que a pessoa informou vale mais
    para = {**({"reajuste": dados["data_base"]} if dados.get("data_base") else {}), **{k: v for k, v in ajustes.items() if v}}
    s = gestao.situacao(base, termos if r["controle"].startswith("manual:") is False else [], para, dia)
    if s["reajuste"] and dados.get("data_base") and not ajustes.get("reajuste"):
        s["reajuste"]["base"] = dados["base_onde"]
    if base.get("orgao"):  # as telas, os avisos e os ofícios usam o nome como se escreve
        base["orgao"] = nomes.orgao(base["orgao"], base.get("uf"))
    return {**base, "id": r["id"], "empresa": r["empresa"], "s": s, "termos": termos, "termos_em": r["termos_em"], "ajustes": ajustes, "dados": dados,
            "leitura": r["leitura"], "fora": bool(r["fora"]), "manual": r["controle"].startswith("manual:"), "eh_contrato": gestao.eh_contrato(base), "pncp": link_pncp(r["controle"])}  # fmt: skip


DE_PRAZO = {"contrato", "garantia", "papel", "pedido", "sessao"}  # o que tem dia certo e se perde


def resumo_da_semana(itens: list[dict]) -> tuple[str, str, str, str] | None:
    """Empresa, o que mais pesa, quantos outros e para onde o botão leva. O reajuste com valor vem na frente."""
    ls = [i for i in itens if i["nivel"] != "previsto" or i["tipo"] == "reajuste"]
    if not ls:
        return None
    p = max(ls, key=lambda i: (i.get("mes") or 0, i["nivel"] == "urgente", -(i["dias"] if i["dias"] is not None else 999)))
    n = len(ls) - 1
    texto = p["titulo"].removeprefix(p["empresa"] + ": ") + ". " + (f"Seriam cerca de {gestao.reais(p['mes'])} a mais por mês, se o valor se dividir por igual. O ofício está no painel." if p.get("mes") else gestao.encurtar(p["texto"], 220))
    return p["empresa"], texto, "nenhum outro aviso" if not n else "mais 1 aviso" if n == 1 else f"mais {n} avisos", p["link"]


# --- em segundo plano
class Vigia:
    """Mantém o índice em dia, confere aditivos, lê contratos, vigia licitações e manda o resumo por e-mail."""

    PASSO = 600

    def __init__(self, cfg: Config, banco: Banco, fila: Fila, gestao_: Gestao):
        self.cfg, self.banco, self.fila, self.g = cfg, banco, fila, gestao_
        ligado = cfg.contratos and cfg.contratos != "nao"
        self.indice = Indice(Path(cfg.contratos)) if ligado and (not cfg.local or Path(cfg.contratos).exists()) else None
        self.g.indice = self.indice
        self._trazendo: dict[str, threading.Lock] = {}  # uma ida ao PNCP por CNPJ de cada vez
        self._aquece = ThreadPoolExecutor(1, thread_name_prefix="aquece")
        self._aquecido: date | None = None
        self._sancao_em = self._visitas_em = 0.0
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="empresa")
        self._leituras = ThreadPoolExecutor(1, thread_name_prefix="leitura")
        self.ja = ThreadPoolExecutor(1, thread_name_prefix="leitura-pedida")  # quem clicou não espera a fila
        self._radar = ThreadPoolExecutor(1, thread_name_prefix="radar")
        self._no_radar: set[str] = set()
        self._nos_orgaos: set[str] = set()  # órgãos com o raio-x sendo montado
        self._no_edital: set[str] = set()  # contratos com a data do orçamento sendo procurada
        self._precos = ThreadPoolExecutor(2, thread_name_prefix="precos")
        self._nos_precos: set[str] = set()
        self._sem_preco: dict[str, tuple[float, int]] = {}  # buscas que terminaram com falha: não insiste a cada consulta da tela
        self._fim = threading.Event()
        self._consulta = threading.Lock()  # contratos e licitações abertas dividem o mesmo limite de pedidos do PNCP
        self._em_curso: dict[str, dict] = {}
        self.integra = integra.Integra(banco)
        self.planos_em: dict[str, float] = {}
        self._cruzados: dict[str, tuple[tuple, dict | None]] = {}
        self._economica: dict[str, tuple[tuple, tuple]] = {}

    def _preparar(self) -> None:
        """O que a primeira tela do dia não deve esperar."""
        try:
            self.indice.peso()
            self.indice.preparar_busca()
        except Exception:
            log.exception("preparo da busca")

    def comecar(self) -> None:
        threading.Thread(target=self._ronda, daemon=True).start()
        if self.indice and not self.cfg.local:
            threading.Thread(target=self._indexar, daemon=True).start()
            threading.Thread(target=self._preparar, daemon=True).start()
            threading.Thread(target=self._colher, daemon=True).start()

    def chave_orgao(self, cnpj: str) -> str:
        return f"orgao:{cnpj}:{hoje()}"

    def fazer_orgao(self, cnpj: str) -> dict:
        x = orgao.raio(self.indice.do_orgao(cnpj), hoje())
        self.indice.por_no_cofre(self.chave_orgao(cnpj), x)
        return json.loads(json.dumps(x))

    def montar_orgao(self, cnpj: str) -> None:
        """Em segundo plano: um órgão grande leva alguns segundos."""
        if cnpj in self._nos_orgaos:
            return
        self._nos_orgaos.add(cnpj)

        def faz() -> None:
            try:
                self.fazer_orgao(cnpj)
            except Exception:
                log.exception("raio-x do órgão")
            finally:
                self._nos_orgaos.discard(cnpj)

        self._aquece.submit(faz)

    def parar(self) -> None:
        self._fim.set()
        for p in (self.pool, self._leituras, self.ja, self._radar, self._precos, self._aquece):
            p.shutdown(wait=False, cancel_futures=True)

    def progresso(self, empresa: str) -> dict | None:
        return self._em_curso.get(empresa)

    def por_empresa(self, empresa: str, primeira: bool = False) -> None:
        self._em_curso[empresa] = {"feitos": 0, "total": 0, "fila": bool(self._em_curso)}
        self.pool.submit(self._sincronizar, empresa, primeira)

    def _sincronizar(self, empresa: str, primeira: bool = False) -> None:
        try:
            with self.banco.ler() as b:
                e = b.execute("select * from empresas where id=?", (empresa,)).fetchone()
            if not e:
                return
            self._em_curso[empresa] = {"feitos": 0, "total": 0}
            if self.indice:
                self.g.guardar_contratos(empresa, self.indice.do_fornecedor(e["cnpj"]))
            cs = [c for c in self.g.contratos(empresa) if not c["manual"] and c["eh_contrato"]]
            ordem = {"vigente": 0, "a_iniciar": 1, "incerto": 0, "sem_data": 2, "encerrado": 3, "rescindido": 4}
            cs.sort(key=lambda c: (ordem[c["s"]["estado"]], str(c["s"]["fim"])))
            self._em_curso[empresa] = {"feitos": 0, "total": len(cs)}
            falhou = 0
            for n, c in enumerate(cs if self.indice else []):
                if self._fim.is_set():
                    return
                # contrato acabado há muito tempo quase não muda: confere uma vez por semana
                velho = c["s"]["estado"] in ("encerrado", "rescindido") and (c["s"]["dias"] or 0) < -120
                prazo = (7 * 24 if velho else 20) * 3600
                ts, quando = self.indice.termos(c["controle"], prazo)
                falhou += time.time() - quando > prazo + 60  # o PNCP não respondeu: veio o que havia, ou nada
                if ts is not None:
                    if c["termos"] is not None:
                        ja = {t.get("sequencialTermoContrato") for t in c["termos"]}
                        for t in ts:
                            if t.get("sequencialTermoContrato") not in ja:
                                texto = " ".join(str(t.get("informativoObservacao") or t.get("objetoTermoContrato") or "").split())[:400]
                                self.g.avisar(e["conta"], f"termo:{c['id']}:{t.get('sequencialTermoContrato')}", "atento",
                                              f"{t.get('tipoTermoContratoNome') or 'Termo novo'} no contrato com {c['orgao']}", texto, f"/contratos/{c['id']}", empresa=empresa)  # fmt: skip
                    self.g.campos("carteira", c["id"], termos=json.dumps(ts, ensure_ascii=False), termos_em=quando)
                self._em_curso[empresa] = {"feitos": n + 1, "total": len(cs)}
            # com falha, a ronda volta em 1 hora em vez de 20; o que já foi conferido vem do cache
            self.g.campos("empresas", empresa, lida=time.time() - (19 * 3600 if falhou else 0))
            self.g.avisar_da_agenda(e["conta"], empresa, primeira)
            for c in [c for c in self.g.contratos(empresa) if c["leitura"] and c["s"]["reajuste"] and not c["manual"] and not c["fora"] and "orcamento" not in c["dados"] and not c["dados"].get("data_base")][:MAX_LEITURAS]:
                self._leituras.submit(self.achar_orcamento, c["id"])
            for c in [c for c in self.g.contratos(empresa) if c["eh_contrato"] and not c["manual"] and not c["leitura"] and not c["fora"] and c["s"]["estado"] in ("vigente", "a_iniciar", "incerto")][:MAX_LEITURAS]:
                self._leituras.submit(self.ler_contrato, c["id"], e["conta"])
        except Exception:
            log.exception("empresa %s", empresa)
        finally:
            self._em_curso.pop(empresa, None)

    def conferir_radar(self, empresa: str, controles: list[str], planos: list[tuple[str, dict]] = ()) -> None:
        """Busca os aditivos dos contratos mais próximos do fim, para não apontar o que já foi prorrogado, e o
        que o plano anual do órgão prevê."""
        def plano(x):
            if self._fim.is_set():
                return
            try:
                self.indice.por_no_cofre(x[0], pca.previsto(self.indice, x[1], [radar._casa(p) for p in x[1]["achou"]], hoje()))
            except Exception:
                log.exception("plano anual %s", x[0])

        def vai():
            try:
                for c in controles:
                    if self._fim.is_set():
                        return
                    self.indice.termos(c, 7 * 24 * 3600)
                with ThreadPoolExecutor(3) as ex:
                    list(ex.map(plano, planos))
            finally:
                self._no_radar.discard(empresa)

        if empresa not in self._no_radar:
            self._no_radar.add(empresa)
            self._radar.submit(vai)

    def ler_precos(self, chave: str, compras: list[str], palavras: list[str]) -> None:
        casos = [radar._casa(p) for p in palavras]

        def um(c):
            if not self._fim.is_set():
                r = precos.ler_compra(self.indice, c, casos)
                self.indice.por_no_cofre(f"preco:{chave}:{c}", r) if r is not None else falhou.append(c)

        falhou: list[str] = []

        def vai():
            try:
                with ThreadPoolExecutor(4) as ex:
                    list(ex.map(um, compras))
            except Exception:
                log.exception("preços")
            finally:
                self._sem_preco[chave] = (time.time(), len(falhou))
                self._nos_precos.discard(chave)

        if chave not in self._nos_precos:
            self._nos_precos.add(chave)
            self._precos.submit(vai)

    def ler_contrato(self, i: str, conta: int) -> str | None:
        """Baixa e lê o contrato assinado. O resultado abre na mesma tela da análise de edital."""
        with self.banco.ler() as b:
            c = b.execute("select controle, leitura from carteira where id=?", (i,)).fetchone()
        if not c or c["leitura"] or c["controle"].startswith("manual:"):  # à mão, só lê o que a pessoa enviar
            return c and c["leitura"]
        a = self.banco.nova(conta, "Contrato")
        with self.banco.abre() as b:  # a fila e o clique podem chegar juntos
            minha = b.execute("update carteira set leitura=? where id=? and leitura=''", (a, i)).rowcount
        if not minha:
            self.fila.remover(a)
            return None
        (self.fila.pasta(a) / "pacote").mkdir(parents=True)
        self.banco.iniciar(a, None, "contrato:" + c["controle"])
        self.fila._auditar(a)
        x = self.banco.analise(a)
        if x and x["estado"] == "pronta":
            self._guarda_leitura(i, x["resumo"])
        self.achar_orcamento(i)
        return a

    def _guarda_leitura(self, i: str, resumo: str) -> None:
        """O que foi lido no contrato, sem perder a data do orçamento já achada no edital."""
        with self.banco.ler() as b:
            r = b.execute("select dados from carteira where id=?", (i,)).fetchone()
        antes = json.loads(r["dados"]) if r else {}
        self.g.campos("carteira", i, dados=json.dumps({**json.loads(resumo), **({"orcamento": antes["orcamento"]} if "orcamento" in antes else {})}, ensure_ascii=False))

    def achar_orcamento(self, i: str) -> None:
        """A data do orçamento, no edital publicado: é dela que a lei conta o ano do reajuste. Procura uma vez só."""
        self._no_edital.add(i)
        try:
            with self.banco.ler() as b:
                r = b.execute("select controle, base, dados from carteira where id=?", (i,)).fetchone()
            if not r or r["controle"].startswith("manual:") or not self.indice or self._fim.is_set():
                return
            c, dados = json.loads(r["base"]), json.loads(r["dados"])
            ate = gestao.dia(c.get("assinatura") or c.get("inicio"))
            compra = (self.indice.um(r["controle"]) or {}).get("compra") or ""
            if dados.get("data_base") or "orcamento" in dados or not ate:
                return
            achou = None
            if compra:
                chave = f"orcamento:{compra}"
                guardado = self.indice.no_cofre([chave], 90 * 24 * 3600).get(chave)
                achou = guardado if guardado is not None else orcamento.procurar(compra, ate) or {}
                if guardado is None:
                    self.indice.por_no_cofre(chave, achou)
            with self.banco.ler() as b:  # a leitura do contrato pode ter terminado no meio
                r = b.execute("select dados from carteira where id=?", (i,)).fetchone()
            if r:
                self.g.campos("carteira", i, dados=json.dumps({**json.loads(r["dados"]), "orcamento": achou or {}}, ensure_ascii=False))
        except OSError:
            pass  # sem resposta do PNCP: tenta de novo quando a conta for aberta
        except Exception:
            log.exception("data do orçamento %s", i)
        finally:
            self._no_edital.discard(i)

    def ler_avulso(self, a: str, contrato: str = "") -> None:
        """Lê um contrato enviado pela pessoa. Com `contrato`, a leitura passa a valer para ele."""
        self.fila._auditar(a)
        x = self.banco.analise(a)
        if not contrato or not x:
            return
        with self.banco.ler() as b:
            c = b.execute("select leitura from carteira where id=?", (contrato,)).fetchone()
        if x["estado"] != "pronta" or not c:
            return
        self.g.campos("carteira", contrato, leitura=a)
        self._guarda_leitura(contrato, x["resumo"])
        if c["leitura"] and c["leitura"] != a:
            self.fila.remover(c["leitura"])

    # --- licitações acompanhadas
    def conferir(self, i: str) -> list[str]:
        """Compara a publicação de agora com a que foi analisada. Se mudou, relê tudo e avisa."""
        a = self.banco.analise(i)
        with self.banco.ler() as b:
            m = b.execute("select * from mesa where analise=?", (i,)).fetchone()
        if not a or not m or a["estado"] != "pronta" or not a["endereco"]:
            return []
        pacote = self.fila.pasta(i) / "pacote"
        if m["foto"]:
            antes = json.loads(m["foto"])
        else:
            p = json.loads((pacote / "processo.json").read_text(encoding="utf-8"))
            antes = pncp.foto(p["contratacao"], p["arquivos"])
        depois = pncp.foto(*pncp.consultar(a["endereco"]))
        mudou = pncp.diferencas(antes, depois)
        if mudou:
            resumo, trocou = "", antes["arquivos"] != depois["arquivos"]
            try:  # mesmo que só a data mude: a análise guarda os dados da publicação
                n = self._reler(i, a)["mudancas"]
                if trocou:
                    resumo = f" Arquivos relidos: {n} {'mudança' if n == 1 else 'mudanças'} com efeito provável." if n else " Arquivos relidos, sem mudança com efeito provável localizada; confira os arquivos novos."
            except Exception:
                log.exception("releitura %s", i)
                resumo = " Não foi possível reler os arquivos: a análise mostrada é da versão anterior."
            marca = hashlib.sha256(json.dumps(depois, sort_keys=True).encode()).hexdigest()[:16]
            self.g.avisar(a["usuario"], f"mudou:{i}:{marca}", "urgente", "Mudou: " + gestao.encurtar(a["nome"]), ". ".join(mudou) + "." + resumo, f"/a/{i}", empresa=m["empresa"])
            self.g.campos("mesa", i, mudou=time.time())
        self.g.campos("mesa", i, foto=json.dumps(depois, ensure_ascii=False), conferida=time.time())
        return mudou

    def _reler(self, i: str, a: dict) -> dict:
        """Baixa a versão nova ao lado da atual, guarda o que saiu como versão antiga e só então troca."""
        pasta = self.fila.pasta(i)
        nova = pasta / "nova"
        shutil.rmtree(nova, ignore_errors=True)
        try:
            if not pncp.baixar(a["endereco"], nova / "pacote", self.cfg.max_pacote):
                raise ValueError("sem arquivos")
            h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            tem = {h(p) for p in (nova / "pacote").iterdir() if p.name != "processo.json"}
            sairam = [p for p in sorted((pasta / "pacote").iterdir()) if p.name != "processo.json" and h(p) not in tem]
            for n, p in enumerate(sairam):  # "000_" vem antes de "00_": é a versão mais velha
                limpo = re.sub(r"^(000_)?(\d\d_)+", "", p.name)
                shutil.copy(p, nova / "pacote" / f"000_{n:02}_{limpo}")
            rel = self.fila.ler(a, nova / "pacote", nova)
            if all(d["erro"] for d in rel["documentos"] if not d["nome"].startswith("000_")):
                raise ValueError("nenhum arquivo novo pôde ser lido")
            for nome in ("pacote", "pdf", "relatorio.json"):
                velho = pasta / nome
                shutil.rmtree(velho, ignore_errors=True) if velho.is_dir() else velho.unlink(missing_ok=True)
                (nova / nome).rename(velho)
            shutil.rmtree(pasta / "folhas", ignore_errors=True)
            for nome in ("marcado.pdf", "marcado.zip"):
                (pasta / nome).unlink(missing_ok=True)
            r = resumir(rel)
            self.banco.estado(i, "pronta", nome=titulo(rel), resumo=r)
            return r
        finally:
            shutil.rmtree(nova, ignore_errors=True)

    def _ronda(self) -> None:
        while not self._fim.is_set():
            for passo in (self._indices, self._licitacoes, self._empresas, self._webhooks, self._emails, self._zaps, self._zaps_de_prazo, self.varrer_atestados, self._sancoes, self._copia, self._planos_vencidos, self._madrugada):
                if self._fim.is_set():
                    return
                try:
                    passo()
                except Exception:
                    log.exception("ronda %s", passo.__name__)
            self._fim.wait(self.PASSO)

    # --- consulta por CNPJ
    def raio_x(self, n: str, dia: date) -> tuple[dict, list[dict], list[dict], dict]:
        """Vai ao PNCP e devolve a fonte, todos os contratos, os em vigor e os aditivos dos maiores. Dois pedidos do
        mesmo CNPJ ao mesmo tempo viram uma ida só: o segundo espera e lê o que o primeiro guardou."""
        with self._trazendo.setdefault(n, threading.Lock()):
            fonte = vendas.trazer(self.indice, n)
            todos = self.indice.do_fornecedor(n)
            cs = raiox.em_vigor(todos, dia)
            cand = [c["controle"] for c in raiox.candidatos(cs, dia)]
            with ThreadPoolExecutor(4) as varios:
                termos = dict(zip(cand, varios.map(lambda k: self.indice.termos(k, vendas.VALE)[0], cand)))
        if len(self._trazendo) > 5000:
            self._trazendo.clear()
        return fonte, todos, cs, termos

    def ramo(self, n: str, dia: date) -> dict:
        cs = [c for c in self.indice.do_fornecedor(n) if not c.get("receita")]
        chave = f"ramo:{n}:{dia}:{len(cs)}"
        if not (r := self.indice.no_cofre([chave], 24 * 3600).get(chave)):
            r = ramo.achar(self.indice, sorted(cs, key=lambda c: (c.get("assinatura") or "", c["controle"]), reverse=True), n, dia)
            self.indice.por_no_cofre(chave, r)
        return r

    def visitas(self) -> list[str]:
        """Os CNPJs que ficam prontos de madrugada: os dos clientes e os do arquivo `visitas.txt`, um por linha."""
        with self.banco.ler() as b:
            ns = [r["cnpj"] for r in b.execute("select cnpj from empresas order by criado")]
        arq = self.cfg.dados / "visitas.txt"
        ns += [n for li in arq.read_text(encoding="utf-8").splitlines() if (n := cnpj_valido(li.split("#")[0]))] if arq.exists() else []
        return list(dict.fromkeys(ns))[:VISITAS]

    def aquecer(self, ns: list[str]) -> int:
        """Busca um CNPJ de cada vez, como faria um visitante, e devolve quantos ficaram prontos. Não espera a carga do
        índice nem a leitura das licitações, que podem levar mais de uma hora."""
        prontos, dia = 0, hoje()
        for n in ns:
            if self._fim.is_set():
                break
            try:
                prontos += self.raio_x(n, dia)[0]["pncp"]
                self.ramo(n, dia)
            except Exception:
                log.exception("preparar CNPJ")
            self._fim.wait(1)
        log.info("consulta: %d de %d CNPJs prontos", prontos, len(ns))
        return prontos

    def _madrugada(self) -> None:
        """De madrugada, todos. CNPJ posto no arquivo durante o dia é buscado na ronda seguinte."""
        if not self.indice or self.cfg.local:
            return
        agora, arq = datetime.now(BRASILIA), self.cfg.dados / "visitas.txt"
        if 1 <= agora.hour < 6 and self._aquecido != agora.date():
            self._aquecido = agora.date()
            self._aquece.submit(self.aquecer, self.visitas())
        elif arq.exists() and arq.stat().st_mtime > self._visitas_em:
            self._visitas_em = arq.stat().st_mtime
            ns = self.visitas()
            tem = self.indice.no_cofre(["busca:" + n for n in ns], vendas.VALE)
            if falta := [n for n in ns if "busca:" + n not in tem]:
                self._aquece.submit(self.aquecer, falta)

    def _sancoes(self) -> None:
        """Uma vez por dia. Se o portal não respondeu, tenta de novo em uma hora."""
        if self.indice and time.time() - self._sancao_em > 3600:
            self._sancao_em = time.time()
            sancoes.atualizar(self.indice, hoje())

    def _copia(self) -> None:
        if not self.cfg.local:
            copia.do_dia(self.cfg, hoje())

    def _planos_vencidos(self) -> None:
        self.banco.encerrar_pilotos()

    def apagar_pdfs(self, empresas: list[str]) -> None:
        pasta = self.cfg.dados / "atestados"
        for p in pasta.iterdir() if pasta.exists() else ():
            if p.stem[:-17] in empresas:  # "<empresa>-<16 letras>"
                p.unlink(missing_ok=True)

    def varrer_atestados(self, idade: float = 86400) -> None:
        """Apaga do disco o PDF que ninguém confirmou ou cuja empresa ou conta foi apagada."""
        pasta = self.cfg.dados / "atestados"
        if pasta.exists():
            with self.banco.ler() as b:
                usados = {r["arquivo"] for r in b.execute("select arquivo from atestados")}
            for p in pasta.iterdir():
                if p.stem not in usados and time.time() - p.stat().st_mtime > idade:
                    p.unlink(missing_ok=True)

    def _licitacoes(self) -> None:
        """De 4 em 4 horas; na véspera e no dia, de hora em hora. Para uma semana depois da sessão."""
        agora, dia = time.time(), hoje()
        with self.banco.ler() as b:
            rs = b.execute("""select m.analise, m.conferida, m.decisao, a.resumo from mesa m join analises a on a.id=m.analise
                where m.acompanha=1 and m.decisao<>'nao' and a.estado='pronta' and a.endereco<>''""").fetchall()  # fmt: skip
        for r in rs:
            rs_ = json.loads(r["resumo"])
            s = max((d for d in (gestao.dia(rs_.get("sessao")), gestao.dia(rs_.get("propostas"))) if d), default=None)
            if s and (dia - s).days > 7:
                continue
            perto = s and (s - dia).days <= 1
            if agora - (r["conferida"] or 0) < (3600 if perto else 4 * 3600) or self._fim.is_set():
                continue
            try:
                self.conferir(r["analise"])
            except (ValueError, requests.RequestException) as e:
                log.warning("conferir %s: %s", r["analise"], e)

    def _indices(self) -> None:
        if not self.indice:
            return
        for k in reajuste.SERIES:
            with contextlib.suppress(ValueError):  # o Banco Central não respondeu: fica para a próxima
                reajuste.serie(k, self.cfg.dados)

    def cruzar_atestados(self, a: dict, ats: list[dict]) -> dict | None:
        """Os atestados da empresa contra o que esta licitação pede. Guarda a conta enquanto nada muda."""
        arq = self.fila.pasta(a["id"]) / "relatorio.json"
        if a["estado"] != "pronta" or not ats or not arq.exists():
            return None
        marca = (arq.stat().st_mtime_ns, hoje(), hashlib.sha256(json.dumps(ats, sort_keys=True).encode()).hexdigest())
        if (ja := self._cruzados.get(a["id"])) and ja[0] == marca:
            return ja[1]
        r = atestados.do_relatorio(json.loads(arq.read_text(encoding="utf-8")), a["nome"], ats, hoje(), self.indice.peso() if self.indice else lambda k: 1.0)
        if len(self._cruzados) > 2000:
            self._cruzados.clear()
        self._cruzados[a["id"]] = (marca, r)
        return r

    def economica(self, a: dict, empresa: str | None) -> dict | None:
        """O balanço da empresa contra o que esta licitação pede."""
        arq = self.fila.pasta(a["id"]) / "relatorio.json"
        if a["estado"] != "pronta" or not empresa or not arq.exists():
            return None
        marca = (arq.stat().st_mtime_ns, empresa)
        if (ja := self._economica.get(a["id"])) and ja[0] == marca:
            exige, valor = ja[1]
        else:
            exige, valor = balanco.do_relatorio(json.loads(arq.read_text(encoding="utf-8")))
            if len(self._economica) > 2000:
                self._economica.clear()
            self._economica[a["id"]] = (marca, (exige, valor))
        if not exige:
            return None
        soma = 0.0
        if exige["doze_avos"]:
            soma = sum(c["valor"] or 0 for c in self.g.contratos(empresa) if c["s"]["estado"] == "vigente" and c["eh_contrato"] and not c["fora"] and (c["valor"] or 0) <= raiox.VALOR_MAXIMO)
        return balanco.cruzar(exige, self.g.balanco(empresa), valor, round(soma, 2))

    def sinal(self, x: dict, papeis: list[dict], ats: list[dict], empresa: str | None = None) -> dict | None:
        perto = x["estado"] == "pronta" and x["sessao"] and x["sessao"] >= hoje().isoformat()
        cruz = self.cruzar_atestados(x, ats) if perto else None
        return gestao.sinal(x, cruz and cruz["contas"], len(papeis), len(ats), hoje(), rotulo, cruz, self.economica(x, empresa or x.get("empresa"))) if perto else None

    def _zaps(self) -> None:
        """O resumo da semana no WhatsApp: segunda-feira, das 8h ao meio-dia, uma vez por pessoa."""
        agora = datetime.now(BRASILIA)
        if self.cfg.local or not zap.ligado(self.cfg) or agora.weekday() != 0 or not 8 <= agora.hour < 12:
            return
        with self.banco.ler() as b:
            us = [dict(r) for r in b.execute("select * from usuarios where zap<>''")]
        for u in us:
            if datetime.fromtimestamp(u["zap_em"], BRASILIA).date() == agora.date():
                continue
            conta = self.g.como_conta(u)
            if m := resumo_da_semana([i for i in self.g.itens(conta["id"], conta["so"]) if i["para"] in ("", u["email"])]):
                try:
                    zap.modelo(self.cfg, self.cfg.zap_modelo, u["zap"], *m)
                except zap.Recusado as e:  # número inválido ou modelo errado: tenta só na semana que vem
                    log.warning("resumo no WhatsApp: %s", e)
                except requests.RequestException:
                    log.exception("resumo no WhatsApp")
                    return
            self.g.campos("usuarios", u["id"], zap_em=time.time())

    def _zaps_de_prazo(self) -> None:
        """Dois dias antes de um prazo, uma mensagem para quem cuida dele, ou para todos se ninguém cuida. Cada prazo
        avisa uma vez, e os do mesmo dia vão juntos."""
        agora = datetime.now(BRASILIA)
        if self.cfg.local or not zap.ligado(self.cfg) or not 8 <= agora.hour < 20:
            return
        with self.banco.ler() as b:
            us = [dict(r) for r in b.execute("select * from usuarios where zap<>''")]
        for u in us:
            conta = self.g.como_conta(u)
            with self.banco.ler() as b:
                ja = {r["chave"] for r in b.execute("select chave from zap_prazos where usuario=?", (u["id"],))}
            novos = [i for i in self.g.itens(conta["id"], conta["so"]) if i["perto"] and i["tipo"] in DE_PRAZO and i["para"] in ("", u["email"]) and i["chave"] not in ja]
            if not novos:
                continue
            p, n = min(novos, key=lambda i: (i["dias"], i["titulo"])), len(novos) - 1
            quando = {0: "É hoje", 1: "É amanhã"}.get(p["dias"], f"Faltam {p['dias']} dias")
            texto = f"{p['titulo'].removeprefix(p['empresa'] + ': ')}. {quando}."
            try:
                zap.modelo(self.cfg, self.cfg.zap_modelo_prazo, u["zap"], p["empresa"], texto, "nenhum outro prazo" if not n else "mais 1 prazo" if n == 1 else f"mais {n} prazos", p["link"] if not n else "/hoje")
            except zap.Recusado as e:  # número inválido ou modelo errado: insistir não adianta
                log.warning("prazo no WhatsApp: %s", e)
            except requests.RequestException:
                log.exception("prazo no WhatsApp")
                return  # tenta de novo na próxima ronda
            with self.banco.abre() as b:
                b.executemany("insert or ignore into zap_prazos values(?,?,?)", [(u["id"], i["chave"], time.time()) for i in novos])

    def _empresas(self) -> None:
        with self.banco.ler() as b:
            rs = [r["id"] for r in b.execute("select id from empresas where coalesce(lida,0)<?", (time.time() - 20 * 3600,))]
        for i in rs:
            if i not in self._em_curso:
                self.por_empresa(i)

    def _webhooks(self) -> None:
        with self.banco.abre() as b:
            b.execute("delete from historico where quando<?", (time.time() - HISTORICO_DIAS * 86400,))
        if not self.cfg.local:
            self.integra.entregar(self.cfg.url)

    def _colher(self) -> None:
        """A lista inteira das licitações abertas, de 4 em 4 horas; depois os itens das que chegaram e os avisos."""
        while not self._fim.is_set():
            comeco = time.monotonic()
            try:
                with self._consulta:
                    abertas.coletar(self.indice, avisa=log.info, parar=self._fim)
                self.avisar_abertas()
                # os itens da primeira carga levam horas: avisa de novo a cada lote, sem segurar a próxima volta
                while time.monotonic() - comeco < 4 * 3600 and not self._fim.is_set() and abertas.ler_itens(self.indice, 1500, log.info, parar=self._fim):
                    self.avisar_abertas()
            except Exception:
                log.exception("licitações abertas")
            self._fim.wait(max(600, 4 * 3600 - (time.monotonic() - comeco)))

    def avisar_abertas(self) -> None:
        """Um aviso por volta com as licitações novas de cada empresa. O que já estava aberto quando a busca foi salva
        aparece na tela, mas não vira aviso."""
        with self.banco.ler() as b:
            es = [dict(r) for r in b.execute("select * from empresas")]
        for e in es:
            try:
                busca = radar.limpar(json.loads(e["radar"]))
                if not busca["palavras"]:
                    continue
                achados = abertas.procurar(self.indice, busca)
                with self.banco.abre() as b:
                    ja = {x[0] for x in b.execute("select controle from vistas where empresa=?", (e["id"],))}
                    novos = [x for x in achados if x["controle"] not in ja]
                    b.executemany("insert or ignore into vistas(empresa,controle,estado,quando) values(?,?,'avisada',?)", [(e["id"], x["controle"], time.time()) for x in novos])
                if novos:
                    nome = f"{e['nome']}: " if len([x for x in es if x["conta"] == e["conta"]]) > 1 else ""
                    texto = "\n".join(f"{gestao.encurtar(x['objeto'])} ({x['orgao']}, {x['uf']}; propostas até {gestao.br(gestao.dia(x['fim']))})" for x in novos[:8]) + (f"\nE mais {len(novos) - 8}." if len(novos) > 8 else "")
                    self.g.avisar(e["conta"], f"novas:{e['id']}:{int(time.time())}", "atento", nome + (f"{len(novos)} licitações novas do seu ramo" if len(novos) > 1 else "Licitação nova do seu ramo"), texto, "/abertas", empresa=e["id"])
            except Exception:
                log.exception("avisos de abertas %s", e["id"])

    def _emails(self) -> None:
        """Um resumo por dia, às 7h. Mudança em licitação sai na hora."""
        if self.cfg.local:
            return
        agora = datetime.now(BRASILIA)
        with self.banco.ler() as b:
            contas = [r["conta"] for r in b.execute("select distinct conta from avisos where enviado=0")]
        for conta in contas:
            with self.banco.ler() as b:
                dono = dict(b.execute("select * from usuarios where id=?", (conta,)).fetchone())
                novos = [dict(r) for r in b.execute("select * from avisos where conta=? and enviado=0 order by nivel<>'urgente', criado", (conta,))]
                para = [(r["email"], json.loads(r["empresas"]) if r["empresas"] else None) for r in b.execute(
                    "select u.email, e.empresas from usuarios u left join equipe e on e.conta=? and e.email=u.email and u.conta_de=e.conta where u.avisos=1 and (u.id=? or e.conta is not null)", (conta, conta))]  # fmt: skip
            ja = datetime.fromtimestamp(dono["resumo_em"], BRASILIA).date() == agora.date()
            if ja or not 7 <= agora.hour < 21:
                novos = [n for n in novos if n["chave"].startswith("mudou:") and n["nivel"] == "urgente"]
            if not novos:
                continue
            ve = lambda n, so: so is None or n["empresa"] in so
            for email, so in para:
                # o prazo com responsável vai só para essa pessoa; se ela não recebe e-mail ou não vê a empresa, vai para todos
                meus = [n for n in novos if ve(n, so) and (not n["para"] or n["para"] == email or not any(e == n["para"] and ve(n, s) for e, s in para))]
                if not meus:
                    continue
                try:
                    correio.enviar_avisos(self.cfg, email, meus)
                except OSError:
                    log.exception("e-mail de avisos")
                    return  # tenta de novo na próxima ronda
            with self.banco.abre() as b:
                b.executemany("update avisos set enviado=1 where id=?", [(n["id"],) for n in novos])
                if not ja and 7 <= agora.hour < 21:
                    b.execute("update usuarios set resumo_em=? where id=?", (time.time(), conta))

    def _indexar(self) -> None:
        """Primeiro o que é de hoje, depois o passado, devagar. O que falhar volta na próxima volta."""
        calado = lambda t: log.info(t)
        while not self._fim.is_set():
            try:
                h = hoje()
                for modo in ("contratos", "contratos/atualizacao"):
                    with self._consulta:
                        coletar(self.indice, h - timedelta(days=4), h, modo, avisa=calado)
                desde = date.fromisoformat(self.cfg.contratos_desde)
                d = h - timedelta(days=5)
                volta = time.monotonic()
                while d >= desde and not self._fim.is_set() and time.monotonic() - volta < 6 * 3600:
                    if not self.indice.lido("contratos", d.isoformat()):
                        with self._consulta:
                            coletar(self.indice, d, d, avisa=calado)
                    d -= timedelta(days=1)
            except Exception:
                log.exception("índice")
            self._fim.wait(1800)


# --- calendário
def ics(itens: list[dict], url: str) -> str:
    f = lambda t: re.sub(r"([\\;,])", r"\\\1", t).replace("\n", "\\n")
    agora = datetime.now(BRASILIA).strftime("%Y%m%dT%H%M%S")
    o = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Papero Licita//PT", "CALSCALE:GREGORIAN", "X-WR-CALNAME:Papero Licita"]
    for i in itens:
        if not i["data"]:
            continue
        d = i["data"].replace("-", "")
        o += ["BEGIN:VEVENT", "UID:" + hashlib.sha256(i["chave"].encode()).hexdigest()[:24] + "@papero-licita", "DTSTAMP:" + agora, "DTSTART;VALUE=DATE:" + d,
              "SUMMARY:" + f(i["titulo"]), "DESCRIPTION:" + f(i["texto"] + "\n" + url + i["link"]), "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-P1D", "DESCRIPTION:" + f(i["titulo"]), "END:VALARM", "END:VEVENT"]  # fmt: skip
    # linha de no máximo 75 bytes, como manda o formato
    dobra = []
    for li in [*o, "END:VCALENDAR"]:
        b = li.encode()
        while len(b) > 73:
            n = 73
            while b[n] & 0xC0 == 0x80:
                n -= 1
            dobra.append(b[:n].decode())
            b = b" " + b[n:]
        dobra.append(b.decode())
    return "\r\n".join(dobra) + "\r\n"


# --- rotas
def ligar(app, cfg: Config, banco: Banco, fila: Fila, pessoa, freia) -> tuple[Gestao, Vigia]:
    g = Gestao(banco, cfg.dados)
    v = Vigia(cfg, banco, fila, g)

    def plano(u):
        return cfg.planos.get(u["plano"]) or cfg.planos["teste"]

    def limite(u, campo):
        return 10**6 if u["plano"] == "local" else getattr(plano(u), campo)

    def minha_empresa(empresa: str, u: dict = Depends(pessoa)) -> dict:
        e = next((e for e in g.empresas(u["id"], u["so"]) if e["id"] == empresa), None)
        if not e:
            raise HTTPException(404, "empresa não encontrada")
        return e

    def meu(tabela: str, i: str, u: dict) -> dict:
        assert tabela in ("carteira", "papeis", "atestados", "notas")
        with banco.ler() as b:
            r = b.execute(f"select t.* from {tabela} t join empresas e on e.id=t.empresa where t.id=? and e.conta=?", (i, u["id"])).fetchone()
        if not r or u["so"] is not None and r["empresa"] not in u["so"]:
            raise HTTPException(404, "não encontrado")
        return dict(r)

    def analise_minha(i: str, u: dict) -> dict:
        a = banco.analise(i)
        if not g.pode_ver(a, u):
            raise HTTPException(404, "análise não encontrada")
        return a

    def so_dono(u: dict = Depends(pessoa)) -> dict:
        if u["membro"]:
            raise HTTPException(403, "só quem criou a conta pode fazer isso")
        return u

    def quem_administra(u: dict = Depends(pessoa)) -> dict:
        if u["papel"] not in ("dono", "admin"):
            raise HTTPException(403, "só quem administra a conta pode fazer isso")
        return u

    def fez(u: dict, o_que: str, empresa: str = "", link: str = "") -> None:
        g.anotar(u["id"], u["meu_email"], o_que, empresa, link)

    def aspas(v, n: int = 90) -> str:
        return "“" + gestao.encurtar(str(v or ""), n) + "”"

    def nome_contrato(r: dict) -> str:
        x = json.loads(r["base"])
        return f"contrato {x.get('numero') or ''} com {x.get('orgao') or 'órgão não informado'}".replace("  ", " ")

    def uma_data(v) -> str | None:
        if v in (None, ""):
            return None
        d = gestao.dia(v)
        if not d or not 1990 <= d.year <= 2100:
            raise HTTPException(400, "confira a data")
        return d.isoformat()

    def um_numero(v_, teto: float = 1e12, nome: str = "valor") -> float | None:
        if v_ in (None, ""):
            return None
        try:
            n = float(v_)
        except (TypeError, ValueError) as x:
            raise HTTPException(400, f"confira o {nome}") from x
        if not 0 <= n <= teto:
            raise HTTPException(400, f"confira o {nome}")
        return round(n, 4)

    def ficha_empresa(e: dict) -> dict:
        return {"id": e["id"], "cnpj": e["cnpj"], "nome": e["nome"], "lida": e["lida"], "progresso": v.progresso(e["id"]), "oficio": json.loads(e["oficio"])}

    # --- sem conta: o CNPJ na página inicial e o pedido de contato
    @app.get("/api/raiox/{cnpj}")
    def raio_x(cnpj: str, req: Request, rapido: int = 0):
        """O que o PNCP publica sobre os contratos em vigor de um CNPJ. Com `rapido`, só o que já está guardado aqui,
        sem ir ao PNCP: `completando` diz se vale pedir de novo, sem ele."""
        n = cnpj_valido(cnpj)
        if not n:
            raise HTTPException(400, "confira o CNPJ: os dígitos não batem")
        freia(("raiox-rapido:" if rapido else "raiox:") + req.client.host, 60 if rapido else 30, 3600)
        if not v.indice:
            raise HTTPException(503, "a consulta por CNPJ não está ligada neste servidor")
        dia = hoje()
        if rapido:
            pronta = v.indice.no_cofre(["busca:" + n], vendas.VALE).get("busca:" + n)
            todos = v.indice.do_fornecedor(n)
            cs = raiox.em_vigor(todos, dia)
            cand = [c["controle"] for c in raiox.candidatos(cs, dia)]
            termos = v.indice.termos_guardados(cand, vendas.VALE)
            fonte = (pronta or {"pncp": False, "total": 0, "lidos": 0, "compras": 0}) | {"completando": not pronta or len(termos) < len(cand)}
        else:
            fonte, todos, cs, termos = v.raio_x(n, dia)
        return {**raiox.resumir(cs, termos, reajuste.guardada("IPCA", cfg.dados), dia), "historico": vendas.resumir(todos, dia), "fonte": fonte, "sancoes": consta(n, dia), "cobertura": v.indice.cobertura()}

    def consta(n: str, dia: date) -> dict:
        """Se o CNPJ aparece nos cadastros públicos de punição. `dia` vazio: a lista ainda não foi baixada."""
        return {"dia": sancoes.dia(v.indice), "lista": sancoes.procurar(v.indice, [n], dia).get(n, [])}

    @app.get("/api/raiox/{cnpj}/ramo")
    def raio_x_ramo(cnpj: str, req: Request):
        """Licitações abertas e contratos que vão acabar parecidos com os que a empresa já tem."""
        freia("raiox-ramo:" + req.client.host, 30, 3600)
        n = cnpj_valido(cnpj)
        if not n or not v.indice:
            raise HTTPException(404, "CNPJ não encontrado")
        return v.ramo(n, hoje())

    @app.get("/api/raiox/{cnpj}/reajuste")
    def raio_x_conta(cnpj: str, req: Request, controle: str, indice: str = "", de: str = "", valor: str = "", meses: str = ""):
        """A conta do reajuste de um contrato achado pelo CNPJ, sem cadastro."""
        freia("raiox-conta:" + req.client.host, 120, 3600)
        n = cnpj_valido(cnpj)
        c = next((c for c in v.indice.do_fornecedor(n) if c["controle"] == controle), None) if n and v.indice else None
        if not c:
            raise HTTPException(404, "contrato não encontrado")
        s = gestao.situacao(c, v.indice.termos(controle)[0], {}, hoje())
        return conta_reajuste(c, s, "assinatura do contrato", gestao.dia(c.get("assinatura") or c.get("inicio")), "", indice, de, valor, meses)

    @app.get("/api/raiox/{cnpj}/contrato")
    def raio_x_contrato(cnpj: str, req: Request, controle: str):
        """O que a lista não traz: objeto inteiro, número, unidade e quantos aditivos foram publicados."""
        freia("raiox-conta:" + req.client.host, 120, 3600)
        n = cnpj_valido(cnpj)
        c = next((c for c in v.indice.do_fornecedor(n) if c["controle"] == controle), None) if n and v.indice else None
        if not c:
            raise HTTPException(404, "contrato não encontrado")
        ts = v.indice.termos(controle)[0]
        return {**{k: c[k] for k in ("numero", "unidade", "objeto", "assinatura")}, "fornecedor": c["nome"], "aditivos": None if ts is None else len(ts)}

    @app.get("/api/raiox/{cnpj}/empresa")
    def raio_x_empresa(cnpj: str, req: Request):
        freia("raiox-empresa:" + req.client.host, 30, 3600)
        n = cnpj_valido(cnpj)
        if not n:
            raise HTTPException(400, "confira o CNPJ: os dígitos não batem")
        return cadastro.buscar(n) or {}

    @app.post("/api/interesse")
    def interesse(req: Request, d: dict = Body()):
        if not cfg.contato:
            raise HTTPException(404, "o contato por aqui não está ligado")
        freia("interesse:" + req.client.host, 5, 3600)
        limpa = lambda k, t: " ".join(str(d.get(k) or "").split())[:t]
        x = {"nome": limpa("nome", 120), "contato": limpa("contato", 160), "cnpj": cnpj_valido(limpa("cnpj", 30)) or "", "recado": limpa("recado", 1000)}
        if not x["nome"] or not (email_valido(x["contato"]) or 10 <= len(re.sub(r"\D", "", x["contato"])) <= 13):
            raise HTTPException(400, "diga seu nome e um WhatsApp com DDD ou e-mail")
        with banco.abre() as b:
            b.execute("delete from interessados where quando<?", (time.time() - 365 * 86400,))
            b.execute("insert into interessados(quando,nome,contato,cnpj,recado) values(?,?,?,?,?)", (time.time(), *x.values()))
        try:
            correio.enviar_interesse(cfg, x)
        except OSError:  # o pedido já está guardado
            log.exception("aviso de pedido de contato")
        return {"ok": True}

    # --- avisos no WhatsApp
    @app.post("/api/zap")
    def ligar_zap(u: dict = Depends(pessoa)):
        """O código que a pessoa manda do próprio WhatsApp: vale 30 minutos e uma vez."""
        if not zap.ligado(cfg):
            raise HTTPException(404, "os avisos por WhatsApp não estão ligados")
        freia(f"zap:{u['meu_id']}", 10, 3600)
        codigo = f"{secrets.randbelow(10**8):08}"
        g.campos("usuarios", u["meu_id"], zap_codigo=banco._hash("zap" + codigo), zap_expira=time.time() + 1800)
        return {"url": zap.link(cfg, codigo)}

    @app.delete("/api/zap")
    def desligar_zap(u: dict = Depends(pessoa)):
        g.campos("usuarios", u["meu_id"], zap="", zap_codigo="", zap_expira=0)
        return {"ok": True}

    @app.get("/api/zap/webhook")
    def zap_conferir(req: Request):
        q = req.query_params
        if not zap.ligado(cfg) or q.get("hub.mode") != "subscribe" or not secrets.compare_digest(q.get("hub.verify_token", "").encode(), cfg.zap_verifica.encode()):
            raise HTTPException(403, "recusado")
        return Response(q.get("hub.challenge", "")[:200], media_type="text/plain")

    @app.post("/api/zap/webhook")
    async def zap_recebe(req: Request):
        corpo = await req.body()
        if not zap.ligado(cfg) or not zap.assinado(cfg, req.headers.get("x-hub-signature-256", ""), corpo):
            raise HTTPException(403, "recusado")
        try:
            ms = zap.recebidas(json.loads(corpo))
        except (ValueError, AttributeError, TypeError):
            return {"ok": True}  # assinado, mas de um tipo que não usamos
        await run_in_threadpool(responder_zap, ms)
        return {"ok": True}

    def responder_zap(ms: list[tuple[str, str]]) -> None:
        for de, t in ms:
            diz = ""
            if zap.SAI.fullmatch(t):
                with banco.abre() as b:
                    if b.execute("update usuarios set zap='' where zap=?", (de,)).rowcount:
                        diz = "Pronto, você não recebe mais os avisos do Papero Licita. Para voltar, abra Conta no painel."
            elif m := zap.ENTRA.search(t):
                if not freia_quieta(f"zapcod:{de}", 8, 3600):
                    continue
                with banco.abre() as b:
                    if b.execute("update usuarios set zap=?, zap_codigo='', zap_expira=0, zap_em=0 where zap_codigo=? and zap_expira>?", (de, banco._hash("zap" + m[1]), time.time())).rowcount:
                        diz = "Pronto. Toda segunda-feira, às 8h, você recebe aqui o que mais pesa na semana. Para parar, responda SAIR."
                    else:
                        diz = "Esse código venceu ou já foi usado. Abra Conta no painel e peça outro."
            if diz:
                try:
                    zap.texto(cfg, de, diz)
                except (requests.RequestException, zap.Recusado):
                    log.exception("resposta no WhatsApp")

    def freia_quieta(*a) -> bool:
        try:
            freia(*a)
            return True
        except HTTPException:
            return False

    @app.get("/api/empresas")
    def empresas(u: dict = Depends(pessoa)):
        return [ficha_empresa(e) for e in g.empresas(u["id"], u["so"])]

    @app.post("/api/empresas")
    def nova_empresa(u: dict = Depends(pessoa), d: dict = Body()):
        freia(f"empresa:{u['id']}", 40, 3600)
        if u["so"] is not None:
            raise HTTPException(403, "seu acesso é só a algumas empresas; peça a quem administra a conta para adicionar outra")
        n = cnpj_valido(str(d.get("cnpj") or ""))
        if not n:
            raise HTTPException(400, "confira o CNPJ: os dígitos não batem")
        achados = v.indice.do_fornecedor(n) if v.indice else []
        exato = [c for c in achados if c["cnpj"] == n] or achados
        nomes = Counter(" ".join(str(c["nome"] or "").split()).upper() for c in exato)  # cada órgão digita de um jeito
        nome = next((n for n, _ in nomes.most_common() if n), "") or f"CNPJ {n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"
        try:
            i = g.nova_empresa(u["id"], n, nome, limite(u, "cnpjs"))
        except SemSaldo as e:
            raise HTTPException(402, "seu plano não permite mais empresas") from e
        g.guardar_contratos(i, achados)
        montar_busca({"id": i, "cnpj": n}, com_receita=False)
        fez(u, f"adicionou a empresa {nome}", i)
        v.por_empresa(i, primeira=True)
        return {"id": i, "contratos": len(achados)}

    @app.delete("/api/empresas/{empresa}")
    def apagar_empresa(e: dict = Depends(minha_empresa), u: dict = Depends(quem_administra)):
        for a in g.apagar_empresa(e["id"]):
            fila.remover(a)
        v.apagar_pdfs([e["id"]])
        fez(u, f"tirou a empresa {e['nome']} do painel", e["id"])
        return {"ok": True}

    @app.post("/api/empresas/{empresa}/atualizar")
    def atualizar(e: dict = Depends(minha_empresa)):
        freia(f"atualizar:{e['id']}", 6, 3600)
        if not v.progresso(e["id"]):
            v.por_empresa(e["id"])
        return {"ok": True}

    def enxuto(c: dict) -> dict:
        return {k: c[k] for k in ("id", "orgao", "unidade", "municipio", "uf", "objeto", "numero", "tipo", "categoria", "valor", "inicio", "assinatura", "cnpj", "s", "ajustes", "dados", "leitura", "fora", "manual", "eh_contrato", "pncp", "termos_em")} | {"n_termos": len(c["termos"] or [])}  # fmt: skip

    def n_abertas(e: dict) -> int | None:
        """Quantas licitações abertas a busca da empresa acha agora. None se ela ainda não disse o que vende."""
        busca = radar.limpar(json.loads(e["radar"]))
        if not v.indice or not busca["palavras"]:
            return None
        nao = {r["controle"] for r in vistas(e["id"]) if r["estado"] == "nao"}
        return sum(x["controle"] not in nao for x in em_aberto(busca))

    def vistas(empresa: str) -> list:
        with banco.ler() as b:
            return b.execute("select * from vistas where empresa=?", (empresa,)).fetchall()

    def a_pedir(viv: list[dict]) -> list[dict]:
        """Contratos que fizeram ano sem reajuste publicado e sem pedido registrado, com as publicações repetidas juntas."""
        return list({raiox.chave({**c, "controle": c["id"]}): c for c in viv if (ano := raiox.fez_ano(c["s"], hoje())) and not gestao.pedido_do_ano(c["pedidos"], ano)}.values())

    def funil(empresa: str, cs: list[dict], anos: list[dict]) -> dict:
        """Quantos pedidos há em cada etapa e quanto dinheiro está parado neles."""
        soma = lambda ls, k: round(sum((c.get("estimativa") or {}).get(k) or 0 for c in ls), 2)
        out = {"a_pedir": {"n": len(anos), "mes": soma(anos, "mes"), "parado": soma(anos, "atrasado")}}
        ps = [{**p, "parado": gestao.parado(p, c["s"]["fim"], hoje())} for c in cs for p in c["pedidos"]]
        for k in gestao.ETAPAS:
            ls = [p for p in ps if p["estado"] == k]
            out[k] = {"n": len(ls), "mes": round(sum(p["mes"] for p in ls), 2), "parado": round(sum(p["parado"] for p in ls), 2)}
        return out

    @app.get("/api/painel/{empresa}")
    def painel(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        ficha = ficha_empresa(e)  # antes dos contratos: se a conferência acabar no meio, a tela pergunta de novo
        cs = [c for c in g.contratos(e["id"]) if not c["fora"]]
        g.estimar(cs, hoje())
        g.com_pedidos(e["id"], cs)
        viv = [c for c in cs if c["s"]["estado"] == "vigente" and c["eh_contrato"]]
        anos = a_pedir(viv)
        papeis = g.papeis(e["id"])
        lic = [x for x in g.licitacoes(u["id"], e["id"], papeis) if (u["so"] is None or x["empresa"]) and x["decisao"] != "nao" and x["sessao"] and x["sessao"] >= hoje().isoformat()]
        maior = max((c for c in anos if (c.get("estimativa") or {}).get("mes")), key=lambda c: (c["estimativa"]["lido"], c["estimativa"]["mes"]), default=None)  # com o índice lido no contrato, o ofício já sai pronto
        contas = sorted((c for c in anos if (c.get("estimativa") or {}).get("mes")), key=lambda c: -c["estimativa"]["mes"])
        notas, deve = g.notas(e["id"]), {}
        for n in notas:
            if (s := pagamentos.situacao(n, hoje()))["estado"] == "atrasada":
                d = deve.setdefault(n["contrato"], {"id": n["contrato"], "aberto": 0.0, "atraso": 0})
                d.update(aberto=round(d["aberto"] + s["aberto"], 2), atraso=max(d["atraso"], s["atraso"]))
        nome = {c["id"]: c["orgao"] for c in cs}
        ats, risco = g.atestados(e["id"]), None
        for x in sorted(lic, key=lambda x: x["sessao"]):  # a disputa mais próxima com algo que pode impedir
            if (s := v.sinal(x, papeis, ats, e["id"])) and s["cor"] == "vermelho":
                risco = {"id": x["id"], "nome": x["nome"], "sessao": x["sessao"], "motivo": s["motivos"][0]["texto"], "mais": len(s["motivos"]) - 1}
                break
        return {
            "maior": maior and {"id": maior["id"], "orgao": maior["orgao"], "mes": maior["estimativa"]["mes"], "atrasado": maior["estimativa"]["atrasado"]}, "risco": risco,
            "empresa": ficha, "agenda": g.agenda(u["id"], e["id"]), "novidades": g.novidades(u["id"], u["so"]), "abertas": n_abertas(e), "equipe": g.pessoas(u["id"], e["id"]),
            "vigentes": len(viv), "valor": sum(c["valor"] or 0 for c in viv if (c["valor"] or 0) <= raiox.VALOR_MAXIMO), "sem_conferir": sum(c["termos"] is None and not c["manual"] and c["eh_contrato"] and c["s"]["estado"] in ("vigente", "a_iniciar", "incerto") for c in cs), "lidos": sum(bool(c["dados"]) for c in viv),
            "reajuste": {"contratos": len(anos), "com_valor": sum(bool((c.get("estimativa") or {}).get("mes")) for c in anos), "mes": round(sum((c.get("estimativa") or {}).get("mes") or 0 for c in anos), 2), "atrasado": round(sum((c.get("estimativa") or {}).get("atrasado") or 0 for c in anos), 2),
                         "lista": [{"id": c["id"], "orgao": c["orgao"], **c["estimativa"]} for c in contas[:5]]},
            "pedidos": funil(e["id"], cs, anos),
            "receber": pagamentos.resumir(notas, hoje()) | {"quem": [{**d, "orgao": nome[d["id"]]} for d in sorted(deve.values(), key=lambda d: -d["aberto"]) if d["id"] in nome][:4]},
            "em_disputa": len(lic), "papeis": len(papeis), "cobertura": v.indice.cobertura() if v.indice else None, "hoje": hoje().isoformat(),
        }  # fmt: skip

    @app.put("/api/empresas/{empresa}/atribuir")
    def atribuir(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        """Põe uma pessoa da equipe para cuidar de um prazo. Vazio volta a quem cuidaria dele."""
        item, email = str(d.get("item") or "")[:200], str(d.get("email") or "")
        i = next((i for i in g.agenda(u["id"], e["id"]) if i["item"] == item), None)
        if not i:
            raise HTTPException(404, "esse prazo não está mais na lista")
        if email and email not in g.pessoas(u["id"], e["id"]):
            raise HTTPException(400, "essa pessoa não está na equipe ou não vê esta empresa")
        with banco.abre() as b:
            b.execute("delete from atribuidos where empresa=? and item=?", (e["id"], item))
            if email:
                b.execute("insert into atribuidos values(?,?,?)", (e["id"], item, email))
        fez(u, (f"pôs {email} para cuidar de: " if email else "tirou o responsável de: ") + i["titulo"], e["id"], i["link"])
        return {"responsavel": next((x["responsavel"] for x in g.agenda(u["id"], e["id"]) if x["item"] == item), "")}

    @app.get("/api/empresas/{empresa}/cadastro")
    def ver_cadastro(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        """Os dados do ofício. Na primeira vez, completa com o cadastro público do CNPJ."""
        o = json.loads(e["oficio"])
        if not o.get("cidade"):
            freia(f"cadastro:{u['id']}", 30, 3600)
            if x := cadastro.buscar(e["cnpj"]):
                o = {**x, **{k: y for k, y in o.items() if y}}
                g.campos("empresas", e["id"], oficio=json.dumps(o, ensure_ascii=False))
        return o

    @app.put("/api/empresas/{empresa}/cadastro")
    def mudar_cadastro(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        o = {k: " ".join(str(d.get(k) or "").split())[:n] for k, n in OFICIO.items()}
        logo = str(d.get("logo") or "")
        if logo and (len(logo) > 200_000 or not re.fullmatch(r"data:image/png;base64,iVBORw0KGgo[A-Za-z0-9+/]+={0,2}", logo)):
            raise HTTPException(400, "não deu para usar essa imagem; tente um PNG ou JPG menor")
        g.campos("empresas", e["id"], oficio=json.dumps({**o, "logo": logo}, ensure_ascii=False))
        fez(u, "mudou o papel timbrado e a assinatura dos ofícios", e["id"])
        return {"ok": True}

    @app.get("/api/empresas/{empresa}/contratos")
    def contratos(e: dict = Depends(minha_empresa)):
        ficha = ficha_empresa(e)
        cs = g.contratos(e["id"])
        g.com_pedidos(e["id"], cs)
        falta = {c["id"] for c in a_pedir([c for c in cs if c["s"]["estado"] == "vigente" and c["eh_contrato"] and not c["fora"]])}
        anda = {c["id"] for c in cs for p in c["pedidos"] if p["estado"] in ("protocolado", "analise")}
        return {"contratos": [{**enxuto(c), "a_pedir": c["id"] in falta, "fez_ano": c["id"] in falta or c["id"] in anda, "pedido_anda": c["id"] in anda} for c in cs], "cobertura": v.indice.cobertura() if v.indice else None, "empresa": ficha}

    @app.post("/api/empresas/{empresa}/contratos")
    def contrato_manual(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        """Contrato que não está no PNCP ou no período do índice."""
        orgao = " ".join(str(d.get("orgao") or "").split())[:160]
        fim = uma_data(d.get("fim"))
        if not orgao or not fim:
            raise HTTPException(400, "informe o órgão e o fim da vigência")
        try:
            valor = float(d["valor"]) if d.get("valor") not in (None, "") else None
        except (TypeError, ValueError) as x:
            raise HTTPException(400, "confira o valor") from x
        base = dict.fromkeys(CAMPOS)
        base |= {"controle": "manual:" + secrets.token_urlsafe(9), "cnpj": e["cnpj"], "orgao": orgao, "unidade": "", "objeto": str(d.get("objeto") or "")[:500], "numero": str(d.get("numero") or "")[:60],
                 "tipo": "Contrato", "valor": valor, "inicio": uma_data(d.get("inicio")), "assinatura": uma_data(d.get("inicio")), "fim": fim}  # fmt: skip
        a = str(d.get("leitura") or "")
        lida = leitura_avulsa(a, u) if a else None
        if lida:
            with banco.ler() as b:
                if b.execute("select 1 from carteira where leitura=?", (a,)).fetchone():
                    raise HTTPException(409, "este arquivo já está em outro contrato")
        base["assinatura"] = uma_data(d.get("assinatura")) or base["assinatura"]
        g.guardar_contratos(e["id"], [base])
        if lida:
            with banco.abre() as b:
                b.execute("update carteira set leitura=?, dados=? where empresa=? and controle=?", (a, lida["resumo"] if lida["estado"] == "pronta" else "{}", e["id"], base["controle"]))
        fez(u, f"cadastrou à mão um contrato com {orgao}, até {gestao.br(gestao.dia(fim))}", e["id"])
        with banco.ler() as b:
            return {"id": b.execute("select id from carteira where empresa=? and controle=?", (e["id"], base["controle"])).fetchone()["id"]}

    # --- contrato que a pessoa envia: o que não está no PNCP, ou o que lá está sem arquivo
    def leitura_avulsa(i: str, u: dict) -> dict:
        a = banco.analise(i)
        if not a or a["usuario"] != u["id"] or not a["endereco"].startswith("contrato:avulso:"):
            raise HTTPException(404, "arquivo não encontrado; envie de novo")
        return a

    async def recebe_contrato(req: Request, u: dict, contrato: str = "") -> dict:
        nome = re.sub(r"[^\w.\- ]", "_", unquote(req.headers.get("x-nome") or "")).strip(". ")[-100:] or "contrato.pdf"
        if not re.search(r"\.(?:pdf|docx?|odt|rtf|zip)$", nome, re.I):
            raise HTTPException(415, "envie o contrato em PDF, Word ou ZIP")
        freia(f"avulso:{u['id']}", 60, 3600)
        partes, n = [], 0
        async for p in req.stream():
            n += len(p)
            if n > 60_000_000:
                raise HTTPException(413, "o contrato passa de 60 MB")
            partes.append(p)
        if not n:
            raise HTTPException(400, "o arquivo chegou vazio")

        def guarda() -> str:
            with banco.ler() as b:  # rascunhos que ninguém confirmou em um dia
                velhos = [r["id"] for r in b.execute("select id from analises where usuario=? and endereco like 'contrato:avulso:%' and criado<? and id not in (select leitura from carteira)", (u["id"], time.time() - 86400))]
            for x in velhos:
                fila.remover(x)
            a = banco.nova(u["id"], "Contrato")
            (fila.pasta(a) / "pacote").mkdir(parents=True)
            (fila.pasta(a) / "pacote" / nome).write_bytes(b"".join(partes))
            banco.iniciar(a, None, "contrato:avulso:" + contrato)
            v.ja.submit(v.ler_avulso, a, contrato)
            return a

        return {"id": await run_in_threadpool(guarda)}

    @app.post("/api/empresas/{empresa}/contrato-arquivo")
    async def contrato_avulso(req: Request, empresa: str):
        u = await run_in_threadpool(app.state.quem_e, req)
        await run_in_threadpool(minha_empresa, empresa, u)
        return await recebe_contrato(req, u)

    @app.post("/api/contratos/{i}/arquivo")
    async def arquivo_do_contrato(req: Request, i: str):
        """O contrato assinado, enviado pela pessoa: passa a valer no lugar do que foi lido do PNCP."""
        u = await run_in_threadpool(app.state.quem_e, req)
        r = await run_in_threadpool(meu, "carteira", i, u)
        out = await recebe_contrato(req, u, i)
        fez(u, f"{nome_contrato(r)}: enviou o contrato assinado", r["empresa"], f"/contratos/{i}")
        return out

    @app.get("/api/leituras/{i}")
    def ver_leitura(i: str, u: dict = Depends(pessoa)):
        a = leitura_avulsa(i, u)
        f = {}
        if a["estado"] == "pronta":
            f = json.loads((fila.pasta(i) / "relatorio.json").read_text(encoding="utf-8")).get("ficha") or {}
        return {"estado": a["estado"], "erro": a["erro"], "ficha": f, "dados": json.loads(a["resumo"]) if a["estado"] == "pronta" else {}, "pncp": no_pncp(f, u) if f and a["endereco"] == "contrato:avulso:" else None}

    def no_pncp(f: dict, u: dict) -> dict | None:
        """O mesmo contrato no cadastro do PNCP, para completar e conferir a ficha lida do arquivo."""
        r = casa_pncp.achar(f, v.indice) if v.indice else None
        if not r:
            return None
        minhas = [e["id"] for e in g.empresas(u["id"], u["so"])]
        with banco.ler() as b:
            ja = next((x["id"] for x in b.execute("select id, empresa from carteira where controle=?", (r["controle"],)) if x["empresa"] in minhas), None)
        return {**{c: r[c] for c in ("numero", *casa_pncp.CAMPOS)}, "link": link_pncp(r["controle"]), "na_lista": ja}

    # --- pedidos ao órgão
    @app.get("/api/empresas/{empresa}/pedidos")
    def ver_pedidos(e: dict = Depends(minha_empresa)):
        cs = [c for c in g.contratos(e["id"]) if not c["fora"]]
        g.estimar(cs, hoje())
        g.com_pedidos(e["id"], cs)
        anos = a_pedir([c for c in cs if c["s"]["estado"] == "vigente" and c["eh_contrato"]])
        curto = lambda c: {"contrato": c["id"], "orgao": c["orgao"], "numero": c["numero"], "objeto": c["objeto"], "fim": c["s"]["fim"]}
        faltam = [{**curto(c), "desde": raiox.fez_ano(c["s"], hoje()), "mes": (c.get("estimativa") or {}).get("mes"), "parado": (c.get("estimativa") or {}).get("atrasado"), "mao": c["mao"], "prorrogou": next((t for t in c["s"]["prorrogou"] if t["data"] >= raiox.fez_ano(c["s"], hoje()).isoformat()), None)} for c in anos]
        feitos = [{**p, **curto(c), "parado": gestao.parado(p, c["s"]["fim"], hoje()), "saiu": q.isoformat() if (q := (c["s"]["reajuste"] or {}).get("ultimo")) and p["protocolado"] and q.isoformat() >= p["protocolado"] and p["estado"] in ("protocolado", "analise") else None} for c in cs for p in c["pedidos"]]
        return {"a_pedir": sorted(faltam, key=lambda x: -(x["mes"] or 0)), "pedidos": sorted(feitos, key=lambda x: -x["parado"]), "etapas": gestao.ETAPAS, "funil": funil(e["id"], cs, anos)}

    @app.put("/api/contratos/{i}/pedido")
    def mudar_pedido(i: str, u: dict = Depends(pessoa), d: dict = Body()):
        """Registra o pedido ou muda a etapa dele. Sem `estado`, o pedido volta a ficar por fazer."""
        r = meu("carteira", i, u)
        desde, estado = uma_data(d.get("desde")), str(d.get("estado") or "")
        if not desde or estado and estado not in gestao.ETAPAS:
            raise HTTPException(400, "confira a etapa e a data do pedido")
        with banco.ler() as b:
            velho = b.execute("select * from pedidos where contrato=? and desde=?", (i, desde)).fetchone()
        antes = json.loads(velho["dados"]) if velho else {}
        if not estado:
            with banco.abre() as b:
                b.execute("delete from pedidos where contrato=? and desde=?", (i, desde))
            if velho:
                fez(u, f"{nome_contrato(r)}: tirou o registro do pedido", r["empresa"], f"/contratos/{i}")
            return {"pedido": None}

        def dinheiro(k: str) -> float:
            try:
                n = float(d.get(k, antes.get(k)) or 0)
            except (TypeError, ValueError) as x:
                raise HTTPException(400, "confira o valor") from x
            if not 0 <= n < 1e11:
                raise HTTPException(400, "confira o valor")
            return round(n, 2)

        texto = lambda k, n: " ".join(str(d.get(k, antes.get(k)) or "").split())[:n]
        novo = {"tipo": "repactuacao" if d.get("tipo", antes.get("tipo")) == "repactuacao" else "reajuste", "estado": estado, "processo": texto("processo", 60), "nota": texto("nota", 300), "indice": texto("indice", 20),
                "percentual": dinheiro("percentual"), "mes": dinheiro("mes"), "antes": dinheiro("antes"), "protocolado": uma_data(d["protocolado"] if "protocolado" in d else antes.get("protocolado")) or hoje().isoformat(),
                "mudou_em": uma_data(d.get("mudou_em")) or (antes.get("mudou_em") if antes.get("estado") == estado else hoje().isoformat())}  # fmt: skip
        if novo["protocolado"] > hoje().isoformat():
            raise HTTPException(400, "a data do protocolo está no futuro")
        with banco.abre() as b:
            b.execute("insert into pedidos values(?,?,?,?,?,?,?) on conflict(contrato,desde) do update set dados=excluded.dados, mudou=excluded.mudou", (secrets.token_urlsafe(9), i, r["empresa"], desde, json.dumps(novo, ensure_ascii=False), time.time(), time.time()))
        if antes.get("estado") != estado or antes.get("processo") != novo["processo"]:
            fez(u, f"{nome_contrato(r)}: pedido de {'repactuação' if novo['tipo'] == 'repactuacao' else 'reajuste'} em “{gestao.ETAPAS[estado]}”" + (f", processo {novo['processo']}" if novo["processo"] else ""), r["empresa"], f"/contratos/{i}#pedido")
        return {"pedido": pedido_de(i, r["empresa"])}

    def pedido_de(contrato_: str, empresa: str) -> dict | None:
        c = next((c for c in g.contratos(empresa) if c["id"] == contrato_), None)
        p = next((p for p in g.pedidos(empresa) if p["contrato"] == contrato_), None)
        return p and c and {**p, "parado": gestao.parado(p, c["s"]["fim"], hoje())}

    # --- notas a receber
    def regra_do_atraso(c: dict) -> dict:
        """Prazo para pagar, índice, juros e multa: o que a pessoa informou, ou o que foi lido no contrato."""
        aj, lido = c["ajustes"], pagamentos.prazo_do_contrato(c["dados"].get("pagamento"))
        return {"prazo": int(aj["prazo_pag"]) if aj.get("prazo_pag") else lido or pagamentos.PRAZO, "prazo_de": "informado" if aj.get("prazo_pag") else "contrato" if lido else "suposto", "prazo_lido": c["dados"].get("pagamento") or "",
                "indice": aj.get("ind_pag") or "IPCA", "indice_informado": bool(aj.get("ind_pag")), "juros": aj.get("juros") or 0, "multa": aj.get("multa") or 0, "indices": list(reajuste.SERIES)}

    def notas_de(empresa: str, contrato_: str = "") -> list[dict]:
        return sorted(({**n, **pagamentos.situacao(n, hoje())} for n in g.notas(empresa) if not contrato_ or n["contrato"] == contrato_), key=lambda n: (n["aberto"] == 0, n["vencimento"], n["numero"]))

    @app.get("/api/empresas/{empresa}/recebimentos")
    def ver_recebimentos(e: dict = Depends(minha_empresa)):
        cs = {c["id"]: c for c in g.contratos(e["id"]) if c["eh_contrato"]}
        ns = notas_de(e["id"])
        com = {n["contrato"] for n in ns}
        ordem = sorted(cs.values(), key=lambda c: (c["s"]["estado"] != "vigente", c["orgao"] or "", c["numero"] or ""))
        return {"notas": ns, "resumo": pagamentos.resumir(ns, hoje()), "contratos": [{**{k: c[k] for k in ("id", "orgao", "orgao_cnpj", "numero", "objeto", "cnpj")}, "vigente": c["s"]["estado"] == "vigente", **regra_do_atraso(c)} for c in ordem if c["id"] in com or not c["fora"] and c["s"]["estado"] in ("vigente", "incerto", "encerrado")]}

    def limpar_nota(d: dict, antes: dict, prazo: int) -> dict:
        numero = " ".join(str(d.get("numero", antes.get("numero")) or "").split())[:40]
        emissao, valor = uma_data(d.get("emissao", antes.get("emissao"))), um_numero(d.get("valor", antes.get("valor")), nome="valor da nota")
        if not numero or not emissao or not valor:
            raise HTTPException(400, "informe o número, a emissão e o valor da nota")
        vence = uma_data(d.get("vencimento", antes.get("vencimento"))) or (gestao.dia(emissao) + timedelta(days=prazo)).isoformat()
        pago = uma_data(d.get("pago_em", antes.get("pago_em")))
        if emissao > hoje().isoformat() or pago and pago > hoje().isoformat():
            raise HTTPException(400, "a data está no futuro")
        if vence < emissao or pago and pago < emissao:
            raise HTTPException(400, "o vencimento e o pagamento não podem vir antes da emissão")
        recebido = um_numero(d.get("valor_pago", antes.get("valor_pago")), nome="valor recebido") if pago else None
        return {"numero": numero, "emissao": emissao, "vencimento": vence, "valor": round(valor, 2), "pago_em": pago, "valor_pago": round(min(recebido, valor) if recebido is not None else valor, 2) if pago else None, "nota": " ".join(str(d.get("nota", antes.get("nota")) or "").split())[:200]}

    def nota_no_banco(b, i: str, contrato_: str, empresa: str, n: dict) -> int:
        dados = json.dumps({k: x for k, x in n.items() if k != "numero"}, ensure_ascii=False)
        return b.execute("insert or ignore into notas values(?,?,?,?,?,?)", (i, contrato_, empresa, n["numero"], dados, time.time())).rowcount

    @app.post("/api/empresas/{empresa}/notas")
    def novas_notas(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        """Uma nota ou a planilha inteira. A que já existe, pelo contrato e número, fica como estava."""
        ls = d.get("notas")
        if not isinstance(ls, list) or not ls or len(ls) > 2000 or not all(isinstance(x, dict) for x in ls):
            raise HTTPException(400, "mande de 1 a 2.000 notas por vez")
        cs = {c["id"]: c for c in g.contratos(e["id"])}
        limpas = []
        for k, x in enumerate(ls):
            c = cs.get(str(x.get("contrato") or ""))
            if not c:
                raise HTTPException(400, "escolha o contrato da nota")
            try:
                limpas.append((c, limpar_nota(x, {}, regra_do_atraso(c)["prazo"])))
            except HTTPException as erro:
                raise HTTPException(400, (f"linha {k + 1}: " if len(ls) > 1 else "") + erro.detail) from erro
        with banco.abre() as b:
            if b.execute("select count(*) from notas where empresa=?", (e["id"],)).fetchone()[0] + len(limpas) > MAX_NOTAS:
                raise HTTPException(409, "limite de notas atingido")
            n = sum(nota_no_banco(b, secrets.token_urlsafe(9), c["id"], e["id"], x) for c, x in limpas)
        if len(ls) == 1 and not n:
            raise HTTPException(409, "esta nota já está cadastrada neste contrato")
        fez(u, f"cadastrou a nota {limpas[0][1]['numero']} de {limpas[0][0]['orgao']}" if len(ls) == 1 else f"importou {n} notas", e["id"], f"/contratos/{limpas[0][0]['id']}" if len(ls) == 1 else "/recebimentos")
        return {"novas": n, "repetidas": len(limpas) - n}

    @app.put("/api/notas/{i}")
    def mudar_nota(i: str, u: dict = Depends(pessoa), d: dict = Body()):
        r = meu("notas", i, u)
        antes = {**json.loads(r["dados"]), "numero": r["numero"]}
        n = limpar_nota(d, antes, pagamentos.PRAZO)
        with banco.abre() as b:
            if b.execute("select 1 from notas where contrato=? and numero=? and id<>?", (r["contrato"], n["numero"], i)).fetchone():
                raise HTTPException(409, "já há uma nota com esse número neste contrato")
            b.execute("update notas set numero=?, dados=? where id=?", (n["numero"], json.dumps({k: x for k, x in n.items() if k != "numero"}, ensure_ascii=False), i))
        if n != antes:
            fez(u, f"nota {n['numero']}: " + (f"recebida em {gestao.br(gestao.dia(n['pago_em']))}, {gestao.reais(n['valor_pago'])}" if n["pago_em"] and n["pago_em"] != antes.get("pago_em") else "voltou a ficar em aberto" if antes.get("pago_em") and not n["pago_em"] else "mudou os dados"), r["empresa"], f"/contratos/{r['contrato']}")
        return {**n, **pagamentos.situacao(n, hoje())}

    @app.delete("/api/notas/{i}")
    def apagar_nota(i: str, u: dict = Depends(pessoa)):
        r = meu("notas", i, u)
        with banco.abre() as b:
            b.execute("delete from notas where id=?", (i,))
        fez(u, f"apagou a nota {r['numero']}", r["empresa"], f"/contratos/{r['contrato']}")
        return {"ok": True}

    @app.get("/api/contratos/{i}/cobranca")
    def conta_da_cobranca(i: str, indice: str = "", juros: str = "", multa: str = "", u: dict = Depends(pessoa)):
        """O que cobrar do órgão hoje, nota a nota, com a correção que o contrato prevê."""
        freia(f"cobranca:{u['id']}", 300, 3600)
        r = meu("carteira", i, u)
        c = abrir_contrato(r, hoje())
        regra = regra_do_atraso(c)
        indice = indice or regra["indice"]
        if indice not in (*reajuste.SERIES, "nenhum"):
            raise HTTPException(400, "esse índice não está disponível")
        j = um_numero(juros, TETO["juros"], "juro ao mês") if juros else regra["juros"]
        m = um_numero(multa, TETO["multa"], "percentual da multa") if multa else regra["multa"]
        try:
            serie = None if indice == "nenhum" else reajuste.serie(indice, cfg.dados)
        except ValueError as x:
            raise HTTPException(502, str(x)) from x
        with banco.ler() as b:
            e = dict(b.execute("select nome, cnpj from empresas where id=?", (r["empresa"],)).fetchone())
        return {**pagamentos.cobrar([n for n in g.notas(r["empresa"]) if n["contrato"] == i], hoje(), serie, j, m), **regra, "indice": indice, "juros": j, "multa": m, "hoje": hoje().isoformat(), "empresa": e}

    # --- concorrentes
    @app.get("/api/empresas/{empresa}/concorrentes")
    def ver_concorrentes(ufs: str = "", e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        """Quem atende o mesmo ramo, com a busca do radar. O desconto das maiores chega depois, em segundo plano."""
        freia(f"concorrentes:{u['id']}", 600, 3600)
        busca = radar.limpar(g.radar(e["id"]))
        if ufs:
            busca["ufs"] = radar.limpar({"palavras": [], "ufs": ufs.split(",")})["ufs"] if ufs != "todas" else []
        out = {"busca": busca, "ufs": radar.UFS, "empresas": [], "orgaos": [], "n_empresas": 0, "n_orgaos": 0, "contratos": 0, "lendo": False, "cobertura": v.indice.cobertura() if v.indice else None}
        if not v.indice or not busca["palavras"]:
            return out
        dia = hoje()
        marca = hashlib.sha256(json.dumps([busca["palavras"], busca.get("menos"), busca["ufs"]], sort_keys=True).encode()).hexdigest()[:12]
        chave = f"concorrentes:{e['cnpj'][:8]}:{marca}:{dia}"
        if not (r := v.indice.no_cofre([chave], 26 * 3600).get(chave)):
            clientes = {c["orgao_cnpj"] for c in g.contratos(e["id"]) if c["eh_contrato"] and c.get("orgao_cnpj")}
            r = concorrentes.agrupar(concorrentes.procurar(v.indice, busca, dia), e["cnpj"], clientes, dia)
            v.indice.por_no_cofre(chave, r)
        ch = hashlib.sha256("|".join(sorted(map(str.lower, busca["palavras"]))).encode()).hexdigest()[:12]
        ler = [x for x in r["empresas"] if not x["voce"]][: concorrentes.LER]
        compras = list(dict.fromkeys(c for x in ler for c in x["compras"]))
        lidas = v.indice.no_cofre([f"preco:{ch}:{c}" for c in compras], precos.VALE)
        falta = [c for c in compras if f"preco:{ch}:{c}" not in lidas]
        quando, falhou = v._sem_preco.get(ch, (0, 0))
        if falta and not (falhou and time.time() - quando < 900):
            v.ler_precos(ch, falta, busca["palavras"])
        for x in ler:
            x["desconto"] = concorrentes.desconto(x["nome"], {c: lidas[f"preco:{ch}:{c}"] for c in x["compras"] if f"preco:{ch}:{c}" in lidas})
        for x in r["empresas"]:
            x["cnpj"] = x.pop("raiz")
            for c in x["acabando"]:
                c["pncp"] = link_pncp(c["controle"])
        return {**out, **r, "lendo": ch in v._nos_precos, "lidas_de": len(ler)}

    # --- indicadores e raio-x do órgão
    @app.get("/api/empresas/{empresa}/indicadores")
    def ver_indicadores(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        cs = [c for c in g.contratos(e["id"]) if not c["fora"] and c["eh_contrato"] and c["s"]["estado"] == "vigente"]
        cs = list({raiox.chave({**c, "controle": c["id"]}): c for c in cs}.values())  # a mesma compra publicada várias vezes conta uma
        g.estimar(cs, hoje())
        g.com_pedidos(e["id"], cs)
        pedir = {c["id"] for c in a_pedir(cs)}
        r = indicadores.montar([c if c["id"] in pedir else {**c, "estimativa": None} for c in cs], g.notas(e["id"]), hoje())
        # a chance de continuar sai do raio-x de cada órgão, montado em segundo plano na primeira vez
        quais = list(dict.fromkeys(c["orgao_cnpj"] for c in r["acabam"]["lista"] if c.get("orgao_cnpj")))
        prontos = v.indice.no_cofre([v.chave_orgao(o) for o in quais], 26 * 3600) if v.indice else {}
        for o in quais:
            if v.indice and v.chave_orgao(o) not in prontos:
                v.montar_orgao(o)
        for c in r["acabam"]["lista"]:
            x = prontos.get(v.chave_orgao(c["orgao_cnpj"])) if c.get("orgao_cnpj") else None
            c["continuidade"] = x and {k: x["continuidade"][k] for k in ("casos", "ficou", "minimo")}
        return {**r, "pais": orgao.NO_PAIS, "lendo": any(o in v._nos_orgaos for o in quais), "hoje": hoje().isoformat()}

    @app.get("/api/orgaos/{cnpj}")
    def ver_orgao(cnpj: str, empresa: str = "", u: dict = Depends(pessoa)):
        """Como um órgão compra: quando assina, de quem, e se troca de fornecedor. Só dados públicos."""
        freia(f"orgao:{u['id']}", 300, 3600)
        n = cnpj_valido(cnpj)
        if not n or not v.indice:
            raise HTTPException(404, "órgão não encontrado")
        x = v.indice.no_cofre([v.chave_orgao(n)], 26 * 3600).get(v.chave_orgao(n)) or v.fazer_orgao(n)
        if not x["orgao"]:
            raise HTTPException(404, "nenhum contrato deste órgão no período que temos")
        meu = next((e["cnpj"][:8] for e in g.empresas(u["id"], u["so"]) if e["id"] == empresa), "")
        for f in x["fornecedores"]:
            f["voce"] = bool(meu) and f.pop("raiz") == meu
            f.pop("raiz", None)
        x["acabando"] = [{**c, "pncp": link_pncp(c["controle"])} for c in x["acabando"] if not meu or c["raiz"] != meu][:6]
        for p in x["continuidade"]["exemplos"]:
            for k in ("antes", "depois"):
                p[k]["pncp"] = link_pncp(p[k]["controle"])
        return {**x, "cnpj": n, "cobertura": v.indice.cobertura()}

    # --- sanções
    @app.get("/api/empresas/{empresa}/sancoes")
    def ver_sancoes(e: dict = Depends(minha_empresa)):
        return {"dia": sancoes.dia(v.indice), "quem": g.sancoes(e, hoje())}

    @app.post("/api/empresas/{empresa}/sancoes")
    def vigiar(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        n = cnpj_valido(str(d.get("cnpj") or ""))
        if not n:
            raise HTTPException(400, "confira o CNPJ: os dígitos não batem")
        if n[:8] == e["cnpj"][:8]:
            raise HTTPException(409, "este CNPJ é da própria empresa, que já é conferida")
        if len(g.vigiados(e["id"])) >= 200:
            raise HTTPException(409, "limite de 200 parceiros atingido")
        nome = " ".join(str(d.get("nome") or "").split())[:160] or next((c["nome"] for c in v.indice.do_fornecedor(n) if c["nome"]), "") if v.indice else ""
        with banco.abre() as b:
            b.execute("insert or replace into vigiados values(?,?,?,?)", (e["id"], n, nome or "Parceiro sem nome", time.time()))
        fez(u, f"passou a conferir as sanções de {nome or n}", e["id"], "/sancoes")
        return ver_sancoes(e)

    @app.delete("/api/empresas/{empresa}/sancoes/{cnpj}")
    def deixar_de_vigiar(cnpj: str, e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        with banco.abre() as b:
            b.execute("delete from vigiados where empresa=? and cnpj=?", (e["id"], cnpj))
        fez(u, f"deixou de conferir as sanções de {cnpj}", e["id"], "/sancoes")
        return ver_sancoes(e)

    # --- balanço
    @app.get("/api/empresas/{empresa}/balanco")
    def ver_balanco(e: dict = Depends(minha_empresa)):
        x = json.loads(e["balanco"])
        return {"balanco": x, "campos": balanco.CAMPOS, **contas_do_balanco(x)}

    def contas_do_balanco(x: dict) -> dict:
        return {"indices": {k: balanco.duas_casas(k, n) for k, n in balanco.indices(x).items()}, "nomes": balanco.NOMES, "formulas": balanco.FORMULAS, "avisos": balanco.avisos(x)}

    @app.put("/api/empresas/{empresa}/balanco")
    def mudar_balanco(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        x = {}
        for k in balanco.CAMPOS:
            if d.get(k) in (None, ""):
                continue
            try:
                n = float(d[k])
            except (TypeError, ValueError) as err:
                raise HTTPException(400, f"confira o valor de {balanco.CAMPOS[k].lower()}") from err
            if not abs(n) < 1e13 or n < 0 and k != "patrimonio":  # só o patrimônio pode ser negativo
                raise HTTPException(400, f"confira o valor de {balanco.CAMPOS[k].lower()}")
            x[k] = round(n, 2)
        if x:
            ano = str(d.get("exercicio") or "")
            if not re.fullmatch(r"20\d\d", ano) or int(ano) > hoje().year:
                raise HTTPException(400, "diga o ano do balanço")
            x["exercicio"] = int(ano)
        g.campos("empresas", e["id"], balanco=json.dumps(x))
        fez(u, f"cadastrou os números do balanço de {x['exercicio']}" if x else "apagou os números do balanço", e["id"], "/balanco")
        return {"balanco": x, "campos": balanco.CAMPOS, **contas_do_balanco(x)}

    @app.get("/api/contratos/{i}")
    def contrato(i: str, u: dict = Depends(pessoa)):
        r = meu("carteira", i, u)
        c = abrir_contrato(r, hoje())
        ts = [{"nome": f"{t.get('tipoTermoContratoNome') or 'Termo'} {t.get('numeroTermoContrato') or ''}".strip(), "data": str(t.get("dataAssinatura") or "")[:10], "fim": str(t.get("dataVigenciaFim") or "")[:10],
               "valor": t.get("valorAcrescido") or None, "texto": " ".join(str(t.get("informativoObservacao") or t.get("objetoTermoContrato") or "").split())[:600]} for t in c["termos"] or []]  # fmt: skip
        regras = []
        a = banco.analise(c["leitura"]) if c["leitura"] else None
        if a and a["estado"] == "pronta":
            regras = json.loads((fila.pasta(a["id"]) / "relatorio.json").read_text(encoding="utf-8"))["regras"]
        g.estimar([c], hoje())
        ano = raiox.fez_ano(c["s"], hoje()) if c["eh_contrato"] and c["s"]["estado"] == "vigente" and not c["fora"] else None
        return {**enxuto(c), "estimativa": c.get("estimativa"), "fez_ano": ano and ano.isoformat(), "empresa": r["empresa"], "termos": sorted(ts, key=lambda t: t["data"]), "regras": regras, "leitura_estado": a["estado"] if a else "", "leitura_erro": a["erro"] if a else "", "enviado": bool(a and a["endereco"].startswith("contrato:avulso:")), "pedido": pedido_de(i, r["empresa"]),
                "aditivo": aditivo.limite(c, c["termos"], c["ajustes"]), "notas": notas_de(r["empresa"], i), "cobranca": regra_do_atraso(c)}

    @app.put("/api/contratos/{i}")
    def ajustar(i: str, u: dict = Depends(pessoa), d: dict = Body()):
        r = meu("carteira", i, u)
        velho = json.loads(r["ajustes"])
        aj = dict(velho)
        for k, tipo in AJUSTES.items():
            if k in d:
                aj[k] = uma_data(d[k]) if tipo == "data" else um_numero(d[k], TETO.get(k, 1e12)) if tipo == "numero" else bool(d[k]) if tipo == "sim" else " ".join(str(d[k] or "").split())[:300]
        aj = {k: x for k, x in aj.items() if x or isinstance(x, float)}  # zero digitado vale: "nenhum acréscimo"
        if aj.get("ind_pag") not in (None, *reajuste.SERIES, "nenhum"):
            raise HTTPException(400, "esse índice não está disponível")
        campos = {"ajustes": json.dumps(aj, ensure_ascii=False)}
        if "fora" in d:
            campos["fora"] = int(bool(d["fora"]))
        g.campos("carteira", i, **campos)
        mostra = lambda k, x: f"{x:g}".replace(".", ",") if isinstance(x, float) and x < 1000 else gestao.reais(x) if isinstance(x, float) else "vazio" if not x else gestao.br(gestao.dia(x)) if AJUSTES[k] == "data" else "sim" if x is True else aspas(x, 80)
        mudou = [f"{NOME_AJUSTE[k]}: {mostra(k, velho.get(k))} → {mostra(k, aj.get(k))}" for k in AJUSTES if velho.get(k) != aj.get(k)]
        if campos.get("fora", r["fora"]) != r["fora"]:
            mudou.append("ocultou da lista" if campos["fora"] else "voltou a mostrar")
        if mudou:
            fez(u, f"{nome_contrato(r)}: " + "; ".join(mudou), r["empresa"], f"/contratos/{i}")
        return {"ok": True}

    @app.post("/api/contratos/{i}/ler")
    def ler(i: str, u: dict = Depends(pessoa)):
        r = meu("carteira", i, u)
        freia(f"ler:{u['id']}", 60, 3600)
        if r["leitura"]:
            a = banco.analise(r["leitura"])
            if a and a["estado"] != "falhou":
                return {"ok": True}
            fila.remover(r["leitura"])
            g.campos("carteira", i, leitura="")
        fez(u, f"{nome_contrato(r)}: pediu a leitura do contrato assinado", r["empresa"], f"/contratos/{i}")
        v.ja.submit(v.ler_contrato, i, u["id"])
        return {"ok": True}

    def conta_reajuste(c: dict, s: dict, onde: str, base: date | None, lido: str, indice: str, de: str, valor: str, meses: str = "") -> dict:
        rea, fim, prorrogou = s["reajuste"], s["fim"], s["prorrogou"]
        ultimo, atual = (rea or {}).get("ultimo"), (rea or {}).get("valor")
        if de:
            base, onde = gestao.dia(uma_data(de)), "informada por você"
        elif base and ultimo:
            if (b := reajuste.contar_de(base, ultimo)) != base:
                base, onde = b, "aniversário do último reajuste publicado"
        indice = indice or (lido if lido in reajuste.SERIES else "")
        if indice and indice not in reajuste.SERIES:
            raise HTTPException(400, "esse índice não está disponível")
        try:
            quanto = float(valor) if valor else atual or c["valor"]
        except ValueError as x:
            raise HTTPException(400, "confira o valor") from x
        if quanto is not None and not 0 <= quanto < 1e12:
            raise HTTPException(400, "confira o valor")
        if meses and not (meses.isdigit() and 1 <= int(meses) <= 600):
            raise HTTPException(400, "confira os meses")
        cobre = int(meses) if meses else s["cobre"]
        out = {"meses": cobre or None, "meses_duvida": not meses and s["cobre_duvida"], "indices": list(reajuste.SERIES), "lido": lido, "indice": indice, "de": base and base.isoformat(), "de_onde": onde, "valor_pedido": quanto, "valor_termo": atual if quanto == atual else None, "aditivo_valor": any(t.get("valorAcrescido") or t.get("qualificacaoAcrescimoSupressao") for t in c.get("termos") or [])}
        if not indice or not base:
            return {**out, "motivo": "indice" if not indice else "data"}
        try:
            r = reajuste.conta(reajuste.serie(indice, cfg.dados), base, quanto, hoje(), fim)
        except ValueError as x:
            raise HTTPException(502, str(x)) from x
        if cobre and r.get("diferenca", 0) > 0:
            aniv = date.fromisoformat(r["aniversario"])
            r |= reajuste.parcelas(r["diferenca"], cobre, max(aniv, gestao.dia(c.get("inicio")) or aniv), hoje(), fim)
        if r.get("anos"):
            r["periodos"] = reajuste.periodos(reajuste.serie(indice, cfg.dados), base, quanto, cobre, gestao.dia(c.get("inicio")), hoje(), fim, prorrogou)
            r["atrasado_total"] = round(sum(p["atrasado"] for p in r["periodos"]), 2)
        return {**out, **r}

    @app.get("/api/contratos/{i}/reajuste")
    def conta_do_reajuste(i: str, indice: str = "", de: str = "", valor: str = "", meses: str = "", u: dict = Depends(pessoa)):
        freia(f"reajuste:{u['id']}", 200, 3600)
        r = meu("carteira", i, u)
        c = abrir_contrato(r, hoje())
        aj, dados = c["ajustes"], c["dados"]
        base = gestao.dia(aj.get("reajuste") or dados.get("data_base") or c.get("assinatura") or c.get("inicio"))
        onde = "informada por você" if aj.get("reajuste") else dados["base_onde"] or "assinatura do contrato"
        falta = not aj.get("reajuste") and not dados.get("data_base") and not c["manual"] and v.indice and not (c["s"]["reajuste"] or {}).get("ultimo")
        if falta and "orcamento" not in dados and i not in v._no_edital:
            v._no_edital.add(i)
            v.ja.submit(v.achar_orcamento, i)
        with banco.ler() as b:
            e = dict(b.execute("select nome, cnpj from empresas where id=?", (r["empresa"],)).fetchone())
        return {**conta_reajuste(c, c["s"], onde, base, dados.get("reajuste") or "", indice, de, valor, meses), "empresa": e, "procurando": i in v._no_edital, "orcamento": dados.get("orcamento") if onde.endswith("edital") else None}

    # --- radar
    def ja_vistas(empresa: str, r: dict) -> None:
        """O que já está aberto aparece na tela; aviso, só do que chegar depois."""
        ja = [(empresa, x["controle"], time.time()) for x in em_aberto(radar.limpar(r))]
        with banco.abre() as b:
            b.executemany("insert or ignore into vistas(empresa,controle,estado,quando) values(?,?,'avisada',?)", ja)

    def montar_busca(e: dict, com_receita: bool = True, de_novo: bool = False) -> None:
        """As palavras e os estados da busca, tirados dos contratos da empresa; sem contratos, da atividade registrada
        na Receita. A pessoa ajusta depois. Nunca passa por cima do que ela escolheu, a não ser que ela peça."""
        r = g.radar(e["id"])
        if not v.indice or not de_novo and (r.get("palavras") or r.get("montada") == "sem"):
            return
        meus = [c for c in g.contratos(e["id"]) if c["eh_contrato"]]
        frases, ufs, de = radar.sugerir(v.indice, [c["objeto"] or "" for c in meus]), radar.onde_atua(meus), "contratos"
        if not frases:
            if not com_receita:
                return
            d = cadastro.buscar(e["cnpj"]) or {}
            frases, ufs, de = radar.sugerir(v.indice, d.get("atividades") or [], 4), [u for u in radar.UFS if u == d.get("uf")], "receita"
        if frases:
            r |= {**radar.limpar({**r, "palavras": frases, "ufs": ufs}), "montada": de}
            ja_vistas(e["id"], r)
        elif not r.get("palavras"):
            r["montada"] = "sem"  # não pergunta à Receita a cada visita
        g.campos("empresas", e["id"], radar=json.dumps(r, ensure_ascii=False))

    @app.post("/api/empresas/{empresa}/radar/montar")
    def remontar_busca(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        freia(f"montar:{e['id']}", 10, 3600)
        montar_busca(e, de_novo=True)
        r = g.radar(e["id"])
        fez(u, "refez a busca do ramo pelo histórico da empresa: " + aspas(", ".join(r.get("palavras") or [])), e["id"], "/abertas")
        return {"ok": True, "palavras": r.get("palavras") or []}

    @app.get("/api/empresas/{empresa}/radar")
    def ver_radar(e: dict = Depends(minha_empresa)):
        montar_busca(e)
        g_, dia = g.radar(e["id"]), hoje()
        busca = radar.limpar(g_)
        segue = {c["controle"] for c in g_.get("segue") or []}
        out = {"busca": busca, "ufs": radar.UFS, "empresa": ficha_empresa(e), "cobertura": v.indice.cobertura() if v.indice else None, "itens": [], "total": 0, "sugestoes": [], "conferindo": False, "montada": g_.get("montada")}
        if not v.indice:
            return out
        meus = [c for c in g.contratos(e["id"]) if c["eh_contrato"]]
        if not busca["palavras"]:
            return {**out, "sugestoes": radar.sugerir(v.indice, [c["objeto"] or "" for c in meus]), "minhas_ufs": sorted({c["uf"] for c in meus if c["uf"]})}
        clientes = {c["orgao_cnpj"] for c in meus}
        achados = v.indice.lembrar(("radar", json.dumps(busca), e["cnpj"][:8], dia), 600, lambda: radar.procurar(v.indice, busca, e["cnpj"], dia))
        sabidos = v.indice.termos_guardados([c["controle"] for c in achados], 7 * 24 * 3600)
        itens = [x for c in achados if (x := radar.com_termos(c, sabidos.get(c["controle"]), dia))]
        itens = radar.juntar(sorted(itens, key=lambda c: c["fim"]), busca["minimo"])
        falta = [c["controle"] for c in itens[:60] if not c["conferido"]]
        # a chave leva as palavras: mudou a busca, muda o que procurar no plano
        chave = {c["controle"]: f"plano:{c['controle']}:{c['fim']}:{hashlib.sha256('|'.join(sorted(c['achou'])).encode()).hexdigest()[:10]}" for c in itens[:60]}
        planos = v.indice.no_cofre(list(chave.values()), pca.VALE)
        planos = {k: p for k, p in planos.items() if p["situacao"] != "falhou"}
        sem = [(chave[c["controle"]], c) for c in itens[:60] if chave[c["controle"]] not in planos]
        if falta or sem and time.time() - v.planos_em.get(e["id"], 0) > 600:
            v.planos_em[e["id"]] = time.time()
            v.conferir_radar(e["id"], falta, sem)
        campos = ("controle", "orgao", "unidade", "municipio", "uf", "objeto", "nome", "valor", "inicio", "fim", "dias", "conferido", "conferir", "aditivos", "achou", "mais")
        return {**out, "total": len(itens), "conferindo": e["id"] in v._no_radar, "trocas": faltou(busca, itens, "select distinct objeto from contratos where fim between ? and ?", ((dia + timedelta(radar.DE)).isoformat(), (dia + timedelta(radar.ATE)).isoformat())),
                "itens": [{**{k: c[k] for k in campos}, "cliente": c["orgao_cnpj"] in clientes, "segue": c["controle"] in segue, "plano": planos.get(chave.get(c["controle"])), "pncp": link_pncp(c["controle"])} for c in itens[:200]]}  # fmt: skip

    @app.put("/api/empresas/{empresa}/radar")
    def mudar_radar(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        r = g.radar(e["id"])
        if "palavras" in d:
            r |= radar.limpar(d) | {"montada": ""}
            fez(u, "mudou a busca do ramo para " + aspas(", ".join(r["palavras"])) + (" em " + ", ".join(r["ufs"]) if r["ufs"] else ""), e["id"], "/abertas")
            if v.indice:
                ja_vistas(e["id"], r)
        if (c := str(d.get("seguir") or "")) and bool(d.get("sim")) != any(x["controle"] == c for x in r.get("segue") or []):
            r["segue"] = [x for x in r.get("segue") or [] if x["controle"] != c]
            if d.get("sim"):
                x = v.indice.um(c) if v.indice else None
                if not x:
                    raise HTTPException(404, "contrato não encontrado")
                if len(r["segue"]) >= 100:
                    raise HTTPException(409, "limite de 100 contratos no radar")
                x = radar.com_termos(x, v.indice.termos_guardados([c], 1e9).get(c), hoje()) or x
                r["segue"].append({k: x[k] for k in ("controle", "orgao", "objeto", "fim")})
                fez(u, f"passou a acompanhar no radar o contrato de {x['orgao']}", e["id"], "/radar")
            else:
                fez(u, "deixou de acompanhar um contrato no radar", e["id"], "/radar")
        g.campos("empresas", e["id"], radar=json.dumps(r, ensure_ascii=False))
        return {"ok": True}

    def faltou(busca: dict, achados: list[dict], sql: str, args: tuple) -> dict:
        """Palavras parecidas para as frases que não acharam nada."""
        frases = [p for p in busca["palavras"] if not any(p in x["achou"] for x in achados)]
        if not frases or not v.indice:
            return {}
        with v.indice.abre() as b:
            return trocas([r[0] or "" for r in b.execute(sql, args)], frases)

    # --- licitações abertas
    def quantas() -> int:
        with v.indice.abre() as b:  # chegou licitação nova, a busca é refeita
            return b.execute("select count(*) from abertas").fetchone()[0]

    def em_aberto(busca: dict) -> list[dict]:
        if not v.indice:
            return []
        return [x for x in v.indice.lembrar(("abertas", json.dumps(busca), quantas()), 180, lambda: abertas.procurar(v.indice, busca)) if x["fim"] > abertas.agora()]

    def achar_abertas(e: dict, u: dict) -> tuple[dict, list[dict]]:
        busca = radar.limpar(g.radar(e["id"]))
        def conta():
            achados = em_aberto(busca)
            return abertas.com_carteira(achados, [c for c in g.contratos(e["id"]) if c["eh_contrato"]], v.indice.peso()) if achados else []

        achados = [x for x in v.indice.lembrar(("carteira", e["id"], json.dumps(busca), quantas()), 180, conta) if x["fim"] > abertas.agora()] if v.indice else []
        nao = {r["controle"]: r["quem"] for r in vistas(e["id"]) if r["estado"] == "nao"}
        with banco.ler() as b:
            mesa = {}
            for r in b.execute("select a.id, a.endereco, m.empresa, m.decisao from analises a left join mesa m on m.analise=a.id where a.usuario=? and a.estado in ('fila','lendo','pronta') and a.endereco like 'http%'", (u["id"],)):
                if r["empresa"] in (e["id"], None) and (u["so"] is None or r["empresa"]):
                    mesa[pncp.identificar(r["endereco"])] = (r["id"], r["decisao"] or "")
        for x in achados:
            x["pncp"] = abertas.link(x["controle"])
            x["analise"], x["decisao"] = mesa.get(pncp.identificar(x["pncp"]), ("", ""))
            x["nao"], x["nao_quem"] = x["controle"] in nao, nao.get(x["controle"], "")
            x["modalidade"] = abertas.MODALIDADES.get(x["modalidade"], "")
        return busca, achados

    @app.get("/api/empresas/{empresa}/abertas")
    def ver_abertas(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        out = {"ufs": radar.UFS, "itens": [], "total": 0, "sugestoes": [], "cobertura": abertas.cobertura(v.indice) if v.indice else None}
        montar_busca(e)
        busca, achados = achar_abertas(e, u)
        out |= {"busca": busca, "montada": g.radar(e["id"]).get("montada")}
        if v.indice and not busca["palavras"]:
            meus = [c for c in g.contratos(e["id"]) if c["eh_contrato"]]
            return {**out, "sugestoes": radar.sugerir(v.indice, [c["objeto"] or "" for c in meus]), "minhas_ufs": sorted({c["uf"] for c in meus if c["uf"]})}
        return {**out, "total": len(achados), "itens": achados[:600], "trocas": faltou(busca, achados, "select objeto from abertas where fim>?", (abertas.agora(),))}

    @app.put("/api/empresas/{empresa}/abertas")
    def descartar_aberta(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        c = str(d.get("controle") or "")
        if not abertas.link(c):
            raise HTTPException(400, "licitação não encontrada na lista")
        with banco.abre() as b:
            b.execute("insert or replace into vistas values(?,?,?,?,?)", (e["id"], c, "nao" if d.get("nao") else "avisada", u["meu_email"], time.time()))
        with v.indice.abre() if v.indice else contextlib.nullcontext() as b:
            r = b and b.execute("select objeto from abertas where controle=?", (c,)).fetchone()
        fez(u, ("tirou da lista" if d.get("nao") else "pôs de volta na lista") + f" a licitação aberta {c}" + (f" ({r['objeto'][:80].strip()})" if r and r["objeto"] else ""), e["id"], "/abertas")
        return {"ok": True}

    # --- preços
    @app.get("/api/empresas/{empresa}/precos")
    def ver_precos(q: str = "", ufs: str = "", e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        """Preços unitários vencedores de contratações parecidas. Sem `q`, usa as palavras do radar."""
        freia(f"precos:{u['id']}", 900, 3600)
        do_radar = radar.limpar(g.radar(e["id"]))
        b_ = radar.limpar({"palavras": q.split(",") if q else do_radar["palavras"], "menos": do_radar["menos"] if not q else [], "ufs": [x for x in ufs.split(",") if x]})
        out = {"busca": b_, "ufs": radar.UFS, "itens": [], "compras": 0, "lidas": 0, "lendo": False, "falhou": 0, "cobertura": v.indice.cobertura() if v.indice else None, "sugestoes": []}
        if not v.indice:
            return out
        if not b_["palavras"]:
            return {**out, "sugestoes": radar.sugerir(v.indice, [c["objeto"] or "" for c in g.contratos(e["id"]) if c["eh_contrato"]])}
        casos, evita = ([radar._casa(p) for p in b_[k]] for k in ("palavras", "menos"))
        cs = precos.procurar(v.indice, casos, evita, b_["ufs"], hoje())
        n = len(cs)
        cs = cs[: precos.COMPRAS]
        chave = hashlib.sha256("|".join(sorted(map(str.lower, b_["palavras"]))).encode()).hexdigest()[:12]
        lidas = v.indice.no_cofre([f"preco:{chave}:{c['compra']}" for c in cs], precos.VALE)
        falta = [c["compra"] for c in cs if f"preco:{chave}:{c['compra']}" not in lidas]
        quando, falhou = v._sem_preco.get(chave, (0, 0))
        if falta and not (falhou and time.time() - quando < 900):
            v.ler_precos(chave, falta, b_["palavras"])
        linhas = [precos.linha(c, i) for c in cs for i in lidas.get(f"preco:{chave}:{c['compra']}") or []]
        return {**out, "compras": n, "maximo": precos.MAXIMO, "lidas": len(lidas), "de": len(cs), "lendo": chave in v._nos_precos, "falhou": 0 if chave in v._nos_precos else len(falta), "resumo": precos.resumo(linhas),
                "itens": [{**x, "pncp": link_pncp(x["controle"])} for x in linhas]}

    # --- atestados
    def pdf_atestado(token: str) -> Path:
        assert re.fullmatch(r"[\w-]{10,40}", token)
        return cfg.dados / "atestados" / f"{token}.pdf"

    def limpar_atestado(d: dict) -> dict:
        texto = lambda k, n: " ".join(str(d.get(k) or "").split())[:n]
        ini, fim = uma_data(d.get("inicio")), uma_data(d.get("fim"))
        if len(texto("objeto", 1000)) < 5:
            raise HTTPException(400, "diga o que o atestado comprova")
        if ini and fim and ini > fim:
            raise HTTPException(400, "o início está depois do fim")
        qs = []
        for q in list(d.get("quantidades") or [])[:40]:
            try:
                n = float(q["quanto"])
            except (TypeError, ValueError, KeyError) as x:
                raise HTTPException(400, "confira as quantidades") from x
            if q.get("unidade") not in atestados.UNIDADES or not 0 < n < 1e12:
                raise HTTPException(400, "confira as quantidades")
            qs.append({"quanto": n, "unidade": q["unidade"], "o_que": " ".join(str(q.get("o_que") or "").split())[:120]})
        return {"orgao": texto("orgao", 200), "objeto": texto("objeto", 1000), "inicio": ini, "fim": fim, "quantidades": qs, "conselho": bool(d.get("conselho") or texto("cat", 40)), "cat": texto("cat", 40), "profissional": texto("profissional", 120)}

    @app.get("/api/empresas/{empresa}/atestados")
    def ver_atestados(e: dict = Depends(minha_empresa)):
        ls = g.atestados(e["id"])
        tem = {a["contrato"] for a in ls}
        # contrato com seis meses de execução já costuma render atestado; os maiores primeiro
        pode = []
        for c in g.contratos(e["id"]):
            ini, fim = gestao.dia(c.get("inicio") or c.get("assinatura")), gestao.dia(c["s"]["fim"])
            if c["id"] in tem or c["fora"] or not c["eh_contrato"] or not ini or c["s"]["estado"] not in ("vigente", "encerrado", "incerto"):
                continue
            meses = round((min(fim or hoje(), hoje()) - ini).days / 30.4375)
            if meses >= 6 or c["s"]["estado"] == "encerrado" and meses >= 1:
                pode.append({"id": c["id"], "orgao": c["orgao"], "unidade": c["unidade"], "objeto": c["objeto"], "numero": c["numero"], "valor": c["valor"], "inicio": ini.isoformat(), "fim": c["s"]["fim"], "meses": meses, "acabou": c["s"]["estado"] == "encerrado"})
        pode.sort(key=lambda c: -(c["valor"] or 0))
        return {"atestados": ls, "unidades": list(atestados.UNIDADES), "pedir": pode[:200], "empresa": {"nome": e["nome"], "cnpj": e["cnpj"]}}

    @app.post("/api/empresas/{empresa}/atestados")
    def novo_atestado(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        dados = limpar_atestado(d)
        arq, i, contrato_ = str(d.get("arquivo") or ""), str(d.get("id") or ""), str(d.get("contrato") or "")
        if arq and (not re.fullmatch(rf"{re.escape(e['id'])}\.[\w-]{{16,24}}", arq) or not pdf_atestado(arq.replace(".", "-")).exists()):
            raise HTTPException(400, "envie o arquivo de novo")
        # o mesmo atestado duas vezes contaria em dobro na soma
        igual = lambda a: (a["inicio"], a["fim"], sorted((q["unidade"], q["quanto"]) for q in a["quantidades"]))
        if (dados["quantidades"] or dados["inicio"]) and any(a["id"] != i and igual(a) == igual(dados) and atestados.parecenca(a["objeto"], dados["objeto"])[0] >= 0.5 for a in g.atestados(e["id"])):
            raise HTTPException(409, "este atestado já está na lista, com o mesmo período e as mesmas quantidades")
        novo = not i
        with banco.abre() as b:
            if contrato_ and not b.execute("select 1 from carteira where id=? and empresa=?", (contrato_, e["id"])).fetchone():
                raise HTTPException(404, "contrato não encontrado")
            if i:
                if not b.execute("update atestados set dados=? where id=? and empresa=?", (json.dumps(dados, ensure_ascii=False), i, e["id"])).rowcount:
                    raise HTTPException(404, "atestado não encontrado")
            else:
                if b.execute("select count(*) from atestados where empresa=?", (e["id"],)).fetchone()[0] >= 1000:
                    raise HTTPException(409, "limite de atestados atingido")
                i = secrets.token_urlsafe(9)
                b.execute("insert into atestados values(?,?,?,?,?,?)", (i, e["id"], json.dumps(dados, ensure_ascii=False), arq.replace(".", "-"), contrato_, time.time()))
        fez(u, ("cadastrou" if novo else "mudou") + " o atestado " + aspas(dados["objeto"]), e["id"], "/atestados")
        return {"id": i}

    @app.post("/api/empresas/{empresa}/atestado")
    async def ler_atestado(req: Request, empresa: str):
        """Guarda o PDF e devolve um rascunho para a pessoa conferir. Sem confirmação, o arquivo some em um dia."""
        from starlette.concurrency import run_in_threadpool

        u = await run_in_threadpool(app.state.quem_e, req)
        e = await run_in_threadpool(minha_empresa, empresa, u)
        freia(f"certidao:{u['id']}", 120, 3600)
        partes, n = [], 0
        async for p in req.stream():
            n += len(p)
            if n > 20_000_000:
                raise HTTPException(413, "o atestado passa de 20 MB")
            partes.append(p)
        dados = b"".join(partes)
        if not dados.startswith(b"%PDF"):
            raise HTTPException(415, "envie o atestado em PDF")
        r = await run_in_threadpool(_ler_pdf, dados, "atestado", ["--cnpj", e["cnpj"]])
        token = f"{e['id']}.{secrets.token_urlsafe(12)}"
        arq = pdf_atestado(token.replace(".", "-"))
        arq.parent.mkdir(mode=0o700, exist_ok=True)
        await run_in_threadpool(arq.write_bytes, dados)
        return {**r, "arquivo": token}

    @app.get("/api/atestados/{i}/arquivo")
    def arquivo_atestado(i: str, u: dict = Depends(pessoa)):
        r = meu("atestados", i, u)
        if not r["arquivo"] or not pdf_atestado(r["arquivo"]).exists():
            raise HTTPException(404, "este atestado foi cadastrado sem arquivo")
        return Response(pdf_atestado(r["arquivo"]).read_bytes(), media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="atestado.pdf"'})

    @app.delete("/api/atestados/{i}")
    def apagar_atestado(i: str, u: dict = Depends(pessoa)):
        r = meu("atestados", i, u)
        with banco.abre() as b:
            b.execute("delete from atestados where id=?", (i,))
        if r["arquivo"]:
            pdf_atestado(r["arquivo"]).unlink(missing_ok=True)
        fez(u, "apagou o atestado " + aspas(json.loads(r["dados"])["objeto"]), r["empresa"], "/atestados")
        return {"ok": True}

    @app.put("/api/empresas/{empresa}/responsavel")
    def responsavel(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        """Põe a mesma pessoa em vários contratos de uma vez."""
        quem = " ".join(str(d.get("responsavel") or "").split())[:200]
        ids = {str(i) for i in list(d.get("ids") or [])[:5000]}
        with banco.abre() as b:
            n = 0
            for r in b.execute("select id, ajustes from carteira where empresa=?", (e["id"],)).fetchall():
                if r["id"] in ids:
                    aj = {k: x for k, x in {**json.loads(r["ajustes"]), "responsavel": quem}.items() if x}
                    n += b.execute("update carteira set ajustes=? where id=?", (json.dumps(aj, ensure_ascii=False), r["id"])).rowcount
        if n:
            fez(u, (f"pôs {quem} como responsável por " if quem else "tirou o responsável de ") + (f"{n} contratos" if n > 1 else "1 contrato"), e["id"], "/contratos")
        return {"mudados": n}

    @app.delete("/api/contratos/{i}")
    def apagar_contrato(i: str, u: dict = Depends(pessoa)):
        r = meu("carteira", i, u)
        if not r["controle"].startswith("manual:"):
            raise HTTPException(409, "este contrato vem do PNCP; use Ocultar")
        with banco.abre() as b:
            b.execute("delete from carteira where id=?", (i,))
        fez(u, "apagou o " + nome_contrato(r), r["empresa"])
        return {"ok": True}

    # --- documentos
    @app.get("/api/empresas/{empresa}/papeis")
    def papeis(e: dict = Depends(minha_empresa)):
        return {"papeis": g.papeis(e["id"]), "tipos": [{"tipo": k, "nome": rotulo(k), "grupo": t[0], "prazo": k in gestao.DIRETOS} for k, t in TIPOS.items() if k not in ("outro_documento", "sicaf")]}

    @app.post("/api/empresas/{empresa}/papeis")
    def novo_papel(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa), d: dict = Body()):
        tipo, val = str(d.get("tipo") or ""), uma_data(d.get("validade"))
        if tipo not in TIPOS or tipo in ("outro_documento", "sicaf"):
            raise HTTPException(400, "escolha o tipo do documento")
        if tipo in gestao.DIRETOS and not val:
            raise HTTPException(400, "informe a validade desta certidão")
        if len(g.papeis(e["id"])) >= 500:
            raise HTTPException(409, "limite de documentos atingido")
        i = g.novo_papel(e["id"], tipo, " ".join(str(d.get("nome") or "").split()), val, str(d.get("trocar") or ""))
        fez(u, ("trocou" if d.get("trocar") else "cadastrou") + f" o documento {rotulo(tipo)}" + (f", válido até {gestao.br(gestao.dia(val))}" if val else ""), e["id"], "/documentos")
        return {"id": i}

    @app.delete("/api/papeis/{i}")
    def apagar_papel(i: str, u: dict = Depends(pessoa)):
        r = meu("papeis", i, u)
        with banco.abre() as b:
            b.execute("delete from papeis where id=?", (i,))
        fez(u, "apagou o documento " + rotulo(r["tipo"]), r["empresa"], "/documentos")
        return {"ok": True}

    @app.post("/api/empresas/{empresa}/certidao")
    async def certidao(req: Request, empresa: str):
        """Lê tipo e validade e apaga o arquivo. Nada é salvo: a pessoa confirma antes."""
        from starlette.concurrency import run_in_threadpool

        u = await run_in_threadpool(app.state.quem_e, req)
        e = await run_in_threadpool(minha_empresa, empresa, u)
        freia(f"certidao:{u['id']}", 120, 3600)
        partes, n = [], 0
        async for p in req.stream():
            n += len(p)
            if n > 20_000_000:
                raise HTTPException(413, "a certidão passa de 20 MB")
            partes.append(p)
        lidas = await run_in_threadpool(_ler_pdf, b"".join(partes), "certidao")
        for x in lidas:
            raiz = {c[:8] for c in x["cnpjs"]}
            if raiz and e["cnpj"][:8] not in raiz:
                x["avisos"].insert(0, "o CNPJ do arquivo não é o desta empresa")
        return lidas

    @app.post("/api/repactuacao/{tipo}")
    async def ler_repactuacao(req: Request, tipo: str):
        """Lê a convenção coletiva ou a planilha de custos e apaga o arquivo. A pessoa confere os campos na tela."""
        from starlette.concurrency import run_in_threadpool

        u = await run_in_threadpool(app.state.quem_e, req)
        if tipo not in ("convencao", "planilha"):
            raise HTTPException(404, "não encontrado")
        freia(f"certidao:{u['id']}", 120, 3600)
        partes, n = [], 0
        async for p in req.stream():
            n += len(p)
            if n > 20_000_000:
                raise HTTPException(413, "o arquivo passa de 20 MB")
            partes.append(p)
        dados = b"".join(partes)
        fim = ".pdf" if dados.startswith(b"%PDF") else ".xls" if dados.startswith(b"\xd0\xcf\x11\xe0") else ".xlsx" if dados.startswith(b"PK") else ""
        if not fim or tipo == "convencao" and fim != ".pdf":
            raise HTTPException(415, "envie a convenção em PDF" if tipo == "convencao" else "envie a planilha em Excel ou PDF")
        return await run_in_threadpool(_ler_pdf, dados, tipo, (), fim)

    def _ler_pdf(dados: bytes, comando: str, extra: list[str] = (), fim: str = ".pdf"):
        import tempfile

        with tempfile.TemporaryDirectory(dir=cfg.dados) as t:
            arq, sai = Path(t) / f"arquivo{fim}", Path(t) / "r.json"
            arq.write_bytes(dados)
            args = ["papero_licita.cli", comando, str(arq), "-o", str(sai), *extra]
            if cfg.ocr_paginas and ocr.disponivel():
                args += ["--ocr", "30"]
            try:
                r = fila._roda(args, 90)
            except fila.Esgotou as x:
                raise HTTPException(422, "a leitura demorou demais; digite os dados") from x
            if r.returncode or not sai.exists():
                raise HTTPException(422, "não foi possível ler este arquivo; digite os dados")
            r = json.loads(sai.read_text(encoding="utf-8"))
            return r[:30] if isinstance(r, list) else r

    # --- licitações
    @app.get("/api/empresas/{empresa}/licitacoes")
    def licitacoes(e: dict = Depends(minha_empresa), u: dict = Depends(pessoa)):
        ps = g.papeis(e["id"])
        ls, ats = [x for x in g.licitacoes(u["id"], e["id"], ps) if u["so"] is None or x["empresa"]], g.atestados(e["id"])
        for x in ls:
            x.pop("marcas")
            x["sinal"] = v.sinal(x, ps, ats, e["id"]) if x["decisao"] != "nao" else None
        return {"licitacoes": ls, "papeis": len(ps), "equipe": [u["email"], *(m["email"] for m in g.equipe(u["id"]) if m["aceito"])]}

    @app.put("/api/licitacoes/{i}")
    def decidir(i: str, u: dict = Depends(pessoa), d: dict = Body()):
        a = analise_minha(i, u)
        campos = {}
        if "decisao" in d:
            if d["decisao"] not in DECISOES:
                raise HTTPException(400, "decisão desconhecida")
            campos["decisao"] = d["decisao"]
        for k, n in (("responsavel", 200), ("nota", 500)):
            if k in d:
                campos[k] = " ".join(str(d[k] or "").split())[:n]
        if "acompanha" in d:
            campos["acompanha"] = int(bool(d["acompanha"]))
        if "lance" in d:
            x = d["lance"] if isinstance(d["lance"], dict) else {}
            x = {k: um_numero(x.get(k), t, n) for k, (t, n) in lance.CAMPOS.items()}
            campos["lance"] = json.dumps({**x, "regra": d["lance"].get("regra") if d["lance"].get("regra") in lance.REGRAS else "servico"}) if x["custo"] else ""
        if "sessao" in d:
            campos["sessao"] = uma_data(d["sessao"]) or ""
        with banco.abre() as b:
            b.execute("insert or ignore into mesa(analise) values(?)", (i,))
            velho = dict(b.execute("select * from mesa where analise=?", (i,)).fetchone())
        if campos:
            g.campos("mesa", i, **campos)
        mostra = lambda k, x: (gestao.br(gestao.dia(x)) if x else "vazio") if k == "sessao" else ("acompanha" if x else "não acompanha") if k == "acompanha" else NOME_DECISAO[x] if k == "decisao" else ("custo {} e margem de {}".format(gestao.reais((z := json.loads(x))["custo"]), gestao.br_pc(z["margem"] or 0)) if x else "vazio") if k == "lance" else aspas(x, 120) if x else "vazio"
        mudou = [f"{NOME_MESA[k]}: {mostra(k, velho[k])} → {mostra(k, x)}" for k, x in campos.items() if velho[k] != x]
        if mudou:
            fez(u, f"licitação {aspas(a['nome'], 80)}: " + "; ".join(mudou), velho["empresa"], f"/a/{i}")
        return {"ok": True}

    @app.post("/api/licitacoes/{i}/conferir")
    def conferir(i: str, u: dict = Depends(pessoa)):
        a = analise_minha(i, u)
        if not a["endereco"]:
            raise HTTPException(404, "essa licitação não veio do PNCP")
        freia(f"conferir:{u['id']}", 30, 3600)
        with banco.abre() as b:
            b.execute("insert or ignore into mesa(analise) values(?)", (i,))
        try:
            return {"mudou": v.conferir(i)}
        except (ValueError, requests.RequestException) as x:
            raise HTTPException(502, "o PNCP não respondeu; tente de novo em alguns minutos") from x

    @app.post("/api/lote")
    def lote(u: dict = Depends(pessoa), d: dict = Body()):
        """Vários endereços do PNCP de uma vez. Repetido ou já analisado não gasta análise."""
        freia(f"lote:{u['id']}", 20, 3600)
        texto = str(d.get("texto") or "")[:60_000]
        ids = list(dict.fromkeys([(m[1], int(m[2]), int(m[3])) for m in re.finditer(r"(\d{14})/(\d{4})/(\d{1,6})(?!\d)", texto)]
                                 + [(m[1], int(m[3]), int(m[2])) for m in re.finditer(r"(\d{14})-1-(\d{1,6})/(\d{4})", texto)]))  # fmt: skip
        if not ids:
            raise HTTPException(400, "nenhum endereço do PNCP nesse texto")
        if len(ids) > 60:
            raise HTTPException(400, "no máximo 60 licitações por vez")
        emp = d.get("empresa") or None
        if emp or u["so"] is not None:
            minha_empresa(emp or "", u)
        with banco.ler() as b:
            ja = {pncp.identificar(r["endereco"]): r["id"] for r in b.execute("select id, endereco from analises where usuario=? and estado in ('fila','lendo','pronta') and endereco<>'' and endereco not like 'contrato:%'", (u["id"],))}
        novas, parou, abre = 0, False, [ja[x] for x in ids if x in ja]
        for c, ano, seq in ids:
            if (c, ano, seq) in ja:
                continue
            endereco = f"https://pncp.gov.br/app/editais/{c}/{ano}/{seq}"
            i = banco.nova(u["id"], f"Licitação {seq}/{ano}")
            (fila.pasta(i) / "pacote").mkdir(parents=True)
            try:
                banco.iniciar(i, u, endereco)
            except SemSaldo:
                fila.remover(i)
                parou = True
                break
            with banco.abre() as b:
                b.execute("insert or ignore into mesa(analise,empresa) values(?,?)", (i, emp))
            fila.por(i)
            abre.append(i)
            novas += 1
        if novas:
            fez(u, f"mandou analisar {novas} licitações do PNCP" if novas > 1 else "mandou analisar a licitação " + endereco.split("/editais/")[1], emp or "", "/licitacoes")
        return {"novas": novas, "repetidas": sum(x in ja for x in ids), "sem_saldo": parou, "total": len(ids), "ids": abre}

    # --- avisos, agenda e equipe
    @app.post("/api/resolver")
    def resolver(u: dict = Depends(pessoa), d: dict = Body()):
        chave = str(d.get("chave") or "")[:300]
        item = next(((e["id"], i) for e in ([minha_empresa(str(d["empresa"]), u)] if d.get("empresa") else g.empresas(u["id"], u["so"])) for i in g.agenda(u["id"], e["id"]) if i["chave"] == chave), None)
        if not item and not d.get("desfazer"):
            raise HTTPException(404, "esse prazo não está mais na lista")
        with banco.abre() as b:
            if d.get("desfazer"):
                b.execute("delete from resolvidos where conta=? and chave=?", (u["id"], chave))
            else:
                b.execute("insert or replace into resolvidos values(?,?,?,?)", (u["id"], chave, u["meu_email"], time.time()))
        if item:
            fez(u, ("reabriu" if d.get("desfazer") else "marcou como resolvido") + ": " + item[1]["titulo"], item[0], item[1]["link"])
        return {"ok": True}

    @app.post("/api/avisos/lidos")
    def lidos(u: dict = Depends(pessoa), d: dict = Body()):
        with banco.abre() as b:
            b.executemany("update avisos set lido=1 where conta=? and id=?", [(u["id"], int(i)) for i in list(d.get("ids") or [])[:200]])
        return {"ok": True}

    @app.put("/api/avisos")
    def ligar_avisos(u: dict = Depends(pessoa), d: dict = Body()):
        g.campos("usuarios", u["meu_id"], avisos=int(bool(d.get("ligado"))))
        return {"ok": True}

    @app.post("/api/agenda")
    def link_agenda(u: dict = Depends(pessoa)):
        """Endereço secreto para assinar no Google Agenda ou Outlook. Pedir outro cancela o anterior."""
        t = secrets.token_urlsafe(24)
        g.campos("usuarios", u["meu_id"], agenda=t)
        return {"url": f"{cfg.url}/agenda/{t}.ics"}

    @app.get("/agenda/{token}.ics")
    def agenda_ics(token: str, req: Request):
        freia("ics:" + req.client.host, 60, 3600)
        with banco.ler() as b:
            r = b.execute("select * from usuarios where agenda=? and length(agenda)>20", (token,)).fetchone()
        if not r:
            raise HTTPException(404, "agenda não encontrada")
        u = g.como_conta(dict(r))
        return Response(ics(g.itens(u["id"], u["so"]), cfg.url), media_type="text/calendar; charset=utf-8")

    def meu_zap(u: dict) -> str:
        """Os quatro últimos dígitos do número ligado, ou vazio."""
        with banco.ler() as b:
            return b.execute("select substr(zap,-4) z from usuarios where id=?", (u["meu_id"],)).fetchone()["z"]

    @app.get("/api/equipe")
    def equipe(u: dict = Depends(pessoa)):
        adm = u["papel"] in ("dono", "admin")
        return {"dono": u["email"], "membro": u["membro"], "papel": u["papel"], "papeis": PAPEIS, "limite": limite(u, "pessoas"), "pessoas": g.equipe(u["id"]) if adm else [],
                "convites": g.convites(u["meu_email"], u["meu_id"]) if not u["membro"] else [], "avisos": bool(u["avisos"]), "zap": meu_zap(u) if zap.ligado(cfg) else None,
                "assuntos": ASSUNTOS, "cuida": json.loads(u["cuida"]) if adm else {}}  # fmt: skip

    @app.put("/api/cuida")
    def quem_cuida(u: dict = Depends(quem_administra), d: dict = Body()):
        """Quem recebe os prazos de cada assunto, quando o contrato ou a licitação não tem responsável."""
        na_equipe = {u["email"], *(p["email"] for p in g.equipe(u["id"]) if p["aceito"])}
        novo = {k: str(d.get(k) or "") for k in ASSUNTOS if d.get(k)}
        if set(novo.values()) - na_equipe:
            raise HTTPException(400, "escolha pessoas que já aceitaram o convite")
        g.campos("usuarios", u["id"], cuida=json.dumps(novo))
        fez(u, "mudou quem cuida de cada assunto: " + ("; ".join(f"{ASSUNTOS[k].lower()}, {x}" for k, x in novo.items()) or "ninguém definido"))
        return {"ok": True}

    def acesso(d: dict, u: dict) -> tuple[str, list[str]]:
        papel = str(d.get("papel") or "edita")
        if papel not in PAPEIS:
            raise HTTPException(400, "escolha o que a pessoa pode fazer")
        if papel == "admin" and u["membro"]:
            raise HTTPException(403, "só quem criou a conta pode dar acesso de administração")
        minhas = {e["id"] for e in g.empresas(u["id"])}
        so = [x for x in dict.fromkeys(map(str, d.get("empresas") or [])) if x in minhas]
        if d.get("empresas") and not so:
            raise HTTPException(400, "escolha ao menos uma empresa")
        return papel, [] if papel == "admin" else so

    def diz_acesso(papel: str, so: list[str], u: dict) -> str:
        nomes = [e["nome"] for e in g.empresas(u["id"]) if e["id"] in so]
        return PAPEIS[papel].lower() + (", só " + ", ".join(nomes) if nomes else ", todas as empresas")

    def alvo(email: str, u: dict) -> dict:
        p = next((p for p in g.equipe(u["id"]) if p["email"] == email), None)
        if not p:
            raise HTTPException(404, "essa pessoa não está na equipe")
        if p["papel"] == "admin" and u["membro"] and email != u["meu_email"]:
            raise HTTPException(403, "só quem criou a conta pode mudar quem administra")
        return p

    @app.post("/api/equipe")
    def convidar(u: dict = Depends(quem_administra), d: dict = Body()):
        email = email_valido(str(d.get("email") or ""))
        if not email or email == u["email"]:
            raise HTTPException(400, "confira o e-mail")
        papel, so = acesso(d, u)
        freia(f"convite:{u['id']}", 30, 86400)
        try:
            novo = g.convidar(u["id"], email, limite(u, "pessoas"), papel, so)
        except SemSaldo as x:
            raise HTTPException(402, "seu plano não permite mais pessoas") from x
        if not novo:
            raise HTTPException(409, "essa pessoa já está na lista; mude o acesso dela ali")
        fez(u, f"convidou {email} ({diz_acesso(papel, so, u)})")
        if not cfg.local:
            try:
                correio.enviar_convite(cfg, email, u["meu_email"])
            except OSError:
                log.exception("convite")
        return {"ok": True}

    @app.put("/api/equipe/{email}")
    def mudar_acesso(email: str, u: dict = Depends(quem_administra), d: dict = Body()):
        if email == u["meu_email"]:
            raise HTTPException(409, "ninguém muda o próprio acesso")
        alvo(email, u)
        papel, so = acesso(d, u)
        g.mudar_papel(u["id"], email, papel, so)
        fez(u, f"mudou o acesso de {email} para: {diz_acesso(papel, so, u)}")
        return {"ok": True}

    @app.delete("/api/equipe/{email}")
    def desligar(email: str, u: dict = Depends(pessoa)):
        if email != u["meu_email"]:
            quem_administra(u)
        alvo(email, u)
        g.desligar(u["id"], email)
        fez(u, "saiu da equipe" if email == u["meu_email"] else f"tirou {email} da equipe")
        return {"ok": True}

    @app.post("/api/equipe/aceitar")
    def aceitar(u: dict = Depends(so_dono), d: dict = Body()):
        if u["assinatura"]:
            raise HTTPException(409, "cancele a sua assinatura antes de entrar na equipe de outra conta")
        if not g.aceitar(u["meu_id"], u["meu_email"], int(d.get("conta") or 0)):
            raise HTTPException(409, "não deu para aceitar: o convite foi cancelado ou você já tem uma equipe")
        g.anotar(int(d["conta"]), u["meu_email"], "entrou na equipe")
        return {"ok": True}

    # --- histórico
    @app.get("/api/historico")
    def historico(link: str = "", antes: int = 0, u: dict = Depends(pessoa)):
        """Com `link`, o histórico de um contrato ou licitação, que a equipe toda vê. O geral, só quem administra."""
        if not re.fullmatch(r"/(contratos|a)/[\w-]+", link):
            quem_administra(u)
        return {"itens": g.historico(u, link, max(antes, 0), 100), "empresas": {e["id"]: e["nome"] for e in g.empresas(u["id"], u["so"])}, "dias": HISTORICO_DIAS}

    @app.get("/api/historico.csv")
    def historico_csv(u: dict = Depends(quem_administra)):
        nomes = {e["id"]: e["nome"] for e in g.empresas(u["id"])}
        ls = [{"quando": datetime.fromtimestamp(x["quando"], BRASILIA).strftime("%Y-%m-%d %H:%M:%S"), "quem": x["quem"], "empresa": nomes.get(x["empresa"], ""), "o_que": x["fez"]} for x in g.historico(u, n=100_000)]
        return Response(integra.planilha(ls, ["quando", "quem", "empresa", "o_que"]), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="historico.csv"'})

    # --- integração
    I = v.integra

    def pode_integrar(u: dict = Depends(quem_administra)) -> dict:
        if u["plano"] != "local" and not plano(u).api:
            raise HTTPException(402, "a integração faz parte do plano " + " e ".join(p.nome for p in cfg.planos.values() if p.api and p.preco))
        return u

    @app.get("/api/integracao")
    def ver_integracao(u: dict = Depends(quem_administra)):
        w = I.gancho(u["id"])
        return {"tem": u["plano"] == "local" or plano(u).api, "chaves": I.chaves(u["id"]), "gancho": w and {k: w[k] for k in ("url", "erro", "desde_erro", "entregue")}, "site": cfg.url, "maximo": integra.MAX_CHAVES}

    @app.post("/api/integracao/chaves")
    def nova_chave(u: dict = Depends(pode_integrar), d: dict = Body()):
        nome = " ".join(str(d.get("nome") or "").split())[:60]
        if not nome:
            raise HTTPException(400, "dê um nome à chave, como o do sistema que vai usar")
        chave = I.nova(u["id"], nome, bool(d.get("escreve")), u["meu_email"])
        if not chave:
            raise HTTPException(409, "limite de chaves atingido; apague uma que não usa")
        fez(u, f"criou a chave de acesso {aspas(nome)}" + (", que pode mandar licitações" if d.get("escreve") else ", só leitura"), link="/integracao")
        return {"chave": chave}

    @app.delete("/api/integracao/chaves/{i}")
    def apagar_chave(i: str, u: dict = Depends(quem_administra)):
        nome = I.apagar(u["id"], i)
        if nome is None:
            raise HTTPException(404, "chave não encontrada")
        fez(u, f"apagou a chave de acesso {aspas(nome)}", link="/integracao")
        return {"ok": True}

    @app.put("/api/integracao/webhook")
    def ligar_webhook(u: dict = Depends(pode_integrar), d: dict = Body()):
        """Só liga depois que o endereço recebe um aviso de teste."""
        freia(f"webhook:{u['id']}", 20, 3600)
        url = integra.url_valida(str(d.get("url") or ""))
        if not url:
            raise HTTPException(400, "informe um endereço https, na porta padrão")
        segredo = "whs_" + secrets.token_urlsafe(24)
        try:
            integra.enviar(url, segredo, {"tipo": "teste", "titulo": "Teste do Papero Licita", "endereco": cfg.url})
        except integra.EnvioFalhou as x:
            raise HTTPException(422, f"não liguei: {x}") from x
        I.ligar(u["id"], url, segredo)
        fez(u, "ligou o webhook para " + url.split("/")[2], link="/integracao")
        return {"segredo": segredo}

    @app.delete("/api/integracao/webhook")
    def desligar_webhook(u: dict = Depends(quem_administra)):
        I.desligar(u["id"])
        fez(u, "desligou o webhook", link="/integracao")
        return {"ok": True}

    # --- consulta por outros sistemas
    def da_chave(req: Request) -> dict:
        t = req.headers.get("authorization") or ""
        freia("v1:" + req.client.host, 1200, 600)
        r = I.de_quem(t[7:].strip()) if t[:7].lower() == "bearer " else None
        if not r:
            raise HTTPException(401, "chave de acesso ausente ou apagada", headers={"WWW-Authenticate": "Bearer"})
        freia("v1:" + r["chave"], 600, 600)
        if r["plano"] != "local" and not plano(r).api:
            raise HTTPException(402, "o plano atual da conta não inclui integração")
        return {**r, "meu_id": r["id"], "meu_email": f"chave {r['chave_nome']}", "membro": True, "papel": "edita" if r["escreve"] else "ve", "so": None}

    def devolve(ls: list[dict], campos: str, formato: str):
        cs = campos.split()
        ls = [{k: x.get(k) for k in cs} for x in ls]
        return Response(integra.planilha(ls, cs), media_type="text/csv; charset=utf-8") if formato == "csv" else {"itens": ls, "total": len(ls)}

    def empresa_v1(empresa: str, u: dict = Depends(da_chave)) -> dict:
        return {**minha_empresa(empresa, u), "u": u}

    @app.get("/api/v1/empresas")
    def v1_empresas(formato: str = "", u: dict = Depends(da_chave)):
        return devolve(g.empresas(u["id"]), "id cnpj nome", formato)

    @app.get("/api/v1/empresas/{empresa}/contratos")
    def v1_contratos(formato: str = "", e: dict = Depends(empresa_v1)):
        ls = []
        for c in g.contratos(e["id"]):
            s = c["s"]
            ls.append({**c, "situacao": s["estado"], "fim": s["fim"] or s.get("talvez"), "dias": s["dias"], "aditivos": len(c["termos"] or []), "aditivos_conferidos": c["termos"] is not None or c["manual"], "a_conferir": s["conferir"],
                       "reajuste": (s["reajuste"] or {}).get("proximo"), "responsavel": c["ajustes"].get("responsavel"), "anotacao": c["ajustes"].get("nota"), "oculto": c["fora"], "endereco": f"{cfg.url}/contratos/{c['id']}"})  # fmt: skip
        return devolve(ls, "id controle cnpj numero orgao unidade municipio uf objeto tipo valor assinatura inicio fim situacao dias aditivos aditivos_conferidos a_conferir reajuste responsavel anotacao oculto pncp endereco", formato)

    @app.get("/api/v1/empresas/{empresa}/licitacoes")
    def v1_licitacoes(formato: str = "", e: dict = Depends(empresa_v1)):
        ls = [{**x, "orgao": x["resumo"].get("orgao"), "local": x["resumo"].get("local"), "modalidade": x["resumo"].get("modalidade"), "valor_estimado": x["resumo"].get("valor"), "prazo": x["sessao"], "o_que_e_o_prazo": x["o_que"], "decisao": NOME_DECISAO[x["decisao"]],
               "documentos_exigidos": x["resumo"].get("documentos"), "anotacao": x["nota"], "endereco": f"{cfg.url}/a/{x['id']}"} for x in g.licitacoes(e["conta"], e["id"], g.papeis(e["id"]))]  # fmt: skip
        return devolve(ls, "id nome estado orgao local modalidade valor_estimado prazo o_que_e_o_prazo limite_pedido documentos_exigidos decisao responsavel anotacao endereco", formato)

    @app.get("/api/v1/empresas/{empresa}/abertas")
    def v1_abertas(formato: str = "", e: dict = Depends(empresa_v1)):
        return devolve([x for x in achar_abertas(e, e["u"])[1] if not x["nao"]], "controle orgao unidade municipio uf modalidade objeto valor publicado abre fim achou onde itens cliente parecida portal pncp analise", formato)

    @app.get("/api/v1/empresas/{empresa}/prazos")
    def v1_prazos(formato: str = "", e: dict = Depends(empresa_v1)):
        return devolve([{**x, "endereco": cfg.url + x["link"]} for x in g.agenda(e["conta"], e["id"])], "chave tipo data dias nivel titulo texto responsavel resolvido endereco", formato)

    @app.get("/api/v1/empresas/{empresa}/notas")
    def v1_notas(formato: str = "", e: dict = Depends(empresa_v1)):
        return devolve(notas_de(e["id"]), "id contrato numero emissao vencimento valor pago_em valor_pago aberto atraso estado", formato)

    @app.post("/api/v1/empresas/{empresa}/notas")
    def v1_novas_notas(e: dict = Depends(empresa_v1), d: dict = Body()):
        if e["u"]["papel"] == "ve":
            raise HTTPException(403, "esta chave é só leitura")
        return novas_notas(e, e["u"], d)

    @app.get("/api/v1/empresas/{empresa}/documentos")
    def v1_documentos(formato: str = "", e: dict = Depends(empresa_v1)):
        return devolve(g.papeis(e["id"]), "id tipo rotulo validade", formato)

    @app.get("/api/v1/licitacoes/{i}")
    def v1_analise(i: str, u: dict = Depends(da_chave)):
        """A análise inteira, com página e trecho de cada exigência."""
        a = analise_minha(i, u)
        p = fila.pasta(i) / "relatorio.json"
        return {"id": i, "nome": a["nome"], "estado": a["estado"], "erro": a["erro"], "relatorio": json.loads(p.read_text(encoding="utf-8")) if a["estado"] == "pronta" and p.exists() else None}

    @app.post("/api/v1/licitacoes")
    def v1_analisar(u: dict = Depends(da_chave), d: dict = Body()):
        if u["papel"] == "ve":
            raise HTTPException(403, "esta chave é só leitura")
        es = d.get("enderecos")
        if not isinstance(es, list) or not es:
            raise HTTPException(400, "mande em enderecos a lista de endereços do PNCP")
        return lote(u, {"texto": "\n".join(map(str, es[:61])), "empresa": d.get("empresa")})

    return g, v
