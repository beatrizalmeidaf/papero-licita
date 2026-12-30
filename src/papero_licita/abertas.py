"""Licitações com prazo de proposta aberto, publicadas no PNCP, e a busca pelo ramo da empresa.

A cada volta lemos a lista inteira do PNCP, por modalidade. Quando uma volta chega completa, o que não apareceu
nela nem na anterior sai da lista (foi suspenso, revogado ou encerrado). Os itens de cada licitação são lidos
depois, aos poucos: muito edital diz só "gêneros alimentícios" no objeto e "café em pó" no item."""

from __future__ import annotations

import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

from .assunto import entre, raizes
from .contratos import CONSULTA, PNCP, Indice
from .modelo import dobrar
from .rede import pegar

# as que recebem proposta de fornecedor; leilão é venda e inexigibilidade não tem disputa
MODALIDADES = {6: "Pregão eletrônico", 7: "Pregão presencial", 8: "Dispensa", 4: "Concorrência eletrônica", 5: "Concorrência presencial",
               12: "Credenciamento", 3: "Concurso", 2: "Diálogo competitivo", 11: "Pré-qualificação", 10: "Manifestação de interesse"}  # fmt: skip
CAMPOS = ("controle", "orgao_cnpj", "orgao", "unidade", "municipio", "uf", "modalidade", "objeto", "valor", "srp", "abre", "fim", "publicado", "portal", "busca", "visto")
ESQUEMA = f"""
create table if not exists abertas({", ".join(CAMPOS).replace("controle", "controle text primary key", 1)}) without rowid;
create table if not exists abertas_itens(controle text primary key, itens text not null, busca text not null, total integer, quando real not null) without rowid;
create table if not exists voltas(modalidade integer, inicio real, total integer, lidos integer, primary key(modalidade, inicio));
"""
BRASILIA = timezone(timedelta(hours=-3))
PAGINA = 50  # o máximo que o PNCP aceita aqui
ITENS = 400  # por licitação; acima disso a busca pelos itens é parcial
PARECE = 0.4


def agora() -> str:
    return datetime.now(BRASILIA).strftime("%Y-%m-%dT%H:%M:%S")


def linha(x: dict, visto: float) -> tuple | None:
    if not re.fullmatch(r"\d{14}-1-\d{1,6}/\d{4}", str(x.get("numeroControlePNCP"))) or not x.get("dataEncerramentoProposta"):
        return None
    o, u = x.get("orgaoEntidade") or {}, x.get("unidadeOrgao") or {}
    corta = lambda t, n: " ".join(str(t or "").split())[:n]
    portal = str(x.get("linkSistemaOrigem") or "").strip()
    return (x["numeroControlePNCP"], o.get("cnpj"), corta(o.get("razaoSocial"), 160), corta(u.get("nomeUnidade"), 160), corta(u.get("municipioNome"), 80), u.get("ufSigla"), x.get("modalidadeId"),
            corta(x.get("objetoCompra"), 1500), x.get("valorTotalEstimado") or None, int(bool(x.get("srp"))), str(x.get("dataAberturaProposta") or "")[:19], str(x["dataEncerramentoProposta"])[:19],
            str(x.get("dataPublicacaoPncp") or "")[:10], portal if re.match(r"https?://[^\s\"'<>]+$", portal) else "", dobrar(corta(x.get("objetoCompra"), 1500)), visto)  # fmt: skip


