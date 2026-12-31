"""Qualificação econômico-financeira: o que o edital pede em índices, patrimônio e capital, e a conta com o último balanço.

Os números do balanço são digitados pela empresa uma vez. A conta diz se o número alcança o que o trecho pede; não diz que
a empresa está habilitada, porque o edital também cobra forma, registro e, às vezes, dois exercícios."""

from __future__ import annotations

import math
import re
from datetime import date

from .atestados import _janela, numero
from .modelo import Documento, dobrar

CAMPOS = {"ativo_circulante": "Ativo circulante", "realizavel": "Realizável a longo prazo", "ativo_total": "Ativo total", "passivo_circulante": "Passivo circulante",
          "passivo_longo": "Passivo não circulante", "patrimonio": "Patrimônio líquido", "capital": "Capital social integralizado"}  # fmt: skip
NOMES = {"LG": "Liquidez geral", "LC": "Liquidez corrente", "SG": "Solvência geral", "EG": "Endividamento geral"}
FORMULAS = {"LG": "(ativo circulante + realizável a longo prazo) ÷ (passivo circulante + não circulante)", "LC": "ativo circulante ÷ passivo circulante",
            "SG": "ativo total ÷ (passivo circulante + não circulante)", "EG": "(passivo circulante + não circulante) ÷ ativo total"}  # fmt: skip
_TEM = re.compile(r"patrimonio liquido|capital|liquidez|solvencia|endividamento")
_NAO = re.compile(r"(?:mais de|superior a|detenha|detentor)[^.;]{0,25}% ?(?:\([^)]*\) ?)?do capital|socio|\[definir|definir percentual|ate o limite|limitad\w+ a|que possibilita|art\. 31 da lei n|subcontrat|consorcio[^.;]{0,60}acrescimo|\.{6}")
_ID = {"LG": re.compile(r"liquidez geral|\bi?lg\b"), "LC": re.compile(r"liquidez corrente|\bi?lc\b"), "SG": re.compile(r"solvencia geral|\bi?sg\b|solvencia \(sg\)")}
_MINIMO = re.compile(r"(?P<q>igua(?:l|is) ou (?:superior|maior)(?:es)?|(?:superior|maior)(?:es)?(?: ou igua(?:l|is))?|nao inferior(?:es)?|no minimo|minim[oa] de|>=|≥|>)(?: ?(?:a|que|do que|de))? ?(?P<n>\d{1,2}(?:[.,]\d{1,3})?)(?![\d%])(?! ?(?:%|por cento|dias|meses|anos|/))")
_ENDIVIDA = re.compile(r"endividamento[^;]{0,160}?(?:inferior(?:es)?|menor(?:es)?|maximo|ate|<=|≤|<)(?: ou igua(?:l|is))?(?: ?(?:a|que|de|do que))? ?(?P<n>[01][.,]\d{1,3}|1)(?![\d%])")
_PCT = r"(?P<n>\d{1,2}(?:,\d+)?) ?(?:%|por cento)"
_CAPITAL = re.compile(r"(?P<q>patrimonio liquido|\bcapital\b(?! circulante| de giro)(?: social)?(?: minimo| integralizado| registrado)*)(?P<meio>(?:(?!\bcirculante liquido|\bcapital de giro)[^;%]){0,170}?)" + _PCT + r"(?P<fim>[^;]{0,150})")
_GIRO = re.compile(r"(?:capital circulante liquido|capital de giro)(?:(?!patrimonio liquido)[^;%]){0,330}?" + _PCT + r"(?P<fim>[^;]{0,150})")
_FIXO = re.compile(r"(?P<q>patrimonio liquido|capital(?: social)?(?: minimo| integralizado)*)[^;%]{0,90}?(?:minim\w+|nao inferior|igual ou superior)[^;%]{0,60}?r\$ ?(?P<n>\d{1,3}(?:\.\d{3})+(?:,\d\d)?)")
_SE = re.compile(r"\b(?:caso|quando|se)\b[^;]{0,260}?(?:indice|liquidez|resultado)|que (?:apresentar|obtiver|nao atingir)\w*[^;]{0,120}?(?:indice|resultado|liquidez)|em qualquer (?:um )?d[oe]s (?:referidos )?indices|nao atingirem|nao atendimento (?:aos|dos) indices|apenas um dos indices|caso o (?:sub)?item|alternativa(?:mente)?\b")
_DOZE = re.compile(r"(?:doze avos|1/12|[×x] ?12)[^;]{0,260}patrimonio liquido|patrimonio liquido[^;]{0,200}(?:doze avos|1/12|[×x] ?12\b)")
DOCS = ("edital", "termo_referencia", "aviso")


