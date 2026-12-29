"""Quem atende os órgãos do mesmo ramo hoje: por empresa e por órgão, com os contratos que vão acabar e o desconto típico.

A busca é a mesma do radar. O desconto sai dos itens que a própria empresa venceu, lidos do PNCP em poucas compras de cada
uma: serve de pista, não de estatística."""

from __future__ import annotations

import statistics
from datetime import date, timedelta

from . import gestao, precos, radar, raiox
from .contratos import Indice
from .modelo import dobrar

MOSTRA, ORGAOS = 40, 60
LER, COMPRAS = 8, 3  # empresas com o desconto lido e compras de cada uma


def _como(palavra: str) -> str:
    """O filtro grosso, feito pelo banco: vogal e c viram qualquer letra, por causa do acento e do cedilha."""
    return "%" + "".join("_" if x in "aeiouc" else x for x in palavra) + "%"


def procurar(indice: Indice, busca: dict, hoje: date) -> list[dict]:
    """Os contratos em vigor do ramo, de todos os fornecedores, com as publicações repetidas juntas."""
    casos, evita = [radar._casa(p) for p in busca["palavras"]], [radar._casa(p) for p in busca.get("menos") or []]
    if not casos:
        return []
    ou, args = [], []
    for f in busca["palavras"]:
        ps = [_como(p) for p in dobrar(f).split() if p.isalnum()]
        ou.append("(" + (" and ".join(["objeto like ?"] * len(ps)) or "1") + ")")
        args += ps
    marcas = ",".join("?" * len(busca["ufs"]))
    with indice.abre() as b:
        rs = b.execute(f"select controle, cnpj, nome, orgao_cnpj, orgao, municipio, uf, tipo, objeto, valor, assinatura, inicio, fim, compra from contratos where fim>=? and coalesce(receita,0)=0 {f'and uf in ({marcas})' if marcas else ''} and ({' or '.join(ou)})",
                       (hoje.isoformat(), *busca["ufs"], *args)).fetchall()  # fmt: skip
    out: dict[tuple, dict] = {}
    for r in sorted(map(dict, rs), key=lambda r: r["controle"]):
        t, ini, fim = dobrar(r["objeto"] or ""), gestao.dia(r["inicio"]), gestao.dia(r["fim"])
        if gestao.eh_contrato(r) and fim and (not ini or ini <= hoje) and any(p.match(t) for p in casos) and not any(p.match(t) for p in evita):
            out.setdefault(raiox.chave(r), r)
    return list(out.values())


def _vale(c: dict) -> float:
    return c["valor"] if 0 < (c["valor"] or 0) <= raiox.VALOR_MAXIMO else 0


def agrupar(contratos: list[dict], meu_cnpj: str, clientes: set[str], hoje: date) -> dict:
    """`empresas`, da que mais tem em valor à que menos tem, e `orgaos`, com quem atende cada um."""
    perto, por, orgs = (hoje + timedelta(radar.ATE)).isoformat(), {}, {}
    for c in contratos:
        por.setdefault(c["cnpj"][:8], []).append(c)
        orgs.setdefault(c["orgao_cnpj"], []).append(c)
    soma = lambda ls: round(sum(map(_vale, ls)), 2)
    empresas = []
    for raiz, ls in por.items():
        ls.sort(key=lambda c: (c["fim"], c["controle"]))
        acaba = [c for c in ls if c["fim"] <= perto]
        empresas.append({"raiz": raiz, "nome": max(ls, key=_vale)["nome"], "voce": raiz == meu_cnpj[:8], "contratos": len(ls), "valor": soma(ls), "orgaos": len({c["orgao_cnpj"] for c in ls}), "ufs": sorted({c["uf"] for c in ls if c["uf"]}),
                         "clientes": sorted({c["orgao"] for c in ls if c["orgao_cnpj"] in clientes})[:5], "n_acabando": len(acaba), "acabando": [{k: c[k] for k in ("controle", "orgao", "municipio", "uf", "objeto", "valor", "fim")} for c in acaba[:10]],
                         "compras": list(dict.fromkeys(c["compra"] for c in sorted(ls, key=lambda c: c["assinatura"] or "", reverse=True) if c["compra"]))[:COMPRAS]})  # fmt: skip
    ordem = lambda x: (-x["valor"], -x["contratos"], x["nome"] or "")
    orgaos = []
    for k, ls in orgs.items():
        donos: dict[str, list[dict]] = {}
        for c in ls:
            donos.setdefault(c["cnpj"][:8], []).append(c)
        quem = sorted(({"nome": max(v, key=_vale)["nome"], "voce": r == meu_cnpj[:8], "contratos": len(v), "valor": soma(v), "fim": min(c["fim"] for c in v)} for r, v in donos.items()), key=ordem)
        orgaos.append({"orgao": ls[0]["orgao"], "nome": ls[0]["orgao"], "municipio": ls[0]["municipio"], "uf": ls[0]["uf"], "cliente": k in clientes, "contratos": len(ls), "valor": soma(ls), "quem": quem[:4], "n_quem": len(quem)})
    empresas.sort(key=ordem)
    orgaos.sort(key=lambda x: (not x["cliente"], *ordem(x)))
    return {"empresas": empresas[:MOSTRA], "n_empresas": len(empresas), "orgaos": orgaos[:ORGAOS], "n_orgaos": len(orgaos), "contratos": len(contratos)}


def mesma(a: str | None, b: str | None) -> bool:
    """O PNCP escreve o mesmo nome de jeitos diferentes: comparam-se as duas primeiras palavras."""
    x, y = dobrar(a or "").split()[:2], dobrar(b or "").split()[:2]
    return bool(x) and x == y


def desconto(nome: str, itens: dict[str, list[dict]]) -> dict | None:
    """A mediana, por compra, do desconto nos itens que essa empresa venceu."""
    por = []
    for compra, ls in itens.items():
        ds = [d for i in ls if mesma(i["quem"], nome) and (d := precos.linha({"compra": compra, "controle": "", "orgao": "", "municipio": "", "uf": "", "publicado": ""}, i)["desconto"]) is not None]
        if ds:
            por.append(statistics.median(ds))
    return {"percentual": round(statistics.median(por), 1), "compras": len(por)} if por else None
