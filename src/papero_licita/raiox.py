"""O que dá para dizer de uma empresa só com o CNPJ: contratos em vigor e os que fizeram ano sem reajuste publicado.

O valor por mês é uma estimativa: o índice da assinatura (ou do último reajuste publicado) até o último aniversário, com o valor do contrato dividido por igual
nos meses da vigência. É a mesma conta do ofício, de `reajuste.conta`; falta a pessoa confirmar índice e data-base no contrato."""

from __future__ import annotations

import math
import re
from datetime import date, timedelta
from decimal import Decimal

from . import gestao, reajuste
from .modelo import dobrar

VALOR_MAXIMO = 1e10  # acima disso é erro de digitação do órgão: não entra em soma nem em estimativa
LISTA = 1000  # contratos que a página recebe
CONFERIR = 12  # contratos com os aditivos consultados na hora


# serviço com mão de obra dedicada costuma pedir repactuação, por planilha e convenção coletiva, e não índice de preços
_MAO = re.compile(
    r"dedicacao exclusiva|mao[ -]de[ -]obra|postos? de (?:trabalho|servico)|terceiriza|limpeza[^.]{0,40}(?:conservacao|predia)|\basseio|vigilancia (?!sanit|epidem|em saude|ambiental)|\bportaria\b(?! n)|porteir|vigilante|recepcionista|copeir|zelador|motorista|apoio administrativo"
    # "limpeza" sozinha não basta: a de fossa, caixa d'água, rua ou aparelho é serviço por preço, sem posto de trabalho
    r"|servente|(?:servicos? (?:\w+ ){0,3}(?:de|em) |agentes? de |auxiliar(?:es)? de )(?:(?:conservacao|higienizacao|copa|cozinha)(?:,| e) ){0,2}limpeza\b(?![^.;]{0,70}(?:fossa|caixas?[ -]?d|caixas? de|reservat|urban|\bpublica\b|piscina|\bdutos?\b|ar[ -]?cond|climatiz|refriger|b[uo]eiro|esgot|\bpocos?\b|terreno|\blotes?\b|\bruas?\b|\bvias\b|corrego|\bcana(?:l|is|letas?)\b|\brios?\b|veicul|frota|calhas?\b|galeri|cisterna|filtro|\bfontes?\b|espelho|tanque|praca|parque|cortina|persiana|estofad|fachada|telhado|fotovolt|modulos|usina|desobstru|desentup|hidrojat|mecanizad|desassor|entulho|sumidouro|\bvalas?\b|\blagos?\b|acude|aguada|estrada|cemiter|capela|rocad|rocag|capina|vegetacao|varric|coifa|bebedouro|gelagua|impressora|equipamentos? de |maquinas|esteriliz|residuos|areas? verdes?|pos[ -]obra|meios?-fio|instalacao|manutencao preventiva|tratamento|lavagem|acervo))")


def mao_de_obra(c: dict) -> bool:
    return bool(_MAO.search(dobrar(c.get("objeto") or "")))


def fez_ano(s: dict, hoje: date) -> date | None:
    """O último aniversário que já passou sem reajuste publicado."""
    r = s.get("reajuste") or {}
    return r["data"] if r.get("data") and r["data"] <= hoje else r.get("passado")


def estimar(contrato: dict, s: dict, meses: dict[str, Decimal] | None, hoje: date) -> dict | None:
    """Quanto o reajuste somaria por mês, pela mesma conta do ofício (da data-base, ou do último reajuste, até o
    último aniversário), e quanto já se acumulou desde esse aniversário. Os períodos anteriores, mais sujeitos a discussão, só aparecem na página do contrato. None se falta
    dado, se o índice caiu, se já houve reequilíbrio no período ou se o serviço parece ter mão de obra dedicada."""
    ano, n, valor = fez_ano(s, hoje), s["cobre"], (s.get("reajuste") or {}).get("valor") or contrato.get("valor")
    if not ano or not n or not valor or not 0 < valor <= VALOR_MAXIMO or not meses or mao_de_obra(contrato) or (s.get("reajuste") or {}).get("reequilibrio"):
        return None
    c = reajuste.conta(meses, s["reajuste"]["de"], valor, ano)
    if c.get("motivo") or c["percentual"] <= 0:
        return None
    inicio = gestao.dia(contrato.get("inicio"))
    p = reajuste.parcelas(c["diferenca"], n, max(ano, inicio or ano), hoje, s["fim"])
    return {"percentual": c["percentual"], "mes": p["mes"], "atrasado": p["atrasado"],
            "base": c["valor"], "cobre": n, "primeiro": c["primeiro"], "ultimo": c["ultimo"], "meses_atraso": p["meses_atraso"]}  # fmt: skip


