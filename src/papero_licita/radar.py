"""Contratos de outras empresas, no mesmo ramo, que estão para acabar: é onde pode sair licitação nova.

É um palpite com data, não uma previsão: o órgão pode prorrogar, desistir ou já ter licitado."""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date, timedelta

from . import gestao
from .assunto import COMUM, nucleo
from .contratos import Indice
from .modelo import dobrar

DE, ATE = 20, 240  # dias a partir de hoje
UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()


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
    rs = indice.com_palavras(busca["palavras"], (hoje + timedelta(DE)).isoformat(), (hoje + timedelta(ATE)).isoformat(), busca["ufs"])
    out, vistos = [], set()
    for r in rs:
        if r["cnpj"][:8] == meu_cnpj[:8]:
            continue
        ini, fim = gestao.dia(r["inicio"]), gestao.dia(r["fim"])
        # compra pontual não se repete no fim da vigência
        if not gestao.eh_contrato(r) or not ini or (fim - ini).days < 180:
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


_LIGA = {"de", "da", "do", "das", "dos", "e", "em", "para", "com", "a", "o"}
_VAGO = set("""diverso diversa vario varia utilizado utilizada realizado realizada realizacao utilizacao manter manutencao novo nova grande pequeno medio alto baixo cidade bairro regiao interior rural urbano urbana
aluno alunos escola escolas rede gerais tecnico tecnica suporte uso area areas projeto projetos sistema sistemas programa gestao plano acao acoes mensal anual diario diaria hora horas dia dias parque centro capital
programada programado operacional operacionais profissional profissionais usuario usuarios servidor servidores populacao paciente pacientes hospital credenciamento chamamento dispensa inexigibilidade
empenha empenho despesa despesas ocorrer seguinte seguintes serem executado executada executados executadas terceirizado terceirizada administrativo administrativos auxiliar auxiliares almoxarifado central qualificado qualificada
estabelecimento estabelecimentos solucao solucoes uasg insumo insumos personalizado personalizada confeccao instalacao instalacoes preventiva corretiva perfeito bom estado condicao contendo composto composta tecnologia
referente referentes processo ordem nota participacao realizar garantir garantia oferta venda compra locacao evento eventos familiar agricultura individual coletivo comunidade primeiro segundo proprio propria
entrega entregas quando relativo relativa relacao lista tabela marca modelo original originais genuina genuinas proposta vencedora sistemica instituto universidade campus fundacao autarquia ministerio policia""".split())  # fmt: skip


def _frases(objeto: str) -> dict[str, str]:
    """As palavras do núcleo do objeto e os pares vizinhos ("transporte escolar"), sem acento -> como se escreve."""
    out, antes = {}, None
    limpo = nucleo(objeto)
    for w in re.findall(r"[^\W\d_]+", objeto):
        d = dobrar(w)
        if d in _LIGA:
            continue
        if len(d) < 4 or d in COMUM or d not in limpo:
            antes = None
            continue
        corta = 2 if len(d) > 7 and d.endswith("ares") else 1 if len(d) > 5 and d[-2:] in ("os", "as") else 0
        if corta:  # a busca é pelo começo da palavra: "asfáltico" acha "asfálticos"
            d, w = d[:-corta], w[:-corta]
        vago = d in _VAGO or d + "s" in _VAGO
        if not vago:
            out.setdefault(d, w.lower())
        if antes and antes[0] != d and not (vago and antes[2]):
            out.setdefault(f"{antes[0]} {d}", f"{antes[1]} {w.lower()}")
        antes = (d, w.lower(), vago)
    return out


def onde_atua(contratos: list[dict]) -> list[str]:
    """Os estados que somam nove de cada dez contratos da empresa. Quem atua em quase todos procura no país."""
    v = Counter(c["uf"] for c in contratos if c.get("uf") in UFS)
    out, soma = [], 0
    for u in sorted(v, key=lambda u: (-v[u], u)):
        if soma >= 0.9 * v.total():
            break
        out.append(u)
        soma += v[u]
    return sorted(out) if len(out) <= 15 else []


def sugerir(indice: Indice, objetos: list[str], n: int = 6) -> list[str]:
    """As frases que melhor dizem o que a empresa faz: aparecem em muitos contratos dela e em poucos dos outros.
    Cada uma escolhida cobre contratos que as anteriores não cobriam."""
    unicos = list({nucleo(o)[:90]: o for o in objetos if o}.values())[:400]
    onde, forma = {}, {}
    for k, o in enumerate(unicos):
        for f, bonita in _frases(o).items():
            onde.setdefault(f, set()).add(k)
            forma.setdefault(f, bonita)
    minimo = 1 if len(unicos) < 4 else max(2, len(unicos) // 40)
    cidades = indice.cidades()
    boas = sorted((f for f in onde if len(onde[f]) >= minimo and f not in cidades), key=lambda f: (-len(onde[f]), " " not in f, f))[:80]
    usos, total = indice.usos(boas)
    nota = {}
    for f in boas:
        lift = len(onde[f]) / len(unicos) / max((usos[f] + 1) / (total + 1), 1e-6)
        # rara demais é nome de rua, de banda ou de pessoa; comum demais não separa ninguém
        if total < 1000 or lift >= 5 and 0.0002 * total <= usos[f] <= 0.08 * total:
            nota[f] = math.log(1 + min(lift, 100)) * (1.4 if " " in f else 1)
    out, falta = [], set(range(len(unicos)))
    while nota and len(out) < n:
        f = max(nota, key=lambda f: (len(onde[f] & falta) * nota[f], f))
        if len(onde[f] & falta) < max(minimo, 0.04 * len(unicos) if out else 0):
            break
        out.append(forma[f])
        falta -= onde[f]
        nota = {x: v for x, v in nota.items() if not set(x.split()) & set(f.split()) or not (set(x.split()) <= set(f.split()) or set(f.split()) <= set(x.split()))}
    return out