def ler_modalidade(indice: Indice, m: int, conexoes: int = 3, fundo: bool = True) -> tuple[int, int]:
    """Uma volta inteira numa modalidade. Só conta como completa se chegaram todas."""
    inicio, ate = time.time(), (datetime.now(BRASILIA) + timedelta(365)).strftime("%Y%m%d")

    def pagina(p: int) -> dict:
        r = pegar(f"{CONSULTA}/contratacoes/proposta", {"dataFinal": ate, "codigoModalidadeContratacao": m, "pagina": p, "tamanhoPagina": PAGINA}, tempo=60, fundo=fundo, tentativas=5)
        d = r.json() if r.status_code == 200 and r.content else {}
        ls = [t for t in (linha(x, time.time()) for x in d.get("data") or []) if t]
        with indice._trava, indice.abre() as b:
            b.executemany(f"insert or replace into abertas values({','.join('?' * len(CAMPOS))})", ls)
        return {"total": d.get("totalRegistros") or 0, "paginas": d.get("totalPaginas") or 0, "vistos": {str(x.get("numeroControlePNCP")) for x in d.get("data") or []}}

    d = pagina(1)
    vistos, total = d["vistos"], d["total"]
    with ThreadPoolExecutor(conexoes) as ex:
        # da última para a segunda: a lista vem por data de publicação, então as novas chegam primeiro, e o que
        # se encerra durante a leitura empurra as outras para páginas que ainda vão ser lidas
        for r in ex.map(pagina, range(d["paginas"], 1, -1)):
            vistos |= r["vistos"]
    with indice._trava, indice.abre() as b:
        # a lista anda enquanto é lida: uma ou outra troca de página e escapa. Por isso só sai quem faltou em duas voltas
        if len(vistos) >= total * 0.98:
            antes = b.execute("select max(inicio) from voltas where modalidade=? and lidos>=total*0.98", (m,)).fetchone()[0]
            b.execute("delete from abertas where modalidade=? and (visto<? or fim<?)", (m, antes or 0, agora()))
        b.execute("insert or replace into voltas values(?,?,?,?)", (m, inicio, total, len(vistos)))
        b.execute("delete from voltas where inicio<?", (inicio - 30 * 86400,))
    return total, len(vistos)


def coletar(indice: Indice, avisa: Callable[[str], None] = print, fundo: bool = True, parar: threading.Event | None = None) -> int:
    """Todas as modalidades. Devolve quantas falharam; as outras seguem."""
    falhas = 0
    for m, nome in MODALIDADES.items():
        if parar and parar.is_set():
            break
        try:
            total, lidos = ler_modalidade(indice, m, fundo=fundo)
            avisa(f"abertas, {nome}: {lidos} de {total}")
        except (requests.RequestException, ValueError, KeyError) as e:
            falhas += 1
            avisa(f"abertas, {nome}: falhou ({type(e).__name__})")
    return falhas


def ler_itens(indice: Indice, limite: int = 100000, avisa: Callable[[str], None] = print, fundo: bool = True, parar: threading.Event | None = None, conexoes: int = 3) -> int:
    """Lê os itens de quem ainda não tem, começando pelas publicadas por último."""
    with indice.abre() as b:
        b.execute("delete from abertas_itens where controle not in (select controle from abertas)")
        fila = [r[0] for r in b.execute("select controle from abertas where fim>? and controle not in (select controle from abertas_itens) order by publicado desc limit ?", (agora(), limite))]

    def um(c: str) -> int:
        if parar and parar.is_set():
            return 0
        m = re.fullmatch(r"(\d{14})-1-(\d{1,6})/(\d{4})", c)
        try:
            r = pegar(f"{PNCP}/orgaos/{m[1]}/compras/{m[3]}/{int(m[2])}/itens", {"pagina": 1, "tamanhoPagina": ITENS}, tempo=30, fundo=fundo, tentativas=3)
            ls = r.json() if r.status_code == 200 and r.content else []
        except (requests.RequestException, ValueError):
            return 0
        if not isinstance(ls, list):
            return 0
        nomes = list(dict.fromkeys(" ".join(str(i.get("descricao") or "").split())[:200] for i in ls))
        with indice._trava, indice.abre() as b:
            b.execute("insert or replace into abertas_itens values(?,?,?,?,?)", (c, "\n".join(nomes), "\n".join(map(dobrar, nomes)), len(ls), time.time()))
        return 1

    with ThreadPoolExecutor(conexoes) as ex:
        n = sum(ex.map(um, fila))
    if fila:
        avisa(f"itens: {n} de {len(fila)}")
    return n


def cobertura(indice: Indice) -> dict:
    """De quando é a lista e o que falta nela."""
    with indice.abre() as b:
        ult = {r["modalidade"]: dict(r) for r in b.execute("select * from voltas order by inicio")}
        boas = {r[0]: r[1] for r in b.execute("select modalidade, max(inicio) from voltas where lidos>=total*0.98 group by modalidade")}
        n = b.execute("select count(*) from abertas where fim>?", (agora(),)).fetchone()[0]
        com = b.execute("select count(*) from abertas a join abertas_itens i on i.controle=a.controle where a.fim>?", (agora(),)).fetchone()[0]
    return {"abertas": n, "com_itens": com, "atualizado": min(boas.values()) if boas else None,
            "faltam": [nome for m, nome in MODALIDADES.items() if m not in boas] if ult else list(MODALIDADES.values())}  # fmt: skip


