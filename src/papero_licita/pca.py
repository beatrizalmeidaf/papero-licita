"""Plano de Contratações Anual (PCA): o que o órgão disse que pretende contratar, para cruzar com o fim de um contrato.

Estar no plano não garante licitação, e não estar não a descarta: o órgão pode mudar o plano ou contratar fora dele."""

from __future__ import annotations

import re
from datetime import date, timedelta

from .assunto import parecenca
from .contratos import PNCP, Indice
from .modelo import dobrar

VALE = 7 * 24 * 3600
MAX_ITENS = 6000  # plano de órgão gigante, sem saber a unidade, não é varrido
ANTES, DEPOIS = 270, 240  # a data desejada pode vir antes ou depois do fim do contrato


def _paginas(indice: Indice, chave: str, url: str, tamanho: int, limite: int) -> list[dict] | None:
    def buscar(pega):
        out: list[dict] = []
        for p in range(1, limite // tamanho + 2):
            d = pega(url, {"pagina": p, "tamanhoPagina": tamanho})
            if not isinstance(d, list):
                break
            out += d
            if len(d) < tamanho:
                break
        return out

    return indice.guardado(chave, buscar, VALE)


def unidades(indice: Indice, orgao: str, ano: int) -> list[dict] | None:
    r = _paginas(indice, f"pca:{orgao}:{ano}", f"{PNCP}/orgaos/{orgao}/pca/{ano}/consolidado/unidades", 50, 1000)
    return None if r is None else [{"seq": u["sequencialPca"], "nome": u.get("nomeUnidade") or "", "n": u.get("quantidade") or 0} for u in r]


def itens(indice: Indice, orgao: str, ano: int, seq: int) -> list[dict] | None:
    r = _paginas(indice, f"pca:{orgao}:{ano}:{seq}", f"{PNCP}/orgaos/{orgao}/pca/{ano}/{seq}/itens", 500, MAX_ITENS)
    return None if r is None else [{"o_que": " ".join(str(i.get("descricao") or "").split())[:200], "grupo": " ".join(str(i.get("grupoContratacaoNome") or "").split())[:160], "classe": str(i.get("classificacaoSuperiorNome") or "")[:120],
             "servico": str(i.get("categoriaItemPcaNome") or "").startswith(("Serv", "Obra", "Solu", "Loca")), "valor": i.get("valorTotal"), "quando": str(i.get("dataDesejada") or "")[:10]} for i in r]  # fmt: skip


def _da_unidade(us: list[dict], nome: str) -> list[dict]:
    limpo = lambda t: " ".join(re.findall(r"[a-z0-9]+", dobrar(t)))
    n = limpo(nome)
    igual = [u for u in us if limpo(u["nome"]) == n] or [u for u in us if n and limpo(u["nome"]) and (n in limpo(u["nome"]) or limpo(u["nome"]) in n)]
    return igual if n else []


def previsto(indice: Indice, contrato: dict, casos: list[re.Pattern], hoje: date) -> dict:
    """O que o plano do órgão traz, do mesmo assunto, em volta do fim deste contrato."""
    fim = date.fromisoformat(contrato["fim"])
    de, ate = max(hoje - timedelta(60), fim - timedelta(ANTES)), fim + timedelta(DEPOIS)
    servico = str(contrato.get("categoria") or "").startswith(("Serv", "Obra", "Mão", "Loca", "Inform"))
    achou, houve, falhou, grande = [], False, False, False
    for ano in range(de.year, ate.year + 1):
        us = unidades(indice, contrato["orgao_cnpj"], ano)
        if us is None:
            falhou = True
            continue
        if not us:
            continue
        minhas = _da_unidade(us, contrato["unidade"] or "") or (us if sum(u["n"] for u in us) <= MAX_ITENS else [])
        if not minhas:
            grande = True
            continue
        for u in minhas[:12]:
            ls = itens(indice, contrato["orgao_cnpj"], ano, u["seq"])
            if ls is None:
                falhou = True
                continue
            houve = houve or bool(ls)
            for i in ls:
                if servico != i["servico"] or not i["quando"] or not de.isoformat() <= i["quando"] <= ate.isoformat():
                    continue
                t = dobrar(f"{i['o_que']} {i['grupo']}")
                if any(p.match(t) for p in casos) or parecenca(contrato["objeto"] or "", i["o_que"])[0] >= 0.5:
                    achou.append({**i, "ano": ano, "unidade": u["nome"]})
    # o plano separa a mesma contratação em muitos itens: mostra por grupo
    grupos: dict[tuple, dict] = {}
    for i in achou:
        k = (dobrar(i["grupo"] or i["o_que"]), i["unidade"], i["ano"])
        g = grupos.setdefault(k, {"nome": i["grupo"] or i["o_que"], "exemplo": i["o_que"], "valor": 0.0, "itens": 0, "quando": i["quando"], "unidade": i["unidade"], "ano": i["ano"]})
        g["valor"] += i["valor"] or 0
        g["itens"] += 1
        g["quando"] = min(g["quando"], i["quando"])
    ls = sorted(grupos.values(), key=lambda g: abs((date.fromisoformat(g["quando"]) - fim).days))
    s = "previsto" if ls else "falhou" if falhou else "nao_achei" if houve else "unidade" if grande else "sem_plano"
    return {"situacao": s, "itens": ls[:5], "total": len(ls)}