def exigido(docs: list[Documento]) -> dict | None:
    """Índices mínimos, patrimônio ou capital mínimo e a regra de um doze avos, cada um com a fonte."""
    out: dict = {"indices": {}, "capital": [], "doze_avos": None, "dois_anos": None}
    vistos = set()
    for d in sorted((d for d in docs if d.tipo in DOCS and not d.igual_a and not d.erro), key=lambda d: DOCS.index(d.tipo)):
        cs = d.clausulas
        for i, c in enumerate(cs):
            t0 = t = dobrar(c.texto)
            if not _TEM.search(t) or " | " in c.texto and len(c.texto) > 1500:
                continue
            # a cláusula quebrada pela página continua na seguinte, e a condição pode ter ficado na anterior
            if not re.search(r"[.;:] ?$", t) and i + 1 < len(cs):
                t = t.rstrip() + " " + dobrar(cs[i + 1].texto)[:400]
            antes = dobrar(cs[i - 1].texto)[-260:] if i and not re.search(r"[.;:] ?$", cs[i - 1].texto) else ""
            if _NAO.search(t0) and not re.search(r"indices? de liquidez|\(lg\)", t0):
                continue
            aqui = [k for k, p in _ID.items() if p.search(t0)]
            if aqui and not re.search(r"justifica|jurisprud", t0):
                ms = list(_MINIMO.finditer(t))
                for k in aqui:
                    p = _ID[k].search(t0)
                    # o número vem depois do nome; "resultado superior a 1 no índice de LG" vem antes
                    m = next((m for m in ms if m.start() >= p.end() and m.start() - p.end() < 420), None)
                    colado = next((m for m in reversed(ms) if m.end() <= p.start() and re.fullmatch(r"[^.;]{0,45}(?:indice|no|de)[^.;]{0,12}", t[m.end() : p.start()])), None)
                    # "todos os seguintes índices maiores que 1: a) liquidez geral; b) ..."
                    lista = next((m for m in ms if m.end() <= p.start() and re.search(r"indices[^.;:]{0,40}$", t[: m.start()]) and ":" in t[m.end() : p.start()]), None)
                    m = colado or m or lista
                    if not m or not 0.1 <= (n := float(m["n"].replace(",", "."))) <= 5 or k in out["indices"]:
                        continue
                    out["indices"][k] = {"minimo": n, "igual": bool(re.search(r"igua|nao inferior|minim|>=|≥", m["q"])), "fonte": c.citar(_janela(c, p, 230))}
            if (m := _ENDIVIDA.search(t)) and m.start() < len(t0) and "EG" not in out["indices"]:
                out["indices"]["EG"] = {"maximo": float(m["n"].replace(",", ".")), "igual": bool(re.search(r"igua|ate|maximo|<=|≤", m[0])), "fonte": c.citar(_janela(c, m, 230))}
            for tipo, p in (("giro", _GIRO), ("capital", _CAPITAL), ("fixo", _FIXO)):
                for m in p.finditer(t):
                    if m.start() >= len(t0) or tipo == "capital" and not re.search(r"valor|estimad|proposta|contrata", m["fim"]):
                        continue
                    trecho = t[max(0, m.start() - 60) : m.end()]
                    x = {"qual": "giro"} if tipo == "giro" else {"qual": "ou" if "patrimonio" in trecho and re.search(r"capital(?! circulante| de giro)", trecho) else "patrimonio" if "patrimonio" in m["q"] else "capital"}
                    fim = m["fim"] if tipo != "fixo" else ""
                    x |= {"valor": numero(m["n"])} if tipo == "fixo" else {"pct": numero(m["n"]), "sobre": "proposta" if re.search(r"^[^.]{0,60}\bproposta", fim) or "proposta" in fim and "estimad" not in fim else "estimado"}
                    if "pct" in x and not 0 < x["pct"] <= 30:
                        continue
                    x["parcela"] = bool(re.search(r"\bite(?:m|ns)\b|parcela|\blotes?\b|\bgrupos?\b", fim))
                    x["anual"] = bool(re.search(r"(?:doze|12)(?: \(doze\))? meses|anual", fim))
                    inicio = antes + " " + t[max(0, m.start() - 420) : m.start()]
                    resto = t[m.end("n") : m.end() + 120]
                    x["se_indice"] = bool(_SE.search(inicio)) or bool(re.search(r"\bou (?:de |os )?indices|\bcaso os indices|\bou,? alternativamente", resto))
                    x["me"] = bool(re.search(r"microempresa|empresa de pequeno porte|\bme\b[^.]{0,8}epp", inicio[-330:])) and not x["se_indice"]
                    k = (x["qual"], x.get("pct"), x.get("valor"))
                    if k not in vistos and (tipo == "giro" or not any(y["qual"] != "giro" and (y["qual"] == x["qual"] or "ou" in (y["qual"], x["qual"])) and y.get("pct") == x.get("pct") and y.get("valor") == x.get("valor") for y in out["capital"])):
                        vistos.add(k)
                        out["capital"].append({**x, "fonte": c.citar(_janela(c, m, 230))})
            if out["doze_avos"] is None and (m := _DOZE.search(t)) and m.start() < len(t0):
                out["doze_avos"] = {"fonte": c.citar(_janela(c, m, 230))}
            if out["dois_anos"] is None and re.search(r"balanco", t) and (m := re.search(r"(?:dois|2) ?(?:\(dois\) )?(?:ultimos )?exercicios", t0)):
                out["dois_anos"] = {"fonte": c.citar(_janela(c, m))}
    out["capital"] = out["capital"][:6]
    return out if out["indices"] or out["capital"] or out["doze_avos"] else None


