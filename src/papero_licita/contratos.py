"""Índice dos contratos publicados no PNCP, por CNPJ do fornecedor.

A consulta pública do PNCP não filtra por fornecedor, então guardamos um resumo de cada contrato.
Só entra pessoa jurídica: contrato de pessoa física não é guardado.

Um dia só conta como lido quando chegaram todos os registros que o PNCP disse ter. O que falta fica
visível em `cobertura`, para a tela nunca dar por completa uma lista que não é.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import requests

from .assunto import raizes
from .rede import pegar

CONSULTA = "https://pncp.gov.br/api/consulta/v1"
PNCP = "https://pncp.gov.br/api/pncp/v1"
CAMPOS = ("controle", "cnpj", "nome", "orgao_cnpj", "orgao", "unidade", "municipio", "uf", "tipo", "categoria", "numero",
          "objeto", "valor", "parcelas", "assinatura", "inicio", "fim", "publicado", "atualizado", "compra", "ata", "receita")  # fmt: skip
ESQUEMA = f"""
create table if not exists contratos({", ".join(CAMPOS).replace("controle", "controle text primary key", 1)}) without rowid;
create index if not exists por_fornecedor on contratos(substr(cnpj,1,8));
create index if not exists por_fim on contratos(fim);
create index if not exists por_publicado on contratos(publicado);
create table if not exists termos(controle text primary key, termos text not null, quando real not null) without rowid;
create table if not exists cofre(chave text primary key, dados text not null, quando real not null) without rowid;
create table if not exists dias(modo text, dia text, total integer, lidos integer, quando real, primary key(modo, dia));
"""


def so_digitos(t: str) -> str:
    return re.sub(r"\D", "", t or "")


def cnpj_valido(t: str) -> str | None:
    """Os 14 dígitos, se os verificadores conferem."""
    n = so_digitos(t)
    if len(n) != 14 or len(set(n)) == 1:
        return None
    for k in (12, 13):
        soma = sum(int(d) * p for d, p in zip(n[:k], ([5, 4, 3, 2] if k == 12 else [6, 5, 4, 3, 2]) + [9, 8, 7, 6, 5, 4, 3, 2]))
        if int(n[k]) != (0 if soma % 11 < 2 else 11 - soma % 11):
            return None
    return n


def _dia(v) -> str | None:
    v = str(v or "")[:10]
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        return None


def linha(x: dict) -> tuple | None:
    """Um registro da consulta vira uma linha do índice."""
    ni = so_digitos(x.get("niFornecedor"))
    if x.get("tipoPessoa") != "PJ" or len(ni) != 14 or not x.get("numeroControlePNCP"):
        return None
    o, u = x.get("orgaoEntidade") or {}, x.get("unidadeOrgao") or {}
    corta = lambda t, n: " ".join(str(t or "").split())[:n]
    return (
        x["numeroControlePNCP"], ni, corta(x.get("nomeRazaoSocialFornecedor"), 160), o.get("cnpj"), corta(o.get("razaoSocial"), 160),
        corta(u.get("nomeUnidade"), 160), corta(u.get("municipioNome"), 80), u.get("ufSigla"), (x.get("tipoContrato") or {}).get("nome"),
        (x.get("categoriaProcesso") or {}).get("nome"), corta(x.get("numeroContratoEmpenho"), 60) + (f"/{x['anoContrato']}" if x.get("anoContrato") else ""),
        corta(x.get("objetoContrato"), 500), x.get("valorGlobal"), x.get("numeroParcelas"), _dia(x.get("dataAssinatura")), _dia(x.get("dataVigenciaInicio")),
        _dia(x.get("dataVigenciaFim")), _dia(x.get("dataPublicacaoPncp")), str(x.get("dataAtualizacaoGlobal") or x.get("dataAtualizacao") or "")[:19],
        x.get("numeroControlePncpCompra"), x.get("numeroControlePncpAta"), int(bool(x.get("receita"))),
    )  # fmt: skip


class Indice:
    def __init__(self, arquivo: Path):
        self.arquivo = Path(arquivo)
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self._trava = threading.Lock()
        self._peso = None
        b = sqlite3.connect(self.arquivo, timeout=60)
        b.execute("pragma journal_mode=wal")
        from .abertas import ESQUEMA as ABERTAS  # ela usa este módulo

        b.executescript(ESQUEMA + ABERTAS)
        b.close()

    @contextmanager
    def abre(self):
        b = sqlite3.connect(self.arquivo, timeout=60)
        b.row_factory = sqlite3.Row
        try:
            with b:
                yield b
        finally:
            b.close()

    def guardar(self, registros: list[dict]) -> None:
        ls = [t for t in map(linha, registros) if t]
        with self._trava, self.abre() as b:
            b.executemany(f"insert or replace into contratos values({','.join('?' * len(CAMPOS))})", ls)

    def do_fornecedor(self, cnpj: str, so_este: bool = False) -> list[dict]:
        """Contratos da raiz do CNPJ (matriz e filiais) ou só do CNPJ inteiro."""
        with self.abre() as b:
            r = b.execute("select * from contratos where substr(cnpj,1,8)=? order by fim", (cnpj[:8],))
            return [dict(x) for x in r if not so_este or x["cnpj"] == cnpj]

    def termos(self, controle: str, validade: float = 20 * 3600) -> tuple[list[dict] | None, float]:
        """Aditivos, apostilamentos e rescisões publicados, e quando foram consultados. Sem resposta do
        PNCP, devolve o que havia, com a data antiga; nunca uma lista vazia no lugar da dúvida."""
        with self.abre() as b:
            r = b.execute("select termos, quando from termos where controle=?", (controle,)).fetchone()
        velho = (json.loads(r["termos"]), r["quando"]) if r else (None, 0.0)
        if r and time.time() - r["quando"] < validade:
            return velho
        m = re.fullmatch(r"(\d{14})-2-(\d{1,6})/(\d{4})", controle)
        if not m:
            return velho
        try:
            x = pegar(f"{PNCP}/orgaos/{m[1]}/contratos/{m[3]}/{int(m[2])}/termos", tempo=30)
            if x.status_code == 404:
                return velho
            ts = x.json() if x.status_code == 200 and x.content else []
            if not isinstance(ts, list):
                return velho
        except (requests.RequestException, ValueError):
            return velho
        agora = time.time()
        with self._trava, self.abre() as b:
            b.execute("insert or replace into termos values(?,?,?)", (controle, json.dumps(ts, ensure_ascii=False), agora))
        return ts, agora

    def termos_guardados(self, controles: list[str], validade: float) -> dict[str, list[dict]]:
        """Os aditivos já consultados, sem ir ao PNCP."""
        out, desde = {}, time.time() - validade
        with self.abre() as b:
            for k in range(0, len(controles), 500):
                parte = controles[k : k + 500]
                for r in b.execute(f"select controle, termos from termos where quando>? and controle in ({','.join('?' * len(parte))})", (desde, *parte)):
                    out[r["controle"]] = json.loads(r["termos"])
        return out

    def guardado(self, chave: str, buscar, validade: float):
        """Resposta do PNCP que não muda toda hora: usa a guardada, busca de novo quando vence. `buscar` recebe
        uma função que faz o pedido. Sem resposta, devolve a antiga, ou None se nunca houve."""
        with self.abre() as b:
            r = b.execute("select dados, quando from cofre where chave=?", (chave,)).fetchone()
        if r and time.time() - r["quando"] < validade:
            return json.loads(r["dados"])

        def pega(url: str, params: dict):
            x = pegar(url, params, tempo=30, tentativas=3)
            return x.json() if x.status_code == 200 and x.content else None

        try:
            d = buscar(pega)
        except (requests.RequestException, ValueError):
            return json.loads(r["dados"]) if r else None
        self.por_no_cofre(chave, d)
        return d

    def no_cofre(self, chaves: list[str], validade: float) -> dict:
        """O que já foi buscado, sem ir ao PNCP."""
        out, desde = {}, time.time() - validade
        with self.abre() as b:
            for k in range(0, len(chaves), 500):
                parte = chaves[k : k + 500]
                for r in b.execute(f"select chave, dados from cofre where quando>? and chave in ({','.join('?' * len(parte))})", (desde, *parte)):
                    out[r["chave"]] = json.loads(r["dados"])
        return out

    def por_no_cofre(self, chave: str, dados) -> None:
        with self._trava, self.abre() as b:
            b.execute("insert or replace into cofre values(?,?,?)", (chave, json.dumps(dados, ensure_ascii=False), time.time()))

    def peso(self):
        """O quanto cada raiz de palavra é rara nos objetos dos contratos: "vigilância" pesa mais que "serviço"."""
        if self._peso is None or time.time() - self._peso[2] > 24 * 3600:
            with self.abre() as b:
                obs = [r[0] for r in b.execute("select distinct objeto from contratos limit 20000")]
            self._peso = (Counter(k for o in obs for k in raizes(o or "")), max(len(obs), 1), time.time())
        vezes, n, _ = self._peso
        return lambda k: math.log((n + 1) / (1 + vezes[k])) + 0.1

    def um(self, controle: str) -> dict | None:
        with self.abre() as b:
            r = b.execute("select * from contratos where controle=?", (controle,)).fetchone()
        return dict(r) if r else None

    def cobertura(self) -> dict:
        with self.abre() as b:
            de, ate, n = b.execute("select min(dia), max(dia), count(*) from dias where modo='contratos' and lidos>=total").fetchone()
            q = b.execute("select max(quando) from dias").fetchone()[0]
        falta = (date.fromisoformat(ate) - date.fromisoformat(de)).days + 1 - n if de else 0
        return {"de": de, "ate": ate, "dias_faltando": falta, "atualizado": q}

    def lido(self, modo: str, dia: str) -> bool:
        with self.abre() as b:
            r = b.execute("select quando, total, lidos from dias where modo=? and dia=?", (modo, dia)).fetchone()
        # dia lido antes de terminar ainda pode crescer: vale só depois de um dia inteiro
        fim = time.mktime(date.fromisoformat(dia).timetuple()) + 30 * 3600
        return bool(r) and r["lidos"] >= r["total"] and r["quando"] > fim

    def ler_dia(self, dia: str, modo: str = "contratos", conexoes: int = 3) -> tuple[int, int]:
        """Lê todas as páginas de um dia. `modo`: contratos (publicação) ou contratos/atualizacao."""
        def pagina(p: int) -> dict:
            q = {"dataInicial": dia.replace("-", ""), "dataFinal": dia.replace("-", ""), "pagina": p, "tamanhoPagina": 500}
            r = pegar(f"{CONSULTA}/{modo}", q, tempo=90, fundo=True, tentativas=6)
            if r.status_code != 200:
                return {"data": [], "totalRegistros": 0, "totalPaginas": 0}
            d = r.json()
            self.guardar(d["data"])
            return {**d, "data": [x["numeroControlePNCP"] for x in d["data"]]}

        d = pagina(1)
        vistos = set(d["data"])
        with ThreadPoolExecutor(conexoes) as ex:
            for r in ex.map(pagina, range(2, d["totalPaginas"] + 1)):
                vistos |= set(r["data"])
        # a paginação do PNCP às vezes repete um registro e pula outro; aí o dia fica por completar
        with self._trava, self.abre() as b:
            b.execute("insert or replace into dias values(?,?,?,?,?)", (modo, dia, d["totalRegistros"], len(vistos), time.time()))
        return d["totalRegistros"], len(vistos)


def coletar(indice: Indice, de: date, ate: date, modo: str = "contratos", dias_juntos: int = 1, avisa=print) -> int:
    """Do dia mais novo para o mais antigo; pula o que já está completo. Devolve quantos falharam."""
    todos = [(ate - timedelta(n)).isoformat() for n in range((ate - de).days + 1)]
    falhas = 0

    def um(dia):
        nonlocal falhas
        if indice.lido(modo, dia):
            return
        try:
            total, lidos = indice.ler_dia(dia, modo)
            avisa(f"{modo} {dia}: {lidos} de {total}")
        except Exception as e:  # um dia ruim não para a coleta; ele continua como não lido
            falhas += 1
            avisa(f"{modo} {dia}: falhou ({type(e).__name__})")

    with ThreadPoolExecutor(dias_juntos) as ex:
        list(ex.map(um, todos))
    return falhas
