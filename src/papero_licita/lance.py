"""Até quanto dá para baixar o lance: o preço em que a margem ainda é a que a empresa aceita, e onde a lei passa a
desconfiar do preço baixo (Lei 14.133, art. 59, §§ 4º e 5º; IN SEGES/ME 73/2022, art. 34).

Imposto e margem são percentuais do preço de venda, não do custo; os custos indiretos são percentual do custo. A tela faz a
mesma conta em JavaScript: `benchmark/confere_lance.py` compara as duas."""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

CAMPOS = {"custo": (1e12, "custo"), "indiretas": (500, "percentual de custos indiretos"), "impostos": (99, "percentual de impostos"), "margem": (99, "percentual de margem"), "orcado": (1e12, "valor orçado"), "lance": (1e12, "lance")}
# abaixo de `suspeito` % do orçado o preço é ou pode ser inexequível; abaixo de `garantia` %, a lei pede garantia adicional
REGRAS = {"obra": {"suspeito": 75, "garantia": 85}, "servico": {"suspeito": 50, "garantia": None}}
_C = Decimal("0.01")


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


def minimo(custo, indiretas, impostos, margem) -> float | None:
    """O menor preço que cobre custo, indiretos e impostos e ainda deixa a margem. Arredonda para cima, no centavo."""
    sobra = 1 - (_d(impostos) + _d(margem)) / 100
    return float((_d(custo) * (1 + _d(indiretas) / 100) / sobra).quantize(_C, ROUND_CEILING)) if _d(custo) > 0 and sobra > 0 else None


def sobra(lance, custo, indiretas, impostos) -> dict:
    """O que fica para a empresa com esse lance, em reais e em % do lance."""
    p = _d(lance)
    r = p * (1 - _d(impostos) / 100) - _d(custo) * (1 + _d(indiretas) / 100)
    return {"reais": float(r.quantize(_C, ROUND_HALF_UP)), "percentual": float((100 * r / p).quantize(_C, ROUND_HALF_UP)) if p else 0.0}


def exequivel(lance, orcado, regra: str) -> dict | None:
    """`nivel`: suspeito, garantia ou ok. `garantia` é o valor adicional que a lei pede em obra."""
    if not lance or not orcado or regra not in REGRAS:
        return None
    r, pc = REGRAS[regra], 100 * _d(lance) / _d(orcado)
    nivel = "suspeito" if pc < r["suspeito"] else "garantia" if r["garantia"] and pc < r["garantia"] else "ok"
    return {"nivel": nivel, "percentual": float(pc.quantize(_C, ROUND_HALF_UP)), "limite": float((_d(orcado) * r["suspeito"] / 100).quantize(_C, ROUND_CEILING)), "garantia": float((_d(orcado) - _d(lance)).quantize(_C)) if nivel != "ok" and r["garantia"] else 0.0}