def indices(b: dict) -> dict[str, float | None]:
    v = lambda k: b.get(k) if b.get(k) is not None else None
    ac, rlp, at, pc, pnc = (v(k) for k in ("ativo_circulante", "realizavel", "ativo_total", "passivo_circulante", "passivo_longo"))
    soma = lambda a, z: None if a is None else a + (z or 0)
    div = lambda a, z: None if a is None or z is None else a / z if z else float("inf")
    # passivo em branco não é zero: melhoraria a liquidez e a solvência sem a empresa ter dito. Realizável em branco só piora
    exige = None if pc is None or pnc is None else pc + pnc
    return {"LG": div(soma(ac, rlp), exige), "LC": div(ac, pc), "SG": div(at, exige), "EG": None if exige is None or not at else exige / at}


def avisos(b: dict) -> list[str]:
    """Contas que o balanço tem de fechar: pega número trocado na digitação."""
    v, out = {k: b.get(k) for k in CAMPOS}, []
    if None not in (v["ativo_total"], v["passivo_circulante"], v["patrimonio"]) and abs((dif := v["ativo_total"] - v["passivo_circulante"] - (v["passivo_longo"] or 0) - v["patrimonio"])) > max(1, v["ativo_total"] * 0.005):
        out.append(f"o ativo total não é igual a passivo mais patrimônio líquido: a diferença é de {_reais(abs(dif))}")
    if None not in (v["ativo_total"], v["ativo_circulante"]) and v["ativo_circulante"] + (v["realizavel"] or 0) > v["ativo_total"] + 1:
        out.append("ativo circulante mais realizável a longo prazo passa do ativo total")
    return out


def _reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def duas_casas(k: str, n: float | None) -> float | None:
    """Como se escreve no edital, e sem favorecer: corta o que quer ser alto e sobe o endividamento, que quer ser baixo."""
    return None if n is None else min(math.ceil(n * 100 - 1e-7) / 100 if k == "EG" else int(n * 100 + 1e-7) / 100, 9999.0)


