"""Atestados de capacidade técnica: o que o edital exige deles, o que cada atestado da empresa traz e
quais têm a ver com a licitação. Só aproxima e faz a conta; quem decide se o atestado atende é a pessoa."""

from __future__ import annotations

import re
from datetime import date, timedelta

from .assunto import parecenca, raizes
from .modelo import Clausula, Documento, dobrar

# --- medidas que aparecem em atestado e em edital
UNIDADES = {
    "m²": r"m2|m²|metros? quadrados?", "m³": r"m3|m³|metros? cubicos?", "km": r"km|quilometros?", "m": r"m|metros?(?: lineares)?",
    "horas": r"horas?(?: (?:de voo|tecnicas|trabalhadas|homem))?|h/h|hst", "pontos de função": r"pontos? de funcao|pf", "postos": r"postos?(?: de (?:trabalho|servico))?",
    "trabalhadores": r"(?:trabalhador|colaborador|empregad|funcionari|profissiona|terceirizad)[a-z]*", "refeições": r"refeic(?:ao|oes)", "toneladas": r"toneladas?|ton|t",
    "kg": r"kg|quilos?|quilogramas?", "litros": r"litros?|l", "veículos": r"veiculos?", "equipamentos": r"equipamentos?|maquinas?|impressoras?|computadores", "usuários": r"usuarios?",
    "vidas": r"vidas|beneficiarios", "alunos": r"alunos?|estudantes", "leitos": r"leitos?", "páginas": r"paginas|copias|impressoes", "exames": r"exames", "unidades": r"unidades?|und?\.?|unid\.?|pecas?", "pontos": r"pontos?(?: (?:de rede|de iluminacao|luminosos))?",
    "kVA": r"kva", "kWp": r"kwp",
}  # fmt: skip
_UN = "|".join(f"(?P<u{n}>{p})" for n, p in enumerate(UNIDADES.values()))
_NOMES = list(UNIDADES)
_NUM = r"(?<![\d/.,§])(?P<n>\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"
QUANTIA = re.compile(_NUM + r" ?(?:\([^)\d]{3,90}\) ?)?(?:" + _UN + r")(?![a-z\d])(?! ?/)")

ASSUNTO = re.compile(r"atestad|aptidao|capacidade tecnic|capacitacao tecnic|experiencia (?:anterior|minima|previa)|qualificacao tecnic|acervo tecnic")
_FORA = re.compile(r"vistoria|visita|atestad\w* medic|saude ocupacional|atestar? (?:a|o|as|os) (?:nota|fatura|recebimento)|fiscal d[oe] contrato|multa|sancao|penalidade")
_MIN = re.compile(r"minim[oa]s?|(?:pelo|ao) menos|equivalente (?:a|ao)|correspondente(?:s)? a|nao inferior|igual ou superior|quantitativos? (?:de|exigid)|parcelas? de maior relevancia|caracteristicas")
_LEI = re.compile(r"limitad[ao]s? a|limite (?:de|estabelecido|maximo)|(?:sera|e) admitida a exigencia|(?:de|em) ate \d+ ?%|ate o limite|vedad\w+ limitac|maximo (?:de )?\d")
_TROCADA = re.compile(r"[„‡ÙÌıÒ√]")
_ITEM = re.compile(r"[•●▪·\-–*]|[a-z]\)|[ivx]+ ?[-–)]|\d{1,2} ?[-–)]")
_NAO_SOMA = re.compile(r"(?:nao (?:sera|serao|se)[^.;]{0,30}(?:admit|permit|aceit)\w*|vedad[oa])[^.;]{0,60}(?:somatorio|soma |somar)|(?:somatorio|soma)[^.;]{0,40}(?:nao (?:sera|serao)|vedad)|um unico atestado")
_SOMA = re.compile(r"somatorio|soma d[oea]s?|serao somad|um ou mais atestados")
_TEMPO = re.compile(r"(?P<n>\d{1,2}) ?(?:\([^)\d]{2,30}\) ?)?(?P<u>anos?|meses)\b")
_CAT = re.compile(r"acervo tecnic|\bcat\b|\bcao\b|(?:registrad|averbad|chancelad)\w*[^.;]{0,60}(?:crea|cau|cft|conselho|entidade profissional)")
_PESSOA = re.compile(r"tecnico-?\s?profissional|responsavel tecnico|responsaveis tecnicos|profissiona(?:l|is) (?:de nivel|detentor|habilitad|indicad|vinculad|com )|quadro (?:permanente|tecnico)|equipe tecnica|curriculo|engenheir[oa] |arquitet[oa] |^\W*(?:[a-z0-9.]{1,5}\)? ?[-.]? ?)?(?:tecnico de|encarregad|coordenador|especialista|profissional)")
_DELE = re.compile(r"tecnico-?\s?profissional|responsave(?:l|is) tecnicos?|profissiona(?:l|is) (?:de nivel|detentor|habilitad|indicad|vinculad|com )|em nome d[oe]s? (?:profissiona|responsave)|engenheir[oa] |arquitet[oa] ")
DOCS = ("edital", "termo_referencia", "outro", "aviso")


