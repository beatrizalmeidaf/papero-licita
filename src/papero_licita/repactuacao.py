"""Lê a convenção coletiva e a planilha de custos, para a repactuação não ser digitada.

O sistema Mediador, do governo, não aceita consulta por programa: a pessoa baixa a convenção lá e envia o arquivo.
Da convenção saem o registro, o início dos efeitos e o aumento dos salários, com o trecho. Quando há mais de um
percentual (piso, faixa salarial), todos aparecem e a pessoa escolhe. Da planilha sai quanto do custo é mão de obra,
e só quando os módulos somam o subtotal escrito nela."""

from __future__ import annotations

import re
from bisect import bisect_right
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
_OUTRO = re.compile(r"alimenta|refeic|cesta|insalubr|periculos|noturn|gratifica|multa|juros|desconto|contribui|custeio|assistencia|plano de saude|horas? extra|dispendio|ganho real|aumento real|na ordem de|variacao|sobre o percentual|insumo|odontolog|impacto economico|perfaz")
_DESCONTO = re.compile(r"\bdesconto (?:previsto|de |no |em )|\bdescontar\w*|mensalidade|contribuic\w+ (?:assist|sindic|negoc|confed)")
_PARTE = re.compile(r"\bdemais (?:empregad|trabalhador|func|cargo|salario)|administrativ|\b(?:acima|superior(?:es)?|recebem mais) (?:de|a|do)\b|\bfaixas?\b|\b(?:ate|inferior(?:es)? a) r\$")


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
            # "Para a faixa acima de R$ 5.701,00, o reajuste será de": o salário foi dito na frase anterior
            assunto = _SALARIO.search(frase + segue) or ("reajuste" in frase and re.search(r"reajuste (?:salarial|dos salarios)|faixas? de salari", antes[-420:]))
            if re.search(r"descont\w+ a titulo|contribuic\w+ (?:assist|sindic|negoc|confed)", frase) or _DESCONTO.search(frase) and re.match(r" ?(?:do|sob(?:re)?) ?(?:os? )?(?:menor |valor do )?salari", segue):
                continue  # desconto em folha, não aumento
            if not _SOBE.search(frase + segue) or not assunto or _OUTRO.search(perto[-75:] + segue):
                continue
            v = float(m[1].replace(",", "."))
            if not 0 < v < 40 or v in achados:
                continue
            d = next((d for x in _DESDE.finditer(frase + m[0] + depois[:160]) if (d := _data(x))), None)
            a = max(0, m.start() - 230)
            a = max(a, t.rfind("clausula ", a, m.start()))  # o trecho começa na própria cláusula, quando ela está perto
            b = m.end() + 110
            soma = bool(re.search(r"soma(?:d[oa]s?|r)? (?:a|ao|com)\b[^,.]{0,30}$", perto))
            achados[v] = {"percentual": v, "somar": soma, "parte": bool(_PARTE.search(frase)), "desde": d and d.isoformat(), "fonte": c.citar(("…" if a else "") + c.texto[a:b].strip() + ("…" if b < len(c.texto) else ""))}
    ls = list(achados.values())
    if ls and ls[0]["parte"]:  # reajuste por faixa de salário: nenhuma das faixas vale para todos
        ls = [{**x, "parte": True} for x in ls]
    if not ls:
        avisos.append("aumento dos salários não localizado; procure a cláusula de reajuste e digite")
    elif len(ls) > 1:
        avisos.append("há mais de um percentual; escolha o da função usada no contrato")
    elif ls[0]["parte"]:
        avisos.append("esse percentual pode valer só para parte dos empregados; leia o trecho antes de usar")
    if any(x["somar"] for x in ls):
        avisos.append("a convenção soma outro índice a esse percentual; leia o trecho e digite o total")
    if not regs:
        avisos.append("número de registro no Mediador não localizado")
    return {"registro": regs[0][1] if regs else "", "desde": desde and desde.isoformat(), "aumentos": ls[:8], "avisos": avisos}


_MARCA = re.compile(r"(?<!sub)(?<!sub-)(?<!sub )\bmodulo ?0?([1-7])\b(?!\.\d)|\bsub ?-? ?total\b")
# valor em reais, número com ponto decimal (Excel), número inteiro sozinho na célula, ou traço no lugar do zero
_VALOR = re.compile(r"(?<![\d,.])(?:(\d{1,3}(?:\.\d{3})+,\d{2}|\d+,\d{2}|\d+\.\d+)(?![\d,.]*\d)(?! ?%)|(?<=\| )(\d+)(?= ?(?:\||\n|$))|(?:r\$ ?|(?<=\| ))(-)(?= ?(?:\||\n|$|r\$|[a-g] )))")


