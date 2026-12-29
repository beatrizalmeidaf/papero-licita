"""CEIS e CNEP, os cadastros públicos de empresas punidas, baixados uma vez por dia do Portal da Transparência.

Só guarda pessoa jurídica. Constar no cadastro não quer dizer impedida em todo lugar: o alcance depende da sanção e do
órgão (Lei 14.133, art. 156), por isso a tela mostra quem puniu, até quando e o alcance, e não conclui."""

from __future__ import annotations

import csv
import io
import logging
import zipfile
from datetime import date, datetime, timedelta

import requests

from .contratos import Indice, so_digitos
from .rede import NOME

URL = "https://portaldatransparencia.gov.br/download-de-dados/{}/{:%Y%m%d}"
ESQUEMA = """create table if not exists sancoes(id text primary key, cadastro text, cnpj text, nome text, categoria text, inicio text, fim text, orgao text, uf text, esfera text, alcance text, processo text) without rowid;
create index if not exists sancoes_raiz on sancoes(substr(cnpj,1,8));"""
MAXIMO = 300_000_000  # bytes do CSV aberto
log = logging.getLogger("papero")


def _data(t: str | None) -> str | None:
    try:
        return datetime.strptime((t or "").strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def ler(zipado: bytes) -> list[tuple]:
    """As linhas de pessoa jurídica de um dos arquivos."""
    out = []
    with zipfile.ZipFile(io.BytesIO(zipado)) as z:
        nome = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        if z.getinfo(nome).file_size > MAXIMO:
            raise ValueError("arquivo grande demais")
        with z.open(nome) as f:
            for x in csv.DictReader(io.TextIOWrapper(f, "latin-1", newline=""), delimiter=";"):
                cnpj = so_digitos(x["CPF OU CNPJ DO SANCIONADO"])
                if len(cnpj) != 14:
                    continue
                p = lambda k, n=200, x=x: " ".join((x.get(k) or "").split())[:n]
                alcance = p("ABRAGÊNCIA DA SANÇÃO")
                out.append((f"{p('CADASTRO')}:{p('CÓDIGO DA SANÇÃO')}", p("CADASTRO"), cnpj, p("RAZÃO SOCIAL - CADASTRO RECEITA") or p("NOME DO SANCIONADO"), p("CATEGORIA DA SANÇÃO"), _data(x["DATA INÍCIO SANÇÃO"]), _data(x["DATA FINAL SANÇÃO"]),
                            p("ÓRGÃO SANCIONADOR"), p("UF ÓRGÃO SANCIONADOR", 2), p("ESFERA ÓRGÃO SANCIONADOR"), "" if alcance == "Sem Informação" else alcance, p("NÚMERO DO PROCESSO", 60)))  # fmt: skip
    return out


def baixar(cadastro: str, hoje: date) -> tuple[date, bytes]:
    """O arquivo mais novo. O portal só deixa baixar o do dia, que às vezes atrasa."""
    for n in range(4):
        d = hoje - timedelta(days=n)
        r = requests.get(URL.format(cadastro, d), timeout=60, headers={"User-Agent": NOME})
        if r.status_code == 200 and r.content[:2] == b"PK":
            return d, r.content
    raise ValueError(f"{cadastro} fora do ar")


def atualizar(indice: Indice, hoje: date) -> bool:
    """Troca a lista inteira quando os dois cadastros chegam. Se um falha, fica a lista anterior, com a data dela."""
    if (ja := dia(indice)) and ja >= hoje.isoformat():
        return False
    with indice.abre() as b:
        b.executescript(ESQUEMA)
    try:
        partes = [baixar(k, hoje) for k in ("ceis", "cnep")]
        linhas = [t for _, z in partes for t in ler(z)]
    except (requests.RequestException, ValueError, KeyError, StopIteration, zipfile.BadZipFile) as e:
        log.warning("sanções: %s", e)
        return False
    if len(linhas) < 1000:  # são mais de dez mil: arquivo pela metade não apaga o que havia
        log.warning("sanções: só %d linhas", len(linhas))
        return False
    with indice._trava, indice.abre() as b:
        b.execute("delete from sancoes")
        b.executemany(f"insert or replace into sancoes values({','.join('?' * 12)})", linhas)
    indice.por_no_cofre("sancoes:dia", min(d for d, _ in partes).isoformat())
    return True


def dia(indice: Indice | None) -> str | None:
    """A data da lista guardada; None se nunca foi baixada."""
    return indice.no_cofre(["sancoes:dia"], 400 * 86400).get("sancoes:dia") if indice else None


def procurar(indice: Indice, cnpjs: list[str], hoje: date) -> dict[str, list[dict]]:
    """As sanções em vigor de cada CNPJ, contando matriz e filiais. Sem data de fim, vale."""
    if not dia(indice):
        return {}
    out, h = {}, hoje.isoformat()
    with indice.abre() as b:
        for c in dict.fromkeys(cnpjs):
            ls = [dict(r) for r in b.execute("select * from sancoes where substr(cnpj,1,8)=? and (inicio is null or inicio<=?) and (fim is null or fim>=?) order by coalesce(fim,'9999') desc, id", (c[:8], h, h))]
            out[c] = [{**x, "mesmo": x["cnpj"] == c} for x in ls]
    return out