def numero(t: str) -> float:
    return float(t.replace(".", "").replace(",", ".")) if re.search(r",\d|\.\d{3}", t) else float(t)


def _quantias(t: str) -> list[tuple[float, str, re.Match]]:
    out = []
    for m in QUANTIA.finditer(t):
        k = next(int(g[1:]) for g, v in m.groupdict().items() if v and g != "n")
        if n := numero(m["n"]):
            out.append((n, _NOMES[k], m))
    return out


def _janela(c: Clausula, m: re.Match, lado: int = 170) -> str:
    """Trecho literal em volta do achado. A posição vem do texto dobrado, que é quase do mesmo tamanho."""
    x = " ".join(c.texto.split())
    if len(x) <= 2 * lado + 60:
        return x
    a, b = max(0, m.start() - lado), min(len(x), m.end() + lado)
    a = x.rfind(" ", 0, a) + 1 if a else 0
    b = (x.find(" ", b) + 1 or len(x) + 1) - 1
    return x[a:b]


_PRAXE = re.compile(r"^(?:[\W\d_]|(?:\b(?:de|do|da|dos|das|em|no|na|com|para|e|o|a|os|as|ao|pelo|menos|minim[oa]s?|quantidades?|quantitativos?|equivalentes?|correspondentes?|aproximad\w+|total|igual|superior|ou|area|volume|extensao|unidades?|servicos? (?:continu\w+ )?de|servicos?|execucao|execut(?:ad\w+|ou)|prestou|satisfatoriamente|licitante|empresa|fornecimento|prestacao|comprov\w+|atestad\w+|item|parcela|sendo|cada|que|ja|tenha|um|uma|minimamente|[ivx]+|[a-z])\b))*")
_CORTE = re.compile(r"[;.:]\s|\s[–—|-]\s|,? (?:conforme|nos termos|com caracteristicas|compativ|similar|de complexidade|em (?:um|unico|no minimo)|por meio|mediante|atraves|que (?:comprov|demonstr)|contendo|para (?:fins|comprov)|no periodo|durante|devidamente|(?:com|em|sob) (?:o )?(?:regime de )?(?:dedicacao|empreitada)|em regime|emitid|fornecid|ou \d|estruturad|equivalente|considerando)|, (?:em|com|por|no|na|sendo|o que|a ser|nao)\b|\(")