def _valores(t: str) -> list[float]:
    v = []
    t = re.sub(r"(?<![\d.,])(\d{1,3})[.,](\d{3}),(\d{2})(?![\d,.])", r"\1.\2,\3", t)  # o OCR troca o ponto do milhar por vírgula
    for m in _VALOR.finditer(t):
        x = m[1] or m[2] or "0"
        v.append(float(x.replace(".", "").replace(",", ".") if "," in x else x))
    return v


def _somam(partes: list[float], total: float) -> bool:
    return total > 0 and abs(sum(partes) - total) <= max(0.06, total * 1e-4)


# o mesmo quadro nos modelos de universidades: as linhas têm só o nome do módulo e, no fim, a soma dos seis
_NOME = ("remuneracao", "encargos e beneficios", "rescisao", "reposicao do profissional ausente", "insumos diversos")
_SEIS = re.compile(r"^" + r"\n".join(n + r" \|(?P<m%d>" % i + r"[^\n]*)" for i, n in enumerate(_NOME, 1)) + r"\n(?:citl|custos indiretos)[^|\n]*\|(?P<m6>[^\n]*)\n(?:soma|valor)[^|\n]*\|(?P<t>[^\n]*)", re.M)


def _em_pe(t: str) -> tuple[list[tuple[float, float, int]], int]:
    """Quadro com um módulo por linha, em tabela ou em texto corrido: módulos 1 a 5 seguidos e o subtotal."""
    achou, falhou, ms = [], 0, list(_MARCA.finditer(t))
    for i in range(len(ms) - 5):
        j = ms[i : i + 6]
        if [m[1] for m in j] != ["1", "2", "3", "4", "5", None]:
            continue
        vs = [_valores(t[a.end() : b.start()]) for a, b in zip(j, j[1:])]
        fim = ms[i + 6].start() if i + 6 < len(ms) else len(t)
        k, sub = len(vs[0]), _valores(t[j[5].end() : min(fim, j[5].end() + 1500)])
        if not k or {len(v) for v in vs} != {k} or len(sub) < k:
            falhou += any(vs)
            continue
        for n in range(k):
            linha = [v[n] for v in vs]
            if _somam(linha, sub[n]):
                achou.append((sum(linha[:4]), sub[n], j[0].start()))
            else:
                falhou += sub[n] > 0
    for m in _SEIS.finditer(t):
        vs = [_valores("| " + re.sub(r"(?<!\S)-(?!\S)", "0,00", m[f"m{n}"].strip())) for n in range(1, 7)]
        total = _valores("| " + m["t"].strip())
        if not total or {len(v) for v in vs} != {len(total)}:
            falhou += any(any(v) for v in vs)
            continue
        for n, soma in enumerate(total):
            linha = [v[n] for v in vs]
            if _somam(linha, soma):
                achou.append((sum(linha[:4]), sum(linha[:5]), m.start()))
            else:
                falhou += soma > 0
    return achou, falhou


def _deitado(t: str) -> tuple[list[tuple[float, float, int]], int]:
    """Quadro com um posto por linha e um módulo por coluna; a soma confere com a última coluna."""
    achou, falhou, cab, pos = [], 0, None, 0
    for linha in t.split("\n"):
        cols = [c.strip() for c in linha.split("|")]
        onde = {m[1]: n for n, c in enumerate(cols) if (m := _MARCA.search(c)) and m[1]}
        if [onde.get(str(n)) for n in range(1, 6)] == list(range(onde.get("1", -9), onde.get("1", -9) + 5)):
            cab = (onde["1"], len(cols), "6" in onde)
        elif cab and len(cols) == cab[1]:
            vs = [_valores("| " + c) for c in cols[cab[0] :]]
            if len(vs) >= 6 + cab[2] and all(len(v) == 1 for v in vs[: 6 + cab[2]]):
                x = [v[0] for v in vs]
                if _somam(x[: 5 + cab[2]], x[5 + cab[2]]):
                    achou.append((sum(x[:4]), sum(x[:5]), pos))
                else:
                    falhou += x[5 + cab[2]] > 0
        pos += len(linha) + 1
    return achou, falhou


def ler_planilha(docs: list[Documento]) -> dict:
    """A parte da mão de obra é (módulos 1 a 4) ÷ (módulos 1 a 5) do quadro-resumo por empregado, do modelo da
    IN 5/2017. Custos indiretos, tributos e lucro incidem por igual sobre os dois lados."""
    postos, fonte, sem_soma = [], None, 0
    for d in docs:
        t, ini = "", []
        for c in d.clausulas:
            ini.append(len(t))
            t += dobrar(c.texto) + "\n"
        achou, falhou = _em_pe(t)
        if not achou:
            deitado, f = _deitado(t)
            achou, falhou = deitado, falhou + f
        sem_soma += falhou
        postos += [(a, b) for a, b, _ in achou]
        if achou and not fonte:
            fonte = d.clausulas[bisect_right(ini, achou[0][2]) - 1].citar()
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
