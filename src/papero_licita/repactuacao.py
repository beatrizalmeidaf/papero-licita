"""Lê a convenção coletiva e a planilha de custos, para a repactuação não ser digitada.

O sistema Mediador, do governo, não aceita consulta por programa: a pessoa baixa a convenção lá e envia o arquivo.
Da convenção saem o registro, o início dos efeitos e o aumento dos salários, com o trecho. Quando há mais de um
percentual (piso, faixa salarial), todos aparecem e a pessoa escolhe. Da planilha sai quanto do custo é mão de obra,
e só quando os módulos somam o subtotal escrito nela."""

from __future__ import annotations

import re
from datetime import date

from .modelo import Documento, dobrar

MESES = {m: n for n, m in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1)}
_REG = re.compile(r"registro no mte:?[^.]{0,160}?\b((?!mr)[a-z]{2}\d{6}/\d{4})\b")
_DIA = r"(\d{1,2})[º°o]? ?(?:\([^)]*\) ?)?(?:de |/)([a-z]+|\d{1,2})(?: de |/)(\d{4})"
_VIG = re.compile(r"vigencia[^.;]{0,120}periodo de " + _DIA)
_DESDE = re.compile(r"a partir d[eo] (?:dia )?" + _DIA)
_PCT = re.compile(r"(?<![\d.,])(\d{1,2}(?:[.,]\d{1,4})?) ?%")
_SOBE = re.compile(r"aplicacao do percentual|reajust|majora|corrig|correca|aument")
_SALARIO = re.compile(r"salari|pisos?\b|remunera")
# percentual de outra coisa: benefício, adicional, desconto, juros, parcela do aumento
_OUTRO = re.compile(r"alimenta|refeic|cesta|insalubr|periculos|noturn|gratifica|multa|juros|desconto|contribui|custeio|assistencia|plano de saude|horas? extra|dispendio|ganho real|aumento real|na ordem de|variacao|sobre o percentual|insumo|odontolog")


def _data(m: re.Match) -> date | None:
    d, mm, a = m.groups()[-3:]
    n = int(mm) if mm.isdigit() else MESES.get(mm)
    try:
        return date(int(a), n, int(d)) if n else None
    except ValueError:
        return None


def ler_convencao(docs: list[Documento]) -> dict:
    cs = [(c, dobrar(c.texto)) for d in docs for c in d.clausulas]
    avisos, regs = [], [(n, m[1].upper()) for n, (_, t) in enumerate(cs) for m in _REG.finditer(t)]
    if len({r for _, r in regs}) > 1:  # aditivos ou outras convenções no mesmo arquivo
        fim = next(n for n, r in regs if r != regs[0][1])
        if fim > regs[0][0]:
            cs = cs[:fim]
        avisos.append("o arquivo tem mais de uma convenção; foi lida só a primeira")
    todo = " ".join(t for _, t in cs)
    desde = next((d for m in _VIG.finditer(todo) if (d := _data(m))), None)
    achados: dict[float, dict] = {}
    for c, t in cs:
        for m in _PCT.finditer(t):
            antes, depois = t[: m.start()], t[m.end() :]
            # a frase do percentual, e dentro dela o pedaço mais perto dele
            ini = max(antes.rfind(". "), antes.rfind("; "), antes.rfind(": "), len(antes) - 420)
            frase, perto = antes[ini + 1 :], antes[max(ini + 1, len(antes) - 130) :]
            segue = re.split(r"[.;,]|\b[ea] \d", re.sub(r"^ ?\([^)]*\)", "", depois))[0][:90]
            if not _SOBE.search(frase + segue) or not _SALARIO.search(frase + segue) or _OUTRO.search(perto[-75:] + segue):
                continue
            v = float(m[1].replace(",", "."))
            if not 0 < v < 40 or v in achados:
                continue
            d = next((d for x in _DESDE.finditer(frase + m[0] + depois[:160]) if (d := _data(x))), None)
            a = max(0, m.start() - 230)
            a = max(a, t.rfind("clausula ", a, m.start()))  # o trecho começa na própria cláusula, quando ela está perto
            b = m.end() + 110
            soma = bool(re.search(r"soma(?:d[oa]s?|r)? (?:a|ao|com)\b[^,.]{0,30}$", perto))
            achados[v] = {"percentual": v, "somar": soma, "desde": d and d.isoformat(), "fonte": c.citar(("…" if a else "") + c.texto[a:b].strip() + ("…" if b < len(c.texto) else ""))}
    ls = list(achados.values())
    if not ls:
        avisos.append("aumento dos salários não localizado; procure a cláusula de reajuste e digite")
    elif len(ls) > 1:
        avisos.append("há mais de um percentual; escolha o da função usada no contrato")
    if any(x["somar"] for x in ls):
        avisos.append("a convenção soma outro índice a esse percentual; leia o trecho e digite o total")
    if not regs:
        avisos.append("número de registro no Mediador não localizado")
    return {"registro": regs[0][1] if regs else "", "desde": desde and desde.isoformat(), "aumentos": ls[:8], "avisos": avisos}