def servico(trecho: str, quanto: float, unidade: str) -> str:
    """O nome do que o número mede: "Tubo de PEAD corrugado - 750,00 m" ou "2.000 m² de pavimentação". Vazio se não dá para dizer."""
    x = " ".join(trecho.split())
    t = dobrar(x)
    if len(t) != len(x):
        x = t
    m = next((m for n, u, m in _quantias(t) if round(n, 2) == round(quanto, 2) and u == unidade), None)
    if not m:
        return ""

    def limpa(a: int, b: int) -> str:
        a += _PRAXE.match(t[a:b]).end()
        while b > a and re.search(r"(?:[\W_]|\b(?:de|do|da|dos|das|em|no|na|com|e|o|a|ou|minim[oa]s?|quantidades?|quantitativos?|total|area|volume|extensao|igual|superior|ao|menos|pelo|nao|inferior|correspondente|equivalente|sendo|para|valor|aproximad\w+|cerca))$", t[a:b]):
            b -= len(re.search(r"(?:[\W_]|\w+)$", t[a:b])[0])
        s = x[a:b].strip()
        return s if len(re.findall(r"[a-z]{4,}", dobrar(s))) >= 1 and len(s) >= 5 and not re.fullmatch(r"(?:atestad|capacidade|experiencia|licitante|contrato|minim|quantitativ|exig)\w*", dobrar(s)) else ""

    # depois do número: "2.000 m² de pavimentação asfáltica"
    if d := re.match(r"\)? ?(?:\([^)]*\) ?)?(?:de|do|da|dos|das|em|com|para) (?!no minimo|area|largura|comprimento|extensao)", t[m.end() :]):
        a = m.end() + d.end()
        c = re.compile(_CORTE.pattern + r"|, ").search(t, a)
        s = limpa(a, min(c.start() if c else len(t), a + 140))
        if s and not _NAO_E.search(dobrar(s)):
            return _curto(f"{unidade} de {s}" if unidade in ("pontos", "postos", "veículos", "equipamentos") else s)
    # antes: "Tubo de PEAD corrugado … — 750,00 m", a partir do começo do item
    pontos = lambda p: [k.end() for k in re.finditer(p, t[: m.start()])]
    a = max(pontos(r"[;•●▪]\s?") or pontos(r"[.:]\s|\)\s(?=[a-z])") or [0])
    s = limpa(a, m.start())
    if s and not _NAO_E.search(dobrar(s)):
        return _curto(s)
    # "Poda em árvores de pequeno porte, devendo ser comprovada a execução de 880 unidades": o começo do item
    c = re.search(r", |\s[–—|-]\s|\(", t[a : m.start()])
    s = limpa(a, a + c.start()) if c else ""
    return _curto(s) if s and not _NAO_E.search(dobrar(s)) else ""


def _curto(s: str, n: int = 90) -> str:
    if len(s) > 45 and (k := re.search(r" ?[,(;]", s[12:])):
        s = s[: 12 + k.start()]
    s = s if len(s) <= n else s[: s.rfind(" ", 0, n)].rstrip(" ,;-–") + "…"
    # item todo em maiúsculas vira texto corrido, mas sigla sozinha fica
    return s[0] + s[1:].lower() if s.isupper() and " " in s else s


_NAO_E = re.compile(r"^(?:o )?(?:lote|item|assim|medio|pequeno|grande)\b|\b(?:nao|necessari\w+|objeto|licitacao|licitante|contratacao|contratante|capacidade|dotad\w+|compost\w+|quantitativ\w+|devera\w*|comprov\w+|atestad\w+|previst\w+|estimad\w+|ou seja|profissiona\w+|sendo|grupo|anexo|clausula|subitem)\b|\b(?:ja|sera|seja|foi|e|ou|para|com|por|a|o)$")


