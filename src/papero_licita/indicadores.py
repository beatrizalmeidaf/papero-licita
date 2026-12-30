"""Os números da carteira que a direção acompanha: quanto entra por mês com os contratos de hoje, de quem a empresa depende,
há quanto tempo o órgão deve e quanto o reajuste somaria. Tudo sai do que já está nas outras telas."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from fractions import Fraction

from . import gestao, pagamentos, raiox
from .reajuste import mais_meses

FAIXAS = [("a_vencer", "A vencer", None), ("30", "Até 30 dias", 30), ("60", "31 a 60", 60), ("90", "61 a 90", 90), ("mais", "Mais de 90", None)]


def _centavos(x: Fraction) -> float:
    return int(x * 100 + Fraction(1, 2)) / 100


def _valor(c: dict) -> Fraction:
    v = (c["s"].get("reajuste") or {}).get("valor") or c.get("valor") or 0
    return Fraction(str(v)) if 0 < v <= raiox.VALOR_MAXIMO else Fraction(0)


def receita(cs: list[dict], hoje: date, n: int = 12) -> dict:
    """O valor de cada contrato dividido por igual nos meses que ele cobre, somado mês a mês até cada um acabar. Mês em que o
    contrato começa ou acaba conta pelos dias. Não é previsão: ata e contrato por demanda podem faturar menos."""
    meses, sem = [], sum(not _valor(c) or not c["s"]["cobre"] for c in cs)
    for k in range(n):
        a = mais_meses(hoje.replace(day=1), k)
        dias = calendar.monthrange(a.year, a.month)[1]
        b, soma, vivos = a + timedelta(dias - 1), Fraction(0), 0
        for c in cs:
            ini, fim = gestao.dia(c.get("inicio")) or gestao.dia(c.get("assinatura")), gestao.dia(c["s"]["fim"])
            if not ini or not fim or not c["s"]["cobre"] or not (v := _valor(c)):
                continue
            tem = (min(b, fim) - max(a, ini)).days + 1
            if tem > 0:
                soma += v / c["s"]["cobre"] * tem / dias
                vivos += 1
        meses.append({"m": f"{a.year}-{a.month:02}", "valor": _centavos(soma), "n": vivos})
    return {"meses": meses, "sem_valor": sem}


def dependencia(cs: list[dict]) -> dict:
    """Quanto do valor em vigor está em cada órgão."""
    por: dict[str, list[dict]] = {}
    for c in cs:
        if _valor(c):
            por.setdefault(c.get("orgao_cnpj") or c["orgao"], []).append(c)
    total = sum(map(_valor, (c for ls in por.values() for c in ls)))
    ls = sorted(((sum(map(_valor, x)), k, x) for k, x in por.items()), key=lambda t: (-t[0], t[1]))
    return {"total": _centavos(Fraction(total)), "n": len(ls), "orgaos": [{"orgao": x[0]["orgao"], "cnpj": x[0].get("orgao_cnpj"), "contratos": len(x), "valor": _centavos(v), "parte": _centavos(100 * v / total)} for v, _, x in ls[:6]]}


def atrasos(notas: list[dict], hoje: date) -> list[dict]:
    """O que falta receber, pela idade do atraso."""
    out = {k: {"faixa": k, "nome": nome, "n": 0, "valor": Fraction(0)} for k, nome, _ in FAIXAS}
    for x in notas:
        s = pagamentos.situacao(x, hoje)
        if s["aberto"]:
            k = "a_vencer" if not s["atraso"] else next((k for k, _, ate in FAIXAS if ate and s["atraso"] <= ate), "mais")
            out[k]["n"] += 1
            out[k]["valor"] += Fraction(str(s["aberto"]))
    return [{**x, "valor": _centavos(x["valor"])} for x in out.values()]


def acabam(cs: list[dict], hoje: date, dias: int = 180) -> list[dict]:
    ls = [c for c in cs if (f := gestao.dia(c["s"]["fim"])) and hoje <= f <= hoje + timedelta(dias)]
    return sorted(ls, key=lambda c: (c["s"]["fim"], c["id"]))


def montar(cs: list[dict], notas: list[dict], hoje: date) -> dict:
    """`cs`: os contratos em vigor, com a estimativa de reajuste já feita."""
    fim = acabam(cs, hoje)
    rea = sorted((c for c in cs if (c.get("estimativa") or {}).get("mes")), key=lambda c: (-c["estimativa"]["mes"], c["id"]))
    ficha = lambda c: {k: c.get(k) for k in ("id", "orgao", "orgao_cnpj", "objeto", "valor")}
    return {"contratos": len(cs), "receita": receita(cs, hoje), "dependencia": dependencia(cs), "atrasos": atrasos(notas, hoje),
            "acabam": {"n": len(fim), "valor": _centavos(sum(map(_valor, fim), Fraction(0))), "lista": [{**ficha(c), "fim": c["s"]["fim"], "dias": c["s"]["dias"]} for c in fim[:8]]},
            "reajuste": {"n": len(rea), "mes": round(sum(c["estimativa"]["mes"] for c in rea), 2), "atrasado": round(sum(c["estimativa"]["atrasado"] for c in rea), 2), "lista": [{**ficha(c), "mes": c["estimativa"]["mes"], "atrasado": c["estimativa"]["atrasado"], "percentual": c["estimativa"]["percentual"]} for c in rea[:6]]}}  # fmt: skip
