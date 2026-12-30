"""Quanto do limite de aditivo já foi usado: 25% do valor inicial atualizado, ou 50% de acréscimo em reforma (Lei 14.133,
art. 125). Só soma o termo que o PNCP marca como acréscimo ou supressão e mais nada: o que também prorroga ou reajusta
costuma trazer o valor do período novo, e aí quem decide é a pessoa."""

from __future__ import annotations

import math
import re

from .gestao import REAJUSTA, REEQUILIBRA
from .modelo import dobrar

_REFORMA = re.compile(r"\breformas?\b|\bretrofit\b")
_NAO_REFORMA = re.compile(r"reforma (?:agraria|administrativa|tributaria)|reforma d[eo]s? (?:pneu|estofad|movei|mobiliario|uniforme)")
_TIRA, _POE = re.compile(r"\bsupress|\bdecrescimo|\breducao"), re.compile(r"\bacresc|\baument|\binclus")
AVISA = 80  # % do limite


def reforma(objeto: str | None) -> bool:
    t = dobrar(objeto or "")
    return bool(_REFORMA.search(t)) and not _NAO_REFORMA.search(t)


def limite(contrato: dict, termos: list[dict] | None, ajustes: dict | None = None) -> dict | None:
    """None se o contrato não tem valor. Acréscimo e supressão contam separados: um não abre espaço para o outro."""
    aj = ajustes or {}
    base = aj.get("adit_base") or contrato.get("valor")
    if not base or base <= 0:
        return None
    mais = menos = 0.0
    itens, conferir = [], []
    for t in sorted(termos or [], key=lambda t: (str(t.get("dataAssinatura") or ""), t.get("sequencialTermoContrato") or 0)):
        nome = f"{t.get('tipoTermoContratoNome') or 'Termo'} {t.get('numeroTermoContrato') or ''}".strip()
        texto = dobrar(" ".join(str(t.get(k) or "") for k in ("objetoTermoContrato", "informativoObservacao")))
        v, marca = t.get("valorAcrescido") or 0, bool(t.get("qualificacaoAcrescimoSupressao"))
        if not marca:
            if v and not (t.get("qualificacaoVigencia") or t.get("qualificacaoReajuste") or REAJUSTA.search(texto)):
                conferir.append(f"o {nome} traz valor, mas não diz se é acréscimo")
            continue
        tira, poe = v < 0 or bool(_TIRA.search(texto)), bool(_POE.search(texto))
        if not v:
            conferir.append(f"o {nome} muda a quantidade, mas o PNCP não traz o valor")
        elif t.get("qualificacaoVigencia") or t.get("qualificacaoReajuste") or REAJUSTA.search(texto) or REEQUILIBRA.search(texto):
            conferir.append(f"o {nome} também prorroga ou muda o preço: o valor dele pode não ser só acréscimo")
        elif tira and poe:
            conferir.append(f"o {nome} acrescenta e suprime: o PNCP só traz a diferença")
        elif abs(v) >= base:
            conferir.append(f"o {nome} traz um valor maior que o do contrato")
        else:
            itens.append({"nome": nome, "data": str(t.get("dataAssinatura") or "")[:10], "valor": -abs(v) if tira else v})
            if tira:
                menos += abs(v)
            else:
                mais += v
    if aj.get("adit_mais") is not None:
        mais, conferir = aj["adit_mais"], []
    if aj.get("adit_menos") is not None:
        menos = aj["adit_menos"]
    eh = reforma(contrato.get("objeto"))
    teto = 50 if eh else 25
    conta = lambda usado, pc: {"usado": round(usado, 2), "percentual": round(100 * usado / base, 2), "limite": pc, "valor_limite": round(base * pc / 100, 2), "cabe": round(max(0.0, base * pc / 100 - usado), 2), "passou": round(100 * usado) > math.ceil(round(base * pc, 6))}
    return {"base": round(base, 2), "reforma": eh, "acrescimo": conta(mais, teto), "supressao": conta(menos, 25), "itens": itens, "conferir": conferir, "lidos": termos is not None,
            "informado": [k for k in ("adit_base", "adit_mais", "adit_menos") if aj.get(k) is not None]}