def _blocos(d: Documento):
    """Cláusulas que falam de atestado e as que vêm logo abaixo, enquanto forem subitens ou lista."""
    resta, pai, pessoa, lista = 0, "", False, False
    for c in d.clausulas:
        t = dobrar(c.texto)
        if " | " in c.texto and not ASSUNTO.search(t):
            continue  # linha de planilha de itens
        if ASSUNTO.search(t) and not _FORA.search(t):
            # "técnico-profissional" fala da pessoa; o que vem embaixo também, até outro item falar da empresa
            pessoa = bool(_PESSOA.search(t)) and not re.search(r"tecnico-?\s?operacional|em nome da (?:licitante|empresa)", t)
            resta, pai = (10 if _MIN.search(t) or t.rstrip().endswith(":") else 3), c.numero or pai
            # "nas quantidades mínimas indicadas:" vale para cada item da lista que vem embaixo
            lista = bool(_MIN.search(t)) and t.rstrip().endswith(":")
            yield c, t, pessoa, True, False
        elif resta:
            resta -= 1
            n = c.numero
            if n and pai and "." in pai and not n.startswith(pai) and n.split(".")[0] == pai.split(".")[0] and n.count(".") <= pai.count("."):
                resta = 0
            elif not _FORA.search(t):
                yield c, t, pessoa or bool(_PESSOA.search(t)), False, lista and bool(_ITEM.match(t))