def cruzar(exige: dict | None, b: dict | None, valor: float | None, carteira: float = 0) -> dict | None:
    """As contas do balanço contra o edital. `valor` é o estimado da licitação; `carteira`, a soma dos contratos em vigor."""
    if not exige:
        return None
    b, contas = b or {}, []
    tenho = indices(b)
    for k, x in exige["indices"].items():
        alvo, n = x.get("minimo", x.get("maximo")), tenho[k]
        curto = duas_casas(k, n)
        ok = None if n is None else (n >= alvo - 1e-9 if x["igual"] else n > alvo + 1e-9) if "minimo" in x else (n <= alvo + 1e-9 if x["igual"] else n < alvo - 1e-9)
        contas.append({"tipo": "indice", "sigla": k, "nome": NOMES[k], "formula": FORMULAS[k], "pede": alvo, "maximo": "maximo" in x, "igual": x["igual"], "tem": curto, "situacao": "sem_dado" if ok is None else "alcanca" if ok else "falta", "fonte": x["fonte"]})
    pl, cs, ac, pc = (b.get(k) for k in ("patrimonio", "capital", "ativo_circulante", "passivo_circulante"))
    for x in exige["capital"]:
        alvo = None if x.get("me") else x["valor"] if "valor" in x else round(valor * x["pct"] / 100, 2) if valor and x["sobre"] == "estimado" else None
        tem = (None if ac is None or pc is None else ac - pc) if x["qual"] == "giro" else max((n for n in (pl, cs) if n is not None), default=None) if x["qual"] == "ou" else pl if x["qual"] == "patrimonio" else cs
        nome = {"giro": "Capital de giro (ativo menos passivo circulante)", "ou": "Capital social ou patrimônio líquido", "patrimonio": "Patrimônio líquido", "capital": "Capital social"}[x["qual"]] + (", na regra de ME e EPP" if x.get("me") else "")
        contas.append({"tipo": "capital", "nome": nome, **{k: x.get(k) for k in ("pct", "sobre", "parcela", "anual", "se_indice", "qual")}, "base": valor if "valor" not in x and x["sobre"] == "estimado" else None, "pede": alvo, "tem": tem,
                       "teto": round(tem * 100 / x["pct"], 2) if tem and tem > 0 and x.get("pct") else None, "situacao": "leia" if alvo is None else "sem_dado" if tem is None else "alcanca" if tem >= alvo else "falta", "fonte": x["fonte"]})  # fmt: skip
    if x := exige["doze_avos"]:
        alvo = round(carteira / 12, 2) if carteira else None
        contas.append({"tipo": "doze", "nome": "Um doze avos dos contratos em vigor", "pede": alvo, "base": carteira or None, "tem": pl, "situacao": "leia" if alvo is None else "sem_dado" if pl is None else "alcanca" if pl >= alvo else "falta", "fonte": x["fonte"]})
    return {"contas": contas, "tem_balanco": any(b.get(k) is not None for k in CAMPOS), "exercicio": b.get("exercicio"), "dois_anos": exige["dois_anos"]}


