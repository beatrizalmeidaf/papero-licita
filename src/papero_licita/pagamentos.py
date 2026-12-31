"""Notas fiscais que o órgão ainda não pagou: atraso, correção e o que a lei permite.

A correção segue a cláusula do contrato, que a pessoa informa: índice, juros ao mês e multa. Conta do dia seguinte ao
vencimento, que é o menos discutível; a lei fala em atualizar desde o adimplemento (Lei 14.133, art. 92, V)."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .gestao import dia
from .reajuste import mais_meses, sem_expediente

MESES_LEI = 2  # art. 137, § 2º, IV: atraso superior a 2 meses, contado da emissão da nota
PRAZO = 30  # dias, quando o contrato não foi lido ou não diz
CENTAVO = Decimal("0.01")


def dinheiro(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(CENTAVO, ROUND_HALF_UP)


def prazo_do_contrato(texto: str | None) -> int | None:
    """"30 dias" lido no contrato vira 30. Dia útil não vira data: feriado local muda a conta."""
    m = re.search(r"\b(\d{1,3}) dias\b(?! ute| úte)", texto or "")
    return int(m[1]) if m and 0 < int(m[1]) <= 180 else None


def dia_util(d: date) -> date:
    """Vencimento em fim de semana ou feriado passa para o primeiro dia útil seguinte (Lei 14.133, art. 183, § 2º): cobrar
    correção do sábado até a segunda daria ao órgão um motivo para devolver o pedido."""
    while sem_expediente(d):
        d += timedelta(days=1)
    return d


def situacao(n: dict, hoje: date) -> dict:
    """Quanto falta receber, há quantos dias venceu e se já passou dos dois meses da lei."""
    aberto = max(Decimal(0), dinheiro(n["valor"]) - (dinheiro(n.get("valor_pago")) if n.get("pago_em") else 0))
    vence, emissao, pago = dia(n["vencimento"]), dia(n["emissao"]), dia(n.get("pago_em"))
    fim = hoje if aberto else pago or hoje
    util = dia_util(vence)
    atraso = max(0, (fim - util).days)
    estado = "atrasada" if aberto and atraso else "a_vencer" if aberto else "paga_tarde" if atraso else "paga"
    limite = mais_meses(emissao, MESES_LEI)
    return {"aberto": float(aberto), "atraso": atraso, "estado": estado, "vence_util": util.isoformat(), "dois_meses": limite.isoformat(), "passou": bool(aberto) and util < hoje and limite < hoje}


def correcao(valor: Decimal, vence: date, ate: date, indice: dict[str, Decimal] | None, juros: float = 0, multa: float = 0) -> dict:
    """O índice proporcional aos dias de cada mês, juros simples de 30 dias e multa, os dois sobre o valor da nota.
    Mês ainda não publicado fica de fora e é dito em `faltam`: a conta sai menor, nunca maior."""
    dias, fator, faltam, d = max(0, (ate - vence).days), Decimal(1), [], vence + timedelta(days=1)
    while indice is not None and d <= ate:
        no_mes = calendar.monthrange(d.year, d.month)[1]
        ultimo = min(ate, date(d.year, d.month, no_mes))
        if (i := indice.get(f"{d.year}-{d.month:02}")) is None:
            faltam.append(f"{d.year}-{d.month:02}")
        else:
            fator *= (1 + i / 100) ** (Decimal((ultimo - d).days + 1) / no_mes)
        d = ultimo + timedelta(days=1)
    atual = max(Decimal(0), (valor * (fator - 1)).quantize(CENTAVO, ROUND_HALF_UP))
    j = (valor * Decimal(str(juros)) / 100 * dias / 30).quantize(CENTAVO, ROUND_HALF_UP)
    m = (valor * Decimal(str(multa)) / 100).quantize(CENTAVO, ROUND_HALF_UP) if dias else Decimal(0)
    return {"dias": dias, "atualizacao": float(atual), "juros": float(j), "multa": float(m), "total": float(atual + j + m), "faltam": faltam}


def cobrar(notas: list[dict], hoje: date, indice: dict[str, Decimal] | None, juros: float, multa: float) -> dict:
    """As notas em atraso, e as pagas com atraso sem correção, com a conta de cada uma."""
    out = {"abertas": [], "tarde": []}
    for n in sorted(notas, key=lambda n: (n["vencimento"], n["numero"])):
        s = situacao(n, hoje)
        if s["estado"] in ("atrasada", "paga_tarde"):
            aberta = s["estado"] == "atrasada"
            c = correcao(dinheiro(s["aberto"] if aberta else n["valor"]), dia(s["vence_util"]), hoje if aberta else dia(n["pago_em"]), indice, juros, multa)
            out["abertas" if aberta else "tarde"].append({**n, **s, **c})
    soma = lambda ls, k: float(sum((dinheiro(x[k]) for x in ls), Decimal(0)))
    return out | {"principal": soma(out["abertas"], "aberto"), "correcao": soma(out["abertas"], "total"), "correcao_tarde": soma(out["tarde"], "total"), "passaram": sum(x["passou"] for x in out["abertas"]),
                  "faltam": sorted({m for x in out["abertas"] + out["tarde"] for m in x["faltam"]})}


def resumir(notas: list[dict], hoje: date) -> dict:
    ls = [(n, situacao(n, hoje)) for n in notas]
    soma = lambda f: round(sum(s["aberto"] for _, s in ls if f(s)), 2)
    conta = lambda f: sum(bool(f(s)) for _, s in ls)
    tarde, longe, vem = (lambda s: s["estado"] == "atrasada"), (lambda s: s["passou"]), (lambda s: s["estado"] == "a_vencer")
    return {"atrasado": soma(tarde), "n": conta(tarde), "passou": soma(longe), "n_passou": conta(longe), "a_vencer": soma(vem), "n_a_vencer": conta(vem), "maior_atraso": max((s["atraso"] for _, s in ls if tarde(s)), default=0)}