def exigido(docs: list[Documento]) -> dict | None:
    """Quantidade, percentual, tempo e forma que o edital cobra do atestado, cada um com a fonte."""
    out: dict = {"quantidades": [], "percentuais": [], "tempo": [], "soma": None, "conselho": None, "profissional": []}
    vistos, falou, ditas = set(), False, []
    for d in sorted((d for d in docs if d.tipo in DOCS and not d.igual_a and not d.erro), key=lambda d: DOCS.index(d.tipo)):
        for c, t, pessoa, ancora, listado in _blocos(d):
            falou |= ancora and "atestad" in t
            # o que se pede do engenheiro ou responsável técnico não se soma com o que se pede da empresa
            if pessoa and _DELE.search(t) and re.search(r"atestad|\bcat\b|\bcao\b|acervo|experiencia", t) and not re.search(r"contab|contador|indices economic|anuencia|substitui|declaracao de contratacao futura", t) and not _FORA.search(t) and len(out["profissional"]) < 4 and (m := _DELE.search(t)) and (k := "".join(re.findall("[a-z]{5,}", t))[:60]) not in vistos:
                vistos.add(k)
                out["profissional"].append({"fonte": c.citar(_janela(c, m, 230))})
            lei = _LEI.search(t)
            if len(t) < 1500 and not lei and not pessoa and (ancora and _MIN.search(t) or not ancora):
                for n, u, m in _quantias(t):
                    antes = t[max(0, m.start() - 160) : m.start()]
                    perto = listado or _MIN.search(antes) or re.search(r"contrato\W{0,3}s?\W{0,2} que comprove|comprov\w+ (?:a|de) (?:execucao|fornecimento|prestacao)", t) or not ancora and re.search(r"\d ?(?:m2|m3|m²|m³|km|kg|postos|horas|unidades|und?)\W*$", t)
                    if not perto or re.search(r"(?:cada|por|semanais|diari\w+|jornada de|prazo de|ate|r\$|total (?:estimado )?de|correspondentes? as|\d ?% ?(?:\([^)]*\) ?)?d[aeo]s?|teto de|distan\w+[^.;]{0,30}|capacidade (?:minima )?(?:para|de)) ?$", antes) or re.search(r"^ ?(?:semana|diari|mensais|uteis|por (?:dia|semana)|antes|de antecedencia|apos)", t[m.end() :]):
                        continue
                    if u == "horas" and re.search(r"prazo|antecedencia|jornada|carga horaria", antes) or n < 2 and u in ("unidades", "equipamentos", "veículos", "m", "litros", "pontos"):
                        continue
                    if re.search(r"considerando|percentual|adotad|justific", t) and any(q["quanto"] == n and q["unidade"] == u for q in out["quantidades"]):
                        continue  # a conta que explica a exigência já listada
                    # a mesma exigência em dois arquivos, com a letra trocada num deles ("mÌnima", "proporÁ„o")
                    palavras = set(re.findall("[a-z]{4,}", t))
                    torta = bool(_TROCADA.search(c.texto))
                    if x := next((x for x in ditas if x[0]["quanto"] == n and x[0]["unidade"] == u and torta != x[2] and len(palavras & x[1]) >= 0.4 * min(len(palavras), len(x[1]))), None):
                        if x[2]:  # fica o texto legível
                            x[0]["fonte"], x[2] = c.citar(_janela(c, m)), False
                        continue
                    if (k := (round(n, 2), u, (z := "".join(re.findall("[a-z]{5,}", t)))[:60], z[-25:])) not in vistos:
                        vistos.add(k)
                        out["quantidades"].append({"quanto": n, "unidade": u, "servico": servico(_janela(c, m), n, u), "fonte": c.citar(_janela(c, m))})
                        ditas.append([out["quantidades"][-1], palavras, torta])
            for m in re.finditer(r"(?P<n>\d{1,3}(?:,\d+)?) ?%", t):
                volta = t[max(0, m.start() - 200) : m.end() + 120]
                if lei or pessoa or len(t) > 1500 or not re.search(r"quantitativ|quantidade|objeto|parcela|volume|itens|item|total|estimad|numero de|postos", volta) or not _MIN.search(volta):
                    continue
                if re.search(r"subcontrat|cada (?:um )?(?:dos )?atestado|valor (?:total |estimado |global )|capital|patrimonio|garantia|desconto|consorci|\bbdi\b|valor individual|patamar", volta):
                    continue
                n = numero(m["n"])
                if 0 < n <= 100 and ("%", n) not in vistos:
                    vistos.add(("%", n))
                    out["percentuais"].append({"quanto": n, "fonte": c.citar(_janela(c, m))})
            for m in _TEMPO.finditer(t if " | " not in c.texto else ""):
                antes, depois = t[max(0, m.start() - 110) : m.start()], t[m.end() : m.end() + 90]
                if pessoa or not re.search(r"experiencia|minim|periodo|prazo|execut|prestad|atua", antes + depois) or not (re.search(r"minim|menos|superior|inferior|nao infer", antes[-60:]) or re.search(r"experiencia (?:de|minima)", antes)):
                    continue
                if re.search(r"ultimos|validade|maximo|ate \W*$|antecedencia|vigencia|garantia|prescri|\bidade|a contar|decorrid|emitid\w+ ha|guarda|impedi|sancion", antes[-60:]) or re.search(r"garantia (?:tecnica|contratual|do|dos)", t[max(0, m.start() - 260) : m.start()]) or re.search(r"validade|vigencia|d[oe] inicio", depois[:30]):
                    continue
                meses = int(m["n"]) * (12 if m["u"].startswith("ano") else 1)
                if meses and ("t", meses) not in vistos:
                    vistos.add(("t", meses))
                    out["tempo"].append({"meses": meses, "fonte": c.citar(_janela(c, m))})
            if m := _NAO_SOMA.search(t):
                out["soma"] = {"pode": False, "fonte": c.citar(_janela(c, m))}
            elif out["soma"] is None and (m := _SOMA.search(t)):
                out["soma"] = {"pode": True, "fonte": c.citar(_janela(c, m))}
            if out["conselho"] is None and (m := _CAT.search(t)) and not re.search(r"certidao (?:de )?registro (?:de )?pessoa juridica", t):
                out["conselho"] = {"fonte": c.citar(_janela(c, m))}
    if not falou and not any(out[k] for k in ("quantidades", "percentuais", "tempo")):
        return None
    for k in ("quantidades", "percentuais", "tempo"):
        out[k] = out[k][:12]
    return out