_MODULO = re.compile(r"^(?:[a-g] ?[|).-]? ?)?modulo ?([1-7]) ?[-:|]? ?(.*)$")
_VALOR = re.compile(r"(?<![\d,.%])(\d{1,3}(?:\.\d{3})*,\d{2}|\d+\.\d{1,}|\d+)(?![\d,.]*\d)(?! ?%)")


def _valores(t: str) -> list[float]:
    v = []
    for m in _VALOR.finditer(t):
        x = m[1]
        v.append(float(x.replace(".", "").replace(",", ".") if "," in x else x))
    return v


def ler_planilha(docs: list[Documento]) -> dict:
    """A parte da mão de obra é (módulos 1 a 4) ÷ (módulos 1 a 5) do quadro-resumo por empregado, do modelo da
    IN 5/2017. Custos indiretos, tributos e lucro incidem por igual sobre os dois lados."""
    postos, fonte, sem_soma = [], None, 0
    for d in docs:
        aberto: dict[int, list[float]] = {}
        for c in d.clausulas:
            t = dobrar(c.texto).replace("r$", "")
            cols = [p.strip() for p in t.split("|")]
            if m := _MODULO.match(" ".join(cols[:2]) if len(cols) > 2 or len(cols[0]) == 1 else cols[0]):
                n, vs = int(m[1]), _valores(" | ".join(cols[2:] if len(cols[0]) <= 2 else cols[1:]))
                if n == 1:
                    aberto = {}
                if vs and n <= 5:
                    aberto[n] = vs
            elif aberto and re.match(r"^\W*subtotal", t):
                vs = _valores(t.split("|", 1)[1] if "|" in t else t.rpartition(")")[2])
                if set(aberto) == {1, 2, 3, 4, 5} and len({len(x) for x in aberto.values()} | {len(vs)}) == 1:
                    for k, total in enumerate(vs):
                        ms = [aberto[n][k] for n in range(1, 6)]
                        if total <= 0:
                            continue
                        if abs(sum(ms) - total) > max(0.06, total * 1e-4):
                            sem_soma += 1
                            continue
                        postos.append((sum(ms[:4]), total))
                        fonte = fonte or c.citar()
                aberto = {}
    avisos = []
    if not postos:
        avisos.append("os módulos não somam o subtotal da planilha; confira e digite" if sem_soma else "quadro-resumo por empregado, com os módulos 1 a 5, não localizado; digite a parte da mão de obra")
        return {"parte": None, "avisos": avisos}
    partes = [a / b * 100 for a, b in postos]
    if sem_soma:
        avisos.append(f"{sem_soma} coluna(s) ficaram de fora, porque os módulos não somam o subtotal")
    if max(partes) - min(partes) > 0.5:
        avisos.append(f"a parte vai de {min(partes):.1f}% a {max(partes):.1f}% conforme o posto; o valor é a média simples, sem o número de postos".replace(".", ","))
    avisos.append("material e equipamento cobrados fora deste quadro não entram na conta")
    return {"parte": round(sum(partes) / len(partes), 2), "postos": len(postos), "menor": round(min(partes), 2), "maior": round(max(partes), 2), "fonte": fonte, "avisos": avisos}