def doze_meses(meses: dict[str, Decimal] | None) -> float:
    """O índice acumulado nos últimos doze meses publicados, em %."""
    f = 1.0
    for k in sorted(meses or {})[-12:]:
        f *= 1 + float(meses[k]) / 100
    return math.floor((f - 1) * 1e6 + 0.5) / 1e4 if len(meses or {}) >= 12 else 0.0


def projetar(contrato: dict, percentual: float, cobre: int, atual: float | None = None) -> float | None:
    """Quanto por mês o reajuste somaria no próximo aniversário se o índice repetisse os últimos doze meses. Não é valor devido."""
    n, valor = cobre, atual or contrato.get("valor")
    if percentual <= 0 or not n or not valor or not 0 < valor <= VALOR_MAXIMO or mao_de_obra(contrato):
        return None
    return math.floor(valor * percentual / n + 0.5) / 100


def candidatos(linhas: list[dict], hoje: date) -> list[dict]:
    """Os que, sem olhar os aditivos, fizeram ano sem reajuste: do maior valor ao menor."""
    vs = [c for c in linhas if fez_ano(gestao.situacao(c, None, {}, hoje), hoje)]
    return sorted(vs, key=lambda c: (-(c.get("valor") or 0), c["controle"]))[:CONFERIR]


def chave(c: dict) -> tuple:
    """O que faz de duas publicações o mesmo contrato. Há órgão que publica cada autorização de fornecimento com o
    valor da ata inteira: mesma compra, valor e datas, números diferentes. Somar todas multiplicaria o valor."""
    return (c["cnpj"][:8], c.get("orgao_cnpj"), c.get("compra"), c.get("valor"), c.get("assinatura"), c.get("fim")) if c.get("compra") and c.get("valor") else (c["controle"],)


def em_vigor(linhas: list[dict], hoje: date) -> list[dict]:
    """Os contratos em vigor, com as publicações repetidas juntas: `vezes` diz quantas eram."""
    vistos: dict[tuple, dict] = {}
    for c in sorted(linhas, key=lambda c: c["controle"]):
        if gestao.eh_contrato(c) and not c.get("receita") and gestao.situacao(c, None, {}, hoje)["estado"] == "vigente":
            vistos.setdefault(chave(c), {**c, "vezes": 0})["vezes"] += 1
    return list(vistos.values())


def resumir(linhas: list[dict], termos: dict[str, list[dict] | None], meses: dict[str, Decimal] | None, hoje: date) -> dict:
    out, doze, ate = [], doze_meses(meses), hoje + timedelta(days=365)
    for c in linhas:
        ts = termos.get(c["controle"])
        s = gestao.situacao(c, ts, {}, hoje)
        if s["estado"] != "vigente":  # rescindido por um termo que só agora foi lido
            continue
        ano, prox = fez_ano(s, hoje), (s["reajuste"] or {}).get("data")
        out.append({k: c.get(k) for k in ("controle", "orgao", "objeto", "valor", "inicio", "uf", "municipio")} | {
            "fim": s["fim"].isoformat(), "conferido": ts is not None, "fez_ano": ano and ano.isoformat(), "proximo": prox.isoformat() if prox and prox > hoje else None,
            "vezes": c.get("vezes", 1), "mao": mao_de_obra(c), "estimativa": estimar(c, s, meses, hoje) if ts is not None else None, "conferir": s["conferir"][:1], "reequilibrio": q.isoformat() if (q := (s["reajuste"] or {}).get("reequilibrio")) else None,
            "projecao": projetar(c, doze, s["cobre"], s["reajuste"]["valor"]) if prox and hoje < prox <= ate and not ano else None})  # fmt: skip
    out.sort(key=lambda x: (not (x["fez_ano"] and x["conferido"]), -((x["estimativa"] or {}).get("mes") or 0), x["fim"], x["controle"]))
    futuros = [x["projecao"] for x in out if x["projecao"]]
    certos = [x for x in out if x["fez_ano"] and x["conferido"]]
    return {"em_vigor": len(out), "valor": round(sum(x["valor"] or 0 for x in out if (x["valor"] or 0) <= VALOR_MAXIMO), 2), "fizeram_ano": len(certos), "por_mes": round(sum((x["estimativa"] or {}).get("mes") or 0 for x in certos), 2), "atrasado": round(sum((x["estimativa"] or {}).get("atrasado") or 0 for x in certos), 2),
            "por_conferir": sum(bool(x["fez_ano"]) and not x["conferido"] for x in out), "projecao": {"contratos": len(futuros), "mes": round(sum(futuros), 2), "percentual": doze}, "contratos": out[:LISTA]}  # fmt: skip