# --- o atestado da empresa
_DATA = r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})"
_MESES = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
_EXTENSO = re.compile(r"(\d{1,2})(?:º|o)? de (" + "|".join(_MESES) + r") de (\d{4})")
_PERIODO = re.compile(r"(?:periodo|vigencia|execucao|inicio|prazo|desde|de) ?(?:de execucao|dos servicos|do contrato|contratual)?[ :]{0,3}(?:de |em )?" + _DATA + r"[^\d]{1,40}" + _DATA)
_CNPJ = re.compile(r"\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}")
_OBJETO = re.compile(r"(?:objeto(?: do contrato| contratado)?|descricao dos servicos) ?[:\-] ?|(?:prestou|presta|vem prestando|executou|executa|vem executando|forneceu|fornece|vem fornecendo|realizou|realiza)(?:,? (?:a|para) (?:est[ea]|nos[a-z]*|ess[ea])(?: [a-z]+){0,2}?(?=,| [oa]?s? ?(?:servico|fornec|obra|execuc|locac|os |as |o |a )),?)?(?: satisfatoriamente| a contento|,? de forma satisfatoria)?,? ?")
_ORGAO = re.compile(r"\b((?:prefeitura|municipio|secretaria|camara|tribunal|universidade|instituto|fundacao|ministerio|governo|departamento|companhia|empresa|conselho|hospital|servico|agencia|banco|fundo|consorcio|autarquia|estado)\b[^,;:\n]{3,110})")


_N_CAT = re.compile(r"(?:certidao de acervo tecnico|\bcat)(?: com registro de atestado)?[^\d.;]{0,30}(?P<n>\d[\d./-]{3,20})")
_PROF = re.compile(r"(?:responsave(?:l|is) tecnicos?(?: d[ao] (?:obra|servicos?|empresa|execucao))?|profissional)(?: ?[:\-]| foi| e|,)? (?:o |a )?(?:sr\.?a? |eng(?:enheir[oa])?\.?(?: (?:civil|eletricista|mecanic[oa]|ambiental|agronom[oa]|sanitarista))? |arquitet[oa](?: e urbanista)? )*(?P<n>[a-z]{2,}(?: (?:d[aeo]s? |e )?[a-z]{2,}){1,5}?)(?= ?(?:[,.;:(\-–]|crea|cau|rnp|cpf|registro|titulo|$))")


def _data(d: str, m: str, a: str) -> date | None:
    try:
        return date(int(a), int(m), int(d))
    except ValueError:
        return None


