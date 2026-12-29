"""O que há no mercado parecido com o que a empresa já faz, só pelos objetos dos contratos dela: licitações abertas e
contratos de outros fornecedores que vão acabar. Sem cadastro não há palavras de busca; vale a parecença de `assunto`."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta
from functools import lru_cache

from . import abertas, gestao, radar
from .assunto import entre, raizes
from .contratos import Indice

ESTADOS, MOSTRA, OBJETOS = 3, 30, 60
PARECE, POUCAS = 0.5, 3  # nota mínima; com menos abertas que isso nos estados dela, procura no país todo
_raizes = lru_cache(60000)(raizes)


def estados(contratos: list[dict]) -> list[str]:
    """Os estados onde a empresa mais tem contrato."""
    v = Counter(c["uf"] for c in contratos if c.get("uf"))
    return sorted(v, key=lambda u: (-v[u], u))[:ESTADOS]


def parecidos(linhas: list[dict], contratos: list[dict], peso: Callable[[str], float]) -> list[dict]:
    """As linhas que tratam do mesmo que algum contrato da empresa, com a nota e o contrato. Exige duas palavras em comum."""
    meus = [(r, c) for o, c in list({c["objeto"]: c for c in contratos if c.get("objeto")}.items())[:OBJETOS] if len(r := _raizes(o)) > 1]
    onde: dict[str, list[int]] = {}
    for n, (r, _) in enumerate(meus):
        for k in r:
            onde.setdefault(k, []).append(n)
    out = []
    for x in linhas:
        r = _raizes(x["objeto"] or "")
        comuns = Counter(n for k in r for n in onde.get(k, ()))
        nota, n = max(((entre(r, meus[n][0], peso)[0], -n) for n, v in comuns.items() if v > 1), default=(0, 0))
        if nota >= PARECE:
            out.append({**x, "parecida": round(nota, 2), "com": meus[-n][1]["orgao"]})
    return out


def achar(indice: Indice, contratos: list[dict], cnpj: str, hoje: date) -> dict:
    ufs, peso = estados(contratos), indice.peso()
    if not ufs:
        return {"ufs": [], "brasil": False, "abertas": [], "n_abertas": 0, "acabando": [], "n_acabando": 0}
    marcas, dia = ",".join("?" * len(ufs)), lambda n: (hoje + timedelta(n)).isoformat()
    with indice.abre() as b:
        todas = [dict(r) for r in b.execute("select controle, orgao_cnpj, orgao, municipio, uf, objeto, valor, modalidade, abre, fim from abertas where fim>? and uf is not null", (abertas.agora(),))]
        lc = [dict(r) for r in b.execute(f"select controle, cnpj, orgao_cnpj, orgao, municipio, uf, tipo, objeto, valor, inicio, fim from contratos where fim between ? and ? and coalesce(receita,0)=0 and substr(cnpj,1,8)<>? and uf in ({marcas})", (dia(radar.DE), dia(radar.ATE), cnpj[:8], *ufs))]
    lc = [c for c in lc if gestao.eh_contrato(c) and (i := gestao.dia(c["inicio"])) and (f := gestao.dia(c["fim"])) and (f - i).days >= 180]
    clientes, ordem = {c["orgao_cnpj"] for c in contratos}, lambda x: (-x["parecida"], x["fim"], x["controle"])
    la = parecidos([x for x in todas if x["uf"] in ufs], contratos, peso)
    if brasil := len(la) < POUCAS:
        la = parecidos(todas, contratos, peso)
    la.sort(key=ordem)
    grupos: dict[tuple, dict] = {}  # o mesmo objeto dividido entre fornecedores é um caso só
    for c in sorted(parecidos(lc, contratos, peso), key=ordem):
        g = grupos.setdefault((c["orgao_cnpj"], c["fim"], (c["objeto"] or "")[:80].lower()), {**c, "valor": 0})
        g["valor"] = round(g["valor"] + (c["valor"] or 0), 2)
    sai = lambda x, **k: {c: x[c] for c in ("controle", "orgao", "municipio", "uf", "objeto", "fim", "parecida", "com")} | {"valor": x["valor"] or None, "cliente": x["orgao_cnpj"] in clientes} | k
    return {"ufs": ufs, "brasil": brasil, "abertas": [sai(x, modalidade=abertas.MODALIDADES.get(x["modalidade"], ""), pncp=abertas.link(x["controle"])) for x in la[:MOSTRA]], "n_abertas": len(la),
            "acabando": [sai(x) for x in list(grupos.values())[:MOSTRA]], "n_acabando": len(grupos)}  # fmt: skip
