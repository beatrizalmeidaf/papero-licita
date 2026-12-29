"""Tudo que o PNCP publica de um fornecedor, de qualquer data, pela busca pública do portal.

O índice local é carregado por data de publicação e demora a chegar aos contratos antigos, que são os que mais têm
reajuste a pedir. A busca do portal responde por CNPJ na hora; os contratos achados entram no índice."""

from __future__ import annotations

import re
import time
from collections import defaultdict
from datetime import date

import requests

from . import gestao, raiox
from .contratos import CAMPOS, Indice, _dia, so_digitos
from .modelo import dobrar
from .rede import pegar

BUSCA = "https://pncp.gov.br/api/search/"
PAGINA, MAXIMO = 500, 1000  # contratos por pedido e por fornecedor, dos mais recentes aos mais antigos
VALE = 26 * 3600  # o que foi preparado de madrugada vale até a madrugada seguinte
# a busca não diz quando é o fornecedor que paga ao órgão (concessão de espaço, venda de bens): sai pelo objeto
_RECEITA = re.compile(r"(?:concessao|cessao|permissao|autorizacao|outorga)[^.;]{0,40}\b(?:de|do) (?:direito (?:real )?de )?uso|cessao onerosa|\buso oneros|\balienacao\b|exploracao (?:comercial|economica)|venda de (?:bens|imove|sucata|lote)")
_NAO_RECEITA = re.compile(r"software|sistema|licenca|solucao|plataforma|ferramenta|leiloeir|comodato|gratuit")


def eh_receita(objeto: str) -> bool:
    t = dobrar(objeto)
    return bool(_RECEITA.search(t)) and not _NAO_RECEITA.search(t)


def linha(x: dict) -> dict | None:
    """Um resultado da busca no formato do índice."""
    ni = so_digitos(x.get("fornecedor_ni"))
    if len(ni) != 14 or not x.get("numero_controle_pncp") or x.get("cancelado"):
        return None
    corta = lambda k, n: " ".join(str(x.get(k) or "").split())[:n]
    return dict.fromkeys(CAMPOS) | {
        "controle": x["numero_controle_pncp"], "cnpj": ni, "nome": corta("fornecedor_nome", 160), "orgao_cnpj": x.get("orgao_cnpj"), "orgao": corta("orgao_nome", 160),
        "unidade": corta("unidade_nome", 160), "municipio": corta("municipio_nome", 80), "uf": x.get("uf"), "tipo": x.get("tipo_contrato_nome"),
        "numero": corta("numero_contrato_empenho", 60) + (f"/{x['ano']}" if x.get("ano") else ""), "objeto": corta("description", 500), "valor": x.get("valor_global"),
        "assinatura": _dia(x.get("data_assinatura")), "inicio": _dia(x.get("data_inicio_vigencia")), "fim": _dia(x.get("data_fim_vigencia")), "publicado": _dia(x.get("data_publicacao_pncp")),
        "atualizado": str(x.get("data_atualizacao_pncp") or "")[:19], "compra": x.get("numero_contratacao"), "receita": int(eh_receita(str(x.get("description") or ""))),
    }  # fmt: skip


def _pede(**k) -> dict:
    p = {"tipos_documento": "contrato", "ordenacao": "-data", "pagina": 1, "tam_pagina": PAGINA, "status": "todos", **k}
    return pegar(BUSCA, p, tempo=15, tentativas=7, pausa=0.4).json()


def buscar(cnpj: str) -> dict:
    """Os contratos do fornecedor, quantos são ao todo e em quantos o mesmo CNPJ é quem compra."""
    j = _pede(q=cnpj, ordenacao="relevancia", tam_pagina=100)
    meu = lambda x: so_digitos(x.get("fornecedor_ni")) == cnpj
    achados, total, compras = [x for x in j.get("items") or [] if meu(x)], int(j.get("total") or 0), 0
    if total > len(achados):  # há mais páginas, ou o CNPJ também aparece como órgão
        if achados:
            f, pag = str(achados[0]["fornecedor_id"]), 1
            j = _pede(q=cnpj, fornecedores=f)
            todos = int(j.get("total") or 0)
            achados = j.get("items") or []
            while len(achados) < min(todos, MAXIMO) and j.get("items"):
                pag += 1
                j = _pede(q=cnpj, fornecedores=f, pagina=pag)
                achados += j.get("items") or []
            achados = [x for x in achados if meu(x)]
        else:
            todos = 0
        compras, total = max(0, total - todos), todos
    return {"linhas": [c for c in map(linha, achados) if c], "total": total, "compras": compras}


def trazer(indice: Indice, cnpj: str) -> dict:
    """Põe no índice o que a busca achou. Sem resposta, vale o que já havia, e `pncp` diz isso."""
    if r := indice.no_cofre([chave := "busca:" + cnpj], VALE).get(chave):
        return r
    try:
        r = buscar(cnpj)
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return {"pncp": False, "total": 0, "lidos": 0, "compras": 0}
    muda = ("valor", "assinatura", "inicio", "fim", "atualizado")
    with indice._trava, indice.abre() as b:
        for c in r["linhas"]:
            b.execute(f"insert or ignore into contratos values({','.join('?' * len(CAMPOS))})", [c[k] for k in CAMPOS])
            # o que já estava só muda se a busca traz publicação mais nova
            b.execute(f"update contratos set {', '.join(f'{k}=coalesce(?,{k})' for k in muda)} where controle=? and coalesce(atualizado,'')<?", (*(c[k] for k in muda), c["controle"], c["atualizado"]))
    r = {"pncp": True, "total": r["total"], "lidos": len(r["linhas"]), "compras": r["compras"], "quando": time.time()}
    indice.por_no_cofre(chave, r)
    return r


def resumir(linhas: list[dict], hoje: date) -> dict:
    """A história do fornecedor: o que vendeu em cada ano e a quem, em contratos e empenhos. Publicação repetida conta uma vez."""
    vistos = {}
    for c in sorted(linhas, key=lambda c: c["controle"]):
        d = gestao.dia(c.get("assinatura") or c.get("inicio"))
        if not c.get("receita") and d and d <= hoje:
            vistos.setdefault(raiox.chave(c), (d.year, c.get("orgao") or "", c["valor"] if 0 < (c.get("valor") or 0) <= raiox.VALOR_MAXIMO else 0))
    anos, orgaos = defaultdict(lambda: [0, 0.0]), defaultdict(lambda: [0, 0.0])
    for ano, orgao, valor in vistos.values():
        for d, k in ((anos, ano), (orgaos, orgao)):
            d[k][0] += 1
            d[k][1] += valor
    arruma = lambda d: [[k, n, round(v, 2)] for k, (n, v) in d.items()]
    return {"contratos": len(vistos), "valor": round(sum(v[1] for v in anos.values()), 2), "orgaos": len(orgaos), "por_ano": sorted(arruma(anos)), "por_orgao": sorted(arruma(orgaos), key=lambda x: (-x[2], x[0]))[:8]}