def ler(texto: str, cnpj: str = "") -> dict:
    """Rascunho de um atestado: quem emitiu, objeto, período e quantidades. Quem confirma é a pessoa."""
    x = " ".join(texto.split())
    t = dobrar(x)
    avisos: list[str] = []
    if not re.search(r"atest|declara|certific", t):
        avisos.append("não parece um atestado")
    raizes = {re.sub(r"\D", "", m)[:8] for m in _CNPJ.findall(x)}
    if cnpj and raizes and cnpj[:8] not in raizes:
        avisos.append("CNPJ desta empresa não localizado no arquivo")
    corte = lambda a, b: x[a:b].strip(" .,;:-") if len(x) == len(t) else t[a:b].strip(" .,;:-")
    # quem atesta costuma vir antes do verbo; a contratada, depois
    verbo = re.search(r"\batest|\bdeclar\w*|\bcertific", t)
    antes = [m for m in _ORGAO.finditer(t, 0, (verbo.start() if verbo else 0) + 260) if not re.search(r"que a (?:empresa|firma) ?$|a empresa ?$", t[max(0, m.start() - 14) : m.start()]) and not m[1].startswith("empresa")]
    orgao = ""
    if antes:
        # o cabeçalho vem todo junto: o nome acaba onde começa o setor, o título ou o endereço
        a, b = antes[0].span(1)
        if m := re.search(r" (?:secretaria|departamento|diretoria|pro-?reitoria|coordenadoria|atestado|atestamos|declarac|declaramos|certid|certific|cnpj|inscrit|rua|av\.|avenida|praca)", t[a + 8 : b]):
            b = a + 8 + m.start()
        orgao = corte(a, b)[:160]
    objeto = ""
    if m := next((m for m in _OBJETO.finditer(t) if len(t) - m.end() > 15), None):
        fim = re.search(r"[.;](?= |$)|,? (?:no periodo|conforme contrato|com inicio|inscrit|desde \d|de \d\d?[/.]\d\d?[/.]\d{4})|(?:periodo|vigencia|valor|contrato n)", t[m.end() + 20 :])
        objeto = corte(m.end(), m.end() + 20 + (fim.start() if fim else 400))[:500]
    ini = fim_ = None
    if m := _PERIODO.search(t):
        ini, fim_ = _data(*m.groups()[:3]), _data(*m.groups()[3:])
    else:
        ds = [_data(m[1], str(_MESES.index(m[2]) + 1), m[3]) for m in _EXTENSO.finditer(t)]
        if len(ds) >= 2 and re.search(r"periodo|inicio|vigencia", t):
            ini, fim_ = ds[0], ds[1]
    if ini and fim_ and ini > fim_:
        ini = fim_ = None
    if not ini:
        avisos.append("período não localizado: digite")
    quant, vistos = [], set()
    for n, u, m in _quantias(t):
        if u == "horas" and re.search(r"(?:semanais|diarias|jornada|escala)", t[max(0, m.start() - 25) : m.end() + 14]) or re.search(r"(?:lei|art\.?|n[ºo°]\.?) ?$", t[max(0, m.start() - 6) : m.start()]) or (n, u) in vistos:
            continue
        if u == "m" and re.match(r"[^a-z]{0,4}(?:de )?area", t[m.end() :]):
            u = "m²"  # o expoente some em página digitalizada
        vistos.add((n, u))
        quant.append({"quanto": n, "unidade": u, "trecho": x[max(0, m.start() - 50) : m.end() + 20]})
    if not quant:
        avisos.append("quantidades não localizadas: digite as que o atestado traz")
    prof = ""
    if m := _PROF.search(t):
        prof = corte(*m.span("n"))
        prof = prof if len(prof.split()) >= 2 else ""
    cat = m["n"].strip(" .-/") if (m := _N_CAT.search(t)) else ""
    return {"cat": cat, "profissional": prof.title() if prof.isupper() or prof.islower() else prof, "orgao": orgao, "objeto": objeto, "inicio": ini and ini.isoformat(), "fim": fim_ and fim_.isoformat(), "quantidades": quant[:20], "conselho": bool(_CAT.search(t)), "avisos": avisos}


def ler_arquivo(docs: list[Documento], cnpj: str = "") -> dict:
    r = ler("\n".join(c.texto for d in docs for c in d.clausulas), cnpj)
    if any(c.ocr for d in docs for c in d.clausulas):
        r["avisos"].append("lido de imagem: confira os números")
    return r


# --- o que tem a ver com o quê
def meses_cobertos(periodos: list[tuple[date, date]]) -> int:
    """Meses de experiência, sem contar duas vezes o tempo em que dois contratos correram juntos."""
    total, ate = 0, None
    for i, f in sorted(periodos):
        i = max(i, ate + timedelta(1)) if ate else i
        if f >= i:
            total += (f - i).days + 1
            ate = f
    return round(total / 30.4375)


PARECE, TALVEZ = 0.4, 0.28
RARA = 5.5  # peso de palavra que está em menos de 0,4% dos contratos, como "portaria"