def link(controle: str) -> str:
    m = re.fullmatch(r"(\d{14})-1-(\d{1,6})/(\d{4})", controle)
    return f"https://pncp.gov.br/app/editais/{m[1]}/{m[3]}/{int(m[2])}" if m else ""


def _casos(frases: list[str]) -> list[tuple[str, list[re.Pattern]]]:
    """Cada palavra da frase no começo de uma palavra do texto, em qualquer ordem: a mesma regra do radar."""
    return [(p, [(x, re.compile(rf"\b{re.escape(x)}")) for x in re.findall(r"[a-z0-9]+", dobrar(p))]) for p in frases]


def procurar(indice: Indice, busca: dict) -> list[dict]:
    """As abertas com uma das frases no objeto ou inteira num mesmo item. O que está em "menos" vale para o objeto
    e para o item achado. O valor mínimo não tira quem não publicou valor."""
    casos, evita = _casos(busca["palavras"]), [ps for _, ps in _casos(busca.get("menos") or [])]
    if not casos:
        return []
    tem = lambda ps, t: all(x in t for x, _ in ps) and all(p.search(t) for _, p in ps)  # o "in" descarta quase tudo, e é dez vezes mais rápido
    marcas = ",".join("?" * len(busca["ufs"]))
    with indice.abre() as b:
        rs = b.execute(
            f"select a.*, i.busca itens_busca, i.itens, i.total itens_total from abertas a left join abertas_itens i on i.controle=a.controle where a.fim>? and coalesce(a.valor,1e15)>=? {f'and a.uf in ({marcas})' if marcas else ''} order by a.fim",
            (agora(), busca["minimo"], *busca["ufs"]))  # fmt: skip
        out = []
        for r in rs:
            if any(tem(ps, r["busca"]) for ps in evita):
                continue
            achou = [f for f, ps in casos if tem(ps, r["busca"])]
            itens = []
            if not achou and r["itens_busca"]:
                nomes = r["itens"].split("\n")
                # quase nenhuma lista tem as palavras: olha a lista inteira antes de separar os itens
                for n, t in enumerate(r["itens_busca"].split("\n") if any(tem(ps, r["itens_busca"]) for _, ps in casos) else ()):
                    fs = [f for f, ps in casos if tem(ps, t)]
                    if fs and not any(tem(ps, t) for ps in evita):
                        achou += [f for f in fs if f not in achou]
                        itens.append(nomes[n])
            if achou:
                x = {k: r[k] for k in CAMPOS if k not in ("busca", "visto")}
                out.append({**x, "achou": achou, "itens": itens[:3], "n_itens": len(itens), "itens_total": r["itens_total"], "onde": "item" if itens else "objeto"})
    return out


def com_carteira(achados: list[dict], contratos: list[dict], peso: Callable[[str], float]) -> list[dict]:
    """Marca o órgão que já é cliente e o contrato da empresa mais parecido com cada licitação."""
    meus = list({dobrar(c["objeto"])[:200]: c for c in contratos if c.get("objeto")}.values())
    deles = [raizes(c["objeto"]) for c in meus]
    onde: dict[str, list[int]] = {}
    for n, r in enumerate(deles):
        for k in r:
            onde.setdefault(k, []).append(n)
    clientes = {c["orgao_cnpj"] for c in contratos if c.get("orgao_cnpj")}
    for x in achados:
        r = raizes(x["objeto"])
        # uma palavra só em comum nunca chega a parecido, a não ser que o objeto seja essa palavra
        comuns = Counter(n for k in r for n in onde.get(k, ()))
        nota, n = max(((entre(r, deles[n], peso)[0], n) for n, v in comuns.items() if v > 1 or len(r) == len(deles[n]) == 1), default=(0, None))
        x["cliente"] = x["orgao_cnpj"] in clientes
        x["parecida"] = round(nota, 2) if nota >= PARECE else 0
        x["com"] = {"id": meus[n]["id"], "orgao": meus[n]["orgao"], "objeto": meus[n]["objeto"][:200]} if nota >= PARECE else None
    return achados