def motivos(x: dict | None, sessao: date) -> list[tuple[str, str, list, str]]:
    """O que a conta diz para o sinal: (nível, texto, fontes, ação)."""
    if not x:
        return []
    cs, out = x["contas"], []
    if not x["tem_balanco"]:
        pede = [n for n, tem in (("índices de liquidez", any(c["tipo"] == "indice" for c in cs)), ("patrimônio ou capital mínimo", any(c["tipo"] == "capital" for c in cs)), ("um doze avos dos contratos", any(c["tipo"] == "doze" for c in cs))) if tem]
        return [("resolver", f"O edital pede {' e '.join(filter(None, [', '.join(pede[:-1]), pede[-1]]))}: cadastre os números do último balanço para comparar", [c["fonte"] for c in cs[:2]], "balanco")]
    n2 = lambda v: f"{v:.2f}".replace(".", ",")
    ruins = [c for c in cs if c["tipo"] == "indice" and c["situacao"] == "falta"]
    troca = [c for c in cs if c["tipo"] == "capital" and c["se_indice"]]
    fala = ", ".join(f"{c['nome'].lower()} de {n2(c['tem'])}" for c in ruins)
    regra = lambda c: f"o edital pede {'até ' if c['maximo'] else ''}{'mais de ' if not c['igual'] and not c['maximo'] else ''}{n2(c['pede'])}"
    if ruins and not troca:
        out.append(("impede", f"Pelo último balanço, {fala}: {regra(ruins[0])}", [c["fonte"] for c in ruins[:1]], "balanco"))
    elif ruins and all(c["situacao"] == "alcanca" for c in troca):
        c = troca[0]
        out.append(("atento", f"Pelo último balanço, {fala}: {regra(ruins[0])}, e aceita no lugar {c['nome'].lower()} de {_reais(c['pede'])}, que o seu alcança", [ruins[0]["fonte"], c["fonte"]], ""))
    for c in cs:
        if c["tipo"] == "indice" or c.get("se_indice") and not ruins or c["situacao"] not in ("falta", "leia"):
            continue
        if c["situacao"] == "leia":
            if c.get("se_indice") or c["tipo"] == "capital" and c["sobre"] == "proposta":
                lim = f": o seu alcança proposta de até {_reais(c['teto'])}" if c.get("teto") else ""
                out.append(("atento", f"{c['nome']} de {n2(c['pct']).removesuffix(',00')}% do valor da proposta{lim}" if c.get("pct") else f"Leia a regra de {c['nome'].lower()}", [c["fonte"]], ""))
            continue
        if c["tipo"] == "doze":
            out.append(("resolver", f"Um doze avos dos contratos em vigor no painel é {_reais(c['pede'])}, e o patrimônio líquido do balanço é {_reais(c['tem'])}", [c["fonte"]], ""))
            continue
        como = f" ({n2(c['pct']).removesuffix(',00')}% do valor estimado)" if c.get("pct") else ""
        parte = c["parcela"] or c["anual"]
        extra = ". Se for disputar só parte dos itens, a conta é sobre ela" if c["parcela"] else ". O edital conta sobre doze meses: confira o valor anual" if c["anual"] else ""
        abre = f"Pelo último balanço, {fala}, e n" if ruins and c["se_indice"] else "N"
        out.append(("resolver" if parte else "impede", f"{abre}esse caso o edital pede {c['nome'].lower()} de {_reais(c['pede'])}{como}: faltam {_reais(c['pede'] - c['tem'])}{extra}" if ruins and c["se_indice"] else f"{c['nome']}: o edital pede {_reais(c['pede'])}{como}, e o balanço traz {_reais(c['tem'])}. Faltam {_reais(c['pede'] - c['tem'])}{extra}", [c["fonte"]], "balanco"))
    if vazio := [c for c in cs if c["situacao"] == "sem_dado"]:
        out.append(("resolver", f"Falta número do balanço para a conta de {', '.join(c['nome'].lower() for c in vazio[:3])}", [c["fonte"] for c in vazio[:1]], "balanco"))
    if (ano := x.get("exercicio")) and ano < sessao.year - (1 if sessao.month >= 6 else 2):
        out.append(("resolver", f"O balanço cadastrado é de {ano}: na data da disputa já deve valer o de {sessao.year - (1 if sessao.month >= 6 else 2)}", [], "balanco"))
    elif ano and sessao.month == 5 and ano < sessao.year - 1:
        out.append(("atento", f"O balanço cadastrado é de {ano}. Desde 1º de maio, a empresa que não entrega a ECD já pode ter de apresentar o de {sessao.year - 1}: confira no edital e com o contador", [], "balanco"))
    return out


def do_relatorio(rel: dict) -> tuple[dict | None, float | None]:
    """O que o edital exige do balanço e o valor da licitação. Se o edital diz dois valores, a conta usa o maior."""
    vs = [v["valor"] for c in rel.get("contradicoes") or [] if c.get("nivel") == "principal" and c.get("nome") == "Valor total estimado" for v in c["valores"] if isinstance(v["valor"], (int, float))]
    unico = (rel.get("fatos") or {}).get("valor_total", {}).get("valor") or (rel.get("contratacao") or {}).get("valor")
    return rel.get("economica"), max(vs) if vs else unico