def cruzar(exige: dict | None, objeto: str, meus: list[dict], hoje: date, peso=lambda k: 1.0, pede: list[str] = ()) -> dict:
    """Para uma licitação: os atestados do mesmo assunto, do mais parecido ao menos, e a conta do que o edital cobra."""
    # só o nome do serviço cobrado, sem o resto da frase do edital; uma palavra comum sozinha não basta
    nomes_ = [q["servico"] for q in (exige or {}).get("quantidades") or [] if q.get("servico") and (len(r := raizes(q["servico"])) > 1 or any(peso(k) >= RARA for k in r))]
    pede = [*pede, *nomes_]
    lista = []
    for a in meus:
        nota, comum = max((parecenca(x, a["objeto"], peso) for x in (objeto, *pede)), key=lambda x: x[0])
        # o assunto do atestado aparece no edital, mas perdido entre muitas outras palavras: vale mostrar como dúvida
        if nota < TALVEZ and (k := next((k for k in list(raizes(a["objeto"]))[:2] if peso(k) >= RARA and any(k in raizes(x) for x in (objeto, *pede))), None)):
            nota, comum = TALVEZ, [raizes(a["objeto"])[k]]
        if nota >= TALVEZ:
            lista.append({"id": a["id"], "nota": round(nota, 2), "nivel": "parece" if nota >= PARECE else "talvez", "comum": comum[:6]})
    lista.sort(key=lambda x: -x["nota"])
    usa = [a for a in meus if any(x["id"] == a["id"] and x["nivel"] == "parece" for x in lista)]
    contas = []
    e = exige or {}
    soma = not (e.get("soma") and e["soma"]["pode"] is False)
    for q in e.get("quantidades") or []:
        vs = [sum(z["quanto"] for z in a["quantidades"] if z["unidade"] == q["unidade"]) for a in usa]
        tem = (sum(vs) if soma else max(vs, default=0)) if vs else 0
        de = [{"id": a["id"], "quanto": round(n, 2)} for a, n in zip(usa, vs) if n]  # quais atestados entraram na conta
        nome = q["servico"] if "servico" in q else servico(q["fonte"]["trecho"], q["quanto"], q["unidade"])  # relatório antigo não traz
        contas.append({"tipo": "quantidade", "pede": q["quanto"], "unidade": q["unidade"], "servico": nome, "tem": round(tem, 2), "maior": round(max(vs, default=0), 2), "de": de, "situacao": "sem_dado" if not tem else "alcanca" if tem >= q["quanto"] else "falta", "fonte": q["fonte"]})
    for q in e.get("tempo") or []:
        ps = [(date.fromisoformat(a["inicio"]), min(date.fromisoformat(a["fim"]), hoje)) for a in usa if a.get("inicio") and a.get("fim")]
        tem = meses_cobertos(ps) if soma else max((meses_cobertos([p]) for p in ps), default=0)
        contas.append({"tipo": "tempo", "pede": q["meses"], "unidade": "meses", "tem": tem, "de": [{"id": a["id"], "quanto": meses_cobertos([(date.fromisoformat(a["inicio"]), min(date.fromisoformat(a["fim"]), hoje))])} for a in usa if a.get("inicio") and a.get("fim")], "situacao": "sem_dado" if not tem else "alcanca" if tem >= q["meses"] else "falta", "fonte": q["fonte"]})
    contas += [{"tipo": "percentual", "pede": q["quanto"], "unidade": "%", "tem": None, "situacao": "leia", "fonte": q["fonte"]} for q in e.get("percentuais") or []]
    # o que se pede do responsável técnico: atestado do assunto com CAT, e de quem ela é
    prof = None
    if e.get("profissional"):
        com = [{"id": a["id"], "nome": a.get("profissional") or "", "cat": a.get("cat") or ""} for a in usa if a.get("conselho") or a.get("cat")]
        prof = {"fontes": [x["fonte"] for x in e["profissional"]], "de": com, "situacao": "sem_dado" if not com else "alcanca" if any(x["nome"] for x in com) else "sem_nome"}
    return {"profissional": prof, "lista": lista, "contas": contas, "soma": e.get("soma"), "conselho": e.get("conselho"), "sem_registro": bool(e.get("conselho")) and bool(usa) and not any(a.get("conselho") or a.get("cat") for a in usa)}


def do_relatorio(rel: dict, nome: str, meus: list[dict], hoje: date, peso=lambda k: 1.0) -> dict:
    """`cruzar` a partir do relatório pronto de uma licitação."""
    pede = [q["fonte"]["trecho"] for q in (rel.get("atestado") or {}).get("quantidades", [])]
    do_que = (rel.get("contratacao") or {}).get("objeto") or rel.get("objeto") or nome
    return cruzar(rel.get("atestado"), do_que, meus, hoje, peso, pede)
