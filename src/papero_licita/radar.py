"""Contratos de outras empresas, no mesmo ramo, que estão para acabar: é onde pode sair licitação nova.

É um palpite com data, não uma previsão: o órgão pode prorrogar, desistir ou já ter licitado."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date, timedelta

from . import gestao
from .contratos import Indice
from .modelo import dobrar

DE, ATE = 20, 240  # dias a partir de hoje
UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()
_COMUNS = set("""contratacao empresa especializada prestacao servicos servico fornecimento aquisicao atender necessidades municipio municipal secretaria
prefeitura objeto presente contrato registro precos futura eventual conforme termo referencia condicoes especificacoes estabelecidas edital anexos pregao eletronico
publica publico orgao demandas diversas diversos sistema visando estado federal administracao pessoa juridica quantidades exigencias instrumento realizacao execucao
materiais material incluindo mediante atendimento demanda decorrente processo licitacao dispensa ficam fazem parte todos todas sobre entre unidades unidade setor saude
educacao fundo geral manutencao locacao equipamentos produtos atividades necessarios necessarias destinados destinadas referente valor lote itens item""".split())  # fmt: skip
_PALAVRA = re.compile(r"[a-z]{5,}")


def limpar(d: dict) -> dict:
    """O que a pessoa escolheu, no formato que se guarda."""
    def frases(v) -> list[str]:
        vistas = {}
        for p in v or []:
            p = " ".join(str(p).split())[:60]
            if len(re.sub(r"[^a-z0-9]", "", dobrar(p))) >= 3:
                vistas.setdefault(dobrar(p), p)
        return list(vistas.values())[:12]

    try:
        minimo = max(0.0, min(float(d.get("minimo") or 0), 1e10))
    except (TypeError, ValueError):
        minimo = 0.0
    return {"palavras": frases(d.get("palavras")), "menos": frases(d.get("menos")), "ufs": [u for u in UFS if u in (d.get("ufs") or [])], "minimo": minimo}


def _casa(frase: str) -> re.Pattern:
    """Todas as palavras da frase, em qualquer ordem, cada uma no começo de uma palavra do texto."""
    return re.compile("".join(rf"(?=.*\b{re.escape(p)})" for p in re.findall(r"[a-z0-9]+", dobrar(frase))), re.S)


def procurar(indice: Indice, busca: dict, meu_cnpj: str, hoje: date) -> list[dict]:
    if not busca["palavras"]:
        return []
    casos = [(p, _casa(p)) for p in busca["palavras"]]
    evita = [_casa(p) for p in busca.get("menos") or []]
    marcas = ",".join("?" * len(busca["ufs"]))
    with indice.abre() as b:
        rs = b.execute(
            f"select * from contratos where fim between ? and ? and coalesce(receita,0)=0 and substr(cnpj,1,8)<>? {f'and uf in ({marcas})' if marcas else ''} order by fim",
            ((hoje + timedelta(DE)).isoformat(), (hoje + timedelta(ATE)).isoformat(), meu_cnpj[:8], *busca["ufs"])).fetchall()  # fmt: skip
    out, vistos = [], set()
    for r in rs:
        ini, fim = gestao.dia(r["inicio"]), gestao.dia(r["fim"])
        # compra pontual não se repete no fim da vigência
        if not gestao.eh_contrato(r := dict(r)) or not ini or (fim - ini).days < 180:
            continue
        t = dobrar(r["objeto"] or "")
        achou = [p for p, x in casos if x.match(t)]
        chave = (r["orgao_cnpj"], r["cnpj"], r["fim"], t[:80])
        if achou and chave not in vistos and not any(x.match(t) for x in evita):
            vistos.add(chave)
            out.append({**r, "achou": achou})
    return out


def juntar(itens: list[dict], minimo: float) -> list[dict]:
    """O mesmo objeto, no mesmo órgão e com o mesmo fim, dividido entre fornecedores, é um caso só.
    O valor mínimo vale para a soma; contrato sem valor publicado continua na lista."""
    grupos: dict[tuple, list[dict]] = {}
    for c in itens:
        grupos.setdefault((c["orgao_cnpj"], c["fim"], dobrar(c["objeto"] or "")[:80]), []).append(c)
    out = []
    for g in grupos.values():
        g.sort(key=lambda c: -(c["valor"] or 0))
        soma = round(sum(c["valor"] or 0 for c in g), 2) or None
        if soma is None or soma >= minimo:
            out.append({**g[0], "valor": soma, "mais": len(g) - 1, "conferido": all(c["conferido"] for c in g), "conferir": [m for c in g for m in c["conferir"]][:3]})
    return out


def com_termos(c: dict, termos: list[dict] | None, hoje: date) -> dict | None:
    """Ajusta a data pelos aditivos. None se o contrato já foi prorrogado para além do radar ou rescindido."""
    v = gestao.vigencia(c, termos)
    if v["rescindido"] or not v["fim"] or (v["fim"] - hoje).days > ATE:
        return None
    return {**c, "fim": v["fim"].isoformat(), "conferido": termos is not None, "conferir": v["conferir"], "dias": (v["fim"] - hoje).days, "aditivos": len(termos or [])}


def sugerir(indice: Indice, objetos: list[str], n: int = 8) -> list[str]:
    """Palavras que a empresa repete nos contratos dela e que são raras nos dos outros."""
    meus = Counter(p for o in objetos for p in set(_PALAVRA.findall(dobrar(o))) - _COMUNS)
    if not meus:
        return []
    with indice.abre() as b:
        fora = [r[0] for r in b.execute("select objeto from contratos limit 20000")]
    todos = Counter(p for o in fora for p in set(_PALAVRA.findall(dobrar(o or ""))))
    como = {}
    for o in objetos:  # devolve com acento, como está escrito no contrato
        for p in re.findall(r"[^\W\d_]{5,}", o.lower()):
            como.setdefault(dobrar(p), p)
    minimo = 2 if len(objetos) >= 4 else 1
    nota = {p: k * math.log((len(fora) + 1) / (todos[p] + 1)) for p, k in meus.items() if k >= minimo}
    return [como.get(p, p) for p in sorted(nota, key=lambda p: -nota[p])[:n]]
