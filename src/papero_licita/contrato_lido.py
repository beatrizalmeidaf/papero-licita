"""Lê o contrato assinado e mostra onde ele trata do que a empresa precisa acompanhar.

Mostra o trecho e a página. Só afirma um dado curto (índice de reajuste, percentual da garantia, prazo de
pagamento) quando todos os trechos do assunto dizem o mesmo; se divergem, a pessoa lê."""

from __future__ import annotations

import re
from datetime import date, timedelta

from .modelo import Clausula, Documento, dobrar
from .reajuste import mais_meses

TEMAS = {k: (g, nome, re.compile(p), re.compile(m)) for k, (g, nome, p, m) in {
    "vigencia": ("Prazo", "Vigência e prorrogação", r"\bvigencia\b[^.;]{0,160}(contrat|meses|dias|ano|prorrog|inici|ate)|prazo (de|da) (vigencia|execucao)|prorrog(ad[oa]|acao|avel)", r"\d+ ?(\([^)]+\) ?)?(meses|dias|anos?)|prorrog"),
    "reajuste": ("Dinheiro", "Reajuste e repactuação", r"\b(ir)?reajust(e|es|ad\w+|ament\w+|ave\w+)\b|repactua\w+|data[- ]base", r"\bipca|\binpc|\bigp|\bincc|\bicti|indice|data do orcamento|orcamento estimado|um ano|12 \(doze\)|convencao"),
    "pagamento": ("Dinheiro", "Pagamento", r"pagamentos?[^.;]{0,120}(sera|serao|dias|prazo|mediante|devera)|prazo (de|para) (o )?pagamento", r"\d+ ?(\([^)]+\) ?)?dias"),
    "atraso": ("Dinheiro", "Se o órgão atrasar o pagamento", r"(atraso|mora)[^.;]{0,120}(pagamento|contratante|administracao)[^.;]{0,200}(corre|juros|atualiz|indice|encargos)|(atualizacao|correcao) (monetaria|financeira)[^.;]{0,160}(atraso|pagamento)|atraso superior a 2", r"%|indice|\bipca|juros|2 \(dois\) meses"),
    "garantia": ("Dinheiro", "Garantia do contrato", r"garantia (de|da) execucao|garantia contratual|garantia (do contrato|da contratacao)|seguro-garantia|(nao havera|dispensad\w+|sem) (a )?(exigencia de )?garantia", r"%|por cento|nao (havera|sera)|dispens"),
    "aditivo": ("Prazo", "Acréscimos e supressões", r"(acrescimos?|supress(ao|oes))[^.;]{0,160}(%|por cento|limite|quantitativ)", r"25|vinte e cinco|%"),
    "multa": ("Risco", "Multas", r"\bmultas?\b[^.;]{0,160}(%|por cento)", r"%|dia de atraso"),
    "extincao": ("Risco", "Quando o contrato pode acabar antes", r"(extincao|rescisao|extinto|rescindid\w+)[^.;]{0,160}(contrat|podera|motiv|sera|hipotes)", r"podera|sera|dias"),
    "recebimento": ("Execução", "Recebimento e medição", r"recebimento (provisorio|definitivo)|recebid[oa]s? (provisoria|definitiva)|medic(ao|oes)", r"\d+ ?(\([^)]+\) ?)?dias"),
    "fiscal": ("Execução", "Quem fiscaliza", r"(fiscal|gestor)(es)? (d[oe] |tecnico |administrativo )?contrato|fiscalizacao[^.;]{0,80}(sera|exercida|servidor)", r"servidor|matricula|designad"),
    "documentos": ("Execução", "O que manter em dia", r"(manter|manutencao)[^.;]{0,120}(habilitacao|regularidade)|(regularidade fiscal|certidoes?)[^.;]{0,160}(pagamento|vigencia|durante)", r"manter|pagamento"),
    "subcontratar": ("Execução", "Subcontratação", r"subcontrat\w+", r"vedad|permit|admit|nao (sera|e)"),
}.items()}  # fmt: skip
INDICES = {"IPCA-E": r"\bipca-?e\b", "IPCA": r"\bipca\b(?!-?e\b)", "INPC": r"\binpc\b", "IGP-M": r"\bigp-?m\b", "IGP-DI": r"\bigp-?di\b", "INCC-DI": r"\bincc ?[-/]? ?di\b", "INCC-M": r"\bincc ?[-/]? ?m\b", "INCC": r"\bincc\b(?! ?[-/]? ?(?:di|m)\b)", "ICTI": r"\bicti\b", "SINAPI": r"\bsinapi\b"}  # fmt: skip
_INDICE = {k: re.compile(p) for k, p in INDICES.items()}
_PCT = re.compile(r"(\d{1,2}(?:,\d+)?) ?%")
_PAGA = re.compile(r"pagamentos?[^.;]{0,110}?(?:efetuad|realizad|feit|prazo)[^.;]{0,90}?(?:em ate|no prazo|ate o?|maximo de|sera de|prazo de)[^.;\d]{0,30}(\d{1,3}) ?(?:\([^)]+\) ?)?dias?( uteis| corridos)?")
_BASE = re.compile(r"(?:orcamento(?: estimado| estimativo| de referencia)?|data-? ?base)[^.;\d]{0,60}(\d{1,2})o?(?:[/.](\d{1,2})[/.]| de ([a-z]{4,9}) de )(\d{4})")
_BASE_ANTES = re.compile(r"(?:contad\w+|partir|contar)[^.;\d]{0,40}?(\d{1,2})o?(?:[/.](\d{1,2})[/.]| de ([a-z]{4,9}) de )(\d{4}),? ?\(?(?:que e a |a )?data (?:d[oe] |da elaboracao do )?orcamento")  # "um ano contado de 18/03/2025, data do orçamento"
_MES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
# trecho melhor para mostrar primeiro, e o que costuma ser só título ou caso particular
SOBE = {"vigencia": r"(vigencia|prazo)[^.;]{0,80}(e|sera|tera|de)[^.;]{0,30}\d+ ?(\([^)]+\) ?)?(meses|dias|anos?)", "reajuste": r"orcamento|fixos e irreajustaveis|\bipca|\binpc|\bigp|\bincc|\bicti", "pagamento": _PAGA.pattern, "garantia": r"\d ?%|nao havera"}  # fmt: skip
_SOBE = {k: re.compile(p) for k, p in SOBE.items()}
_DESCE = re.compile(r"subsequentes|automaticamente prorrogad|encontram-se|definid[oa]s? no termo|reposicao|vantajosidade|salarios?\b|decimo terceiro|empregados alocados|facultada a defesa")


def _nota(k: str, c: Clausula, t: str, m: re.Match, melhor: re.Pattern, assinado: bool) -> float:
    n = 3.0 * bool(melhor.search(t)) + 2.0 * (m.start() < 80) + 1.0 * (60 <= len(t) <= 900) + 3.0 * bool(k in _SOBE and _SOBE[k].search(t))
    n += 1.0 * bool(re.search(r"\b(sera|serao|devera|podera|fica|vedad|nao)\b", t)) + 3.0 * assinado - 2.0 * bool(_DESCE.search(t))
    n -= 6.0 * (len(t) < 110 and (c.texto.isupper() or bool(re.match(r"[\d. ]*clausula|[\d. ]+[a-z ]+$", t))))  # título
    return n - 3.0 * (len(t) < 40) - 2.0 * (not c.confiavel) - 3.0 * bool(re.search(r"\.{5}|…{2}|_{4}", t)) - 1.0 * (len(t) > 1800)


def _dado(k: str, trechos: list[str]) -> str:
    if k == "reajuste":
        falas = [t for t in trechos if re.search(r"reajust|repactu", t) and not re.search(r"atraso|moratori", t)]
        v = {n for t in falas for n, p in _INDICE.items() if p.search(t)}
        return v.pop() if len(v) == 1 else ""
    if k == "garantia":
        if any(re.search(r"\[ ?ou\b|\[ou:|percentual de x ?%", t) for t in trechos):
            return ""  # modelo com as duas opções, sem escolha
        if any(re.search(r"nao (havera|sera exigid[ao]|se exig\w+|sera necessaria)( a)?( (exigencia|prestacao|apresentacao) d[ea])*( prestacao de)? garantia (contratual|da contratacao|d[ea] execucao|do contrato)", t) for t in trechos):
            return "" if any(re.search(r"garantia[^.;]{0,120}\d ?%", t) for t in trechos) else "não exigida"
        v = {m[1] for t in trechos for m in _PCT.finditer(t) if re.search(r"garantia (de execucao|contratual|da contratacao|do contrato|de)[^;]{0,220}$", t[: m.start()]) and "multa" not in t[: m.end()]}
        return v.pop() + "%" if len(v) == 1 else ""
    if k == "pagamento":
        v = {(int(m[1]), m[2] or "") for t in trechos if not re.search(r"garantia|reposicao|nao realize|suspens|decimo terceiro|salario", t) for m in _PAGA.finditer(t)}
        if len(v) == 1:
            n, q = v.pop()
            return f"{n} dias{q.replace('uteis', 'úteis')}"
    return ""


def data_base(trechos: list[str]) -> str:
    """A data do orçamento, de onde a lei conta o ano do reajuste. Vazio se não há ou se há mais de uma."""
    v = set()
    for t in trechos:
        if not re.search(r"reajust|irreajust|repactu|interregno", t):
            continue
        for m in (*_BASE.finditer(t), *_BASE_ANTES.finditer(t)):
            try:
                v.add(date(int(m[4]), int(m[2]) if m[2] else _MES.index(m[3]) + 1, int(m[1])))
            except ValueError:
                return ""
    return v.pop().isoformat() if len(v) == 1 else ""


def ler(docs: list[Documento]) -> list[dict]:
    achados: dict[str, list] = {}
    bases: list[str] = []
    for d in docs:
        if d.igual_a or d.erro:
            continue
        assinado = bool(re.search(r"contrat", dobrar(d.nome)) or re.search(r"contratante[^$]{0,600}contratad", dobrar(" ".join(c.texto for c in d.clausulas[:25]))))
        for i, c in enumerate(d.clausulas):
            t = dobrar(c.texto)
            if assinado and c.confiavel:  # "...data do orçamento estimado," numa linha e "em 24/08/2025" na outra
                bases.append(t if re.search(r"[.;:] ?$", t) or i + 1 == len(d.clausulas) else t + " " + dobrar(d.clausulas[i + 1].texto)[:120])
            if len(t) < 25:
                continue
            for k, (_, _, p, melhor) in TEMAS.items():
                if m := p.search(t):
                    achados.setdefault(k, []).append((_nota(k, c, t, m, melhor, assinado), t, c, assinado))
    out = []
    for k, (g, nome, _, _) in TEMAS.items():
        vistos: dict[str, Clausula] = {}
        for _, t, c, _ in sorted(achados.get(k, []), key=lambda x: -x[0]):
            vistos.setdefault(t[:120], c)
        if vistos:
            fs = list(vistos.values())[:3]
            # o dado curto sai só do contrato: edital e proposta anexos podem dizer outra coisa
            certos = [t for _, t, c, a in achados[k] if a and c.confiavel]
            x = {"data_base": data_base(bases)} if k == "reajuste" else {}
            out.append({"assunto": k, "grupo": g, "nome": nome, "dado": _dado(k, certos), **x, "fontes": [c.citar() for c in fs], "total": len(vistos)})
    return out


_NUMERO = re.compile(r"\bcontrato\b(?:(?!\blei\b|processo|pregao|dispensa|inexig|concorrencia|\bata\b|\bart)[^;]){0,90}?\bn(?:o|º|°|\.|um\w*)*\.? ?:? ?(?P<v>\d{1,6} ?[./-] ?(?:\d{1,4} ?[./-] ?)?(?:20\d\d|\d\d)\b)(?! ?[./-] ?\d)")
_ORG = re.compile(r"\b(?P<v>(?:municipio|prefeitura|camara|secretaria|fundo|fundacao|universidade|instituto|tribunal|ministerio|uniao(?! estavel)|estado d|governo|departamento|companhia|empresa brasileira|conselho|hospital|servico (?:autonomo|social|nacional|municipal)|agencia|banco|consorcio|autarquia|superintendencia|assembleia|defensoria|procuradoria|policia|comando|base|centro|caixa|sociedade de economia)[^,;:|]{2,110}?)(?= ?[,(–-] |,? (?:pessoa juridica|inscrit|com sede|cnpj|entidade|orgao|por intermedio|por meio|neste ato|sediad|situad|autarquia|e a empresa|estado de))")
_OBJ = re.compile(r"(?:(?:constitui|e)(?:-se)? )?(?:o )?objeto (?:d(?:o|a|este|esta) )?(?:presente )?(?:contrat\w+|instrumento|termo|licitacao|ajuste)?(?: (?:contratual|de contrato))?[^.;:]{0,25}?(?: e(?:,)? | sera | consiste (?:em|n[ao]) |: ?| compreende )(?:(?:a|o|as|os) )?(?P<v>[^;]{25,1500}?)(?=\.(?: |$)|;|, (?:conforme|nos termos|de acordo|nas condicoes|que sera)|,? (?:conforme|nas condicoes) (?:o |as |a |os )?(?:especific|condic|edital|termo|anexo|descri))")
_OBJ2 = re.compile(r"(?:tem (?:por|como) objeto|constitui(?:-se)?(?: como)? objeto d\w+ (?:presente |deste |desta )?(?:contrat\w+|licitacao|instrumento)|clausula primeira ?[-–—:.]* ?d?o? ?objeto(?: ?:|(?: da contratacao)? ?1\.1\.?[ -]*)) ?(?:(?:a|o|as|os) )?(?P<v>(?!(?:[\d.: -]|(?:o|a|e) |constitui(?:-se)? )*(?:objeto|presente|constitui|tem))[^;]{25,1500}?)(?=\.(?: |$)|;|:|, (?:conforme|nos termos|de acordo|nas condicoes))")
_FAZ = re.compile(r"\b(?:contrata(?:cao|r)|credencia|prest|fornec|aquisi|execu|loca[cç]|servic|registro|constru|reform|elabora|manuten|conce|permiss|implant|desenvolv|obra)")
_VALOR = re.compile(r"(?P<q>valor|preco|importancia|quantia)(?P<meio>[^;]{0,170}?)r\$ ?(?P<v>\d{1,3}(?:\.\d{3})*,\d\d)(?!\d)")
_DIA = r"(?:(\d{1,2})(?:º|o|°)? ?[/.-] ?(\d{1,2}) ?[/.-] ?(\d{4})|(\d{1,2})(?:º|o|°)? de (" + "|".join(_MES) + r") de (\d{4}))"
_DE_ATE = re.compile(r"(?:vigencia|vigorara|vigente|prazo)[^;]{0,220}?" + _DIA + r"[^\d;]{1,60}?" + _DIA)
_EXTENSO = {"seis": 6, "doze": 12, "dezoito": 18, "vinte e quatro": 24, "trinta": 30, "trinta e seis": 36, "quarenta e oito": 48, "sessenta": 60}
_DURA = re.compile(r"(?:vigencia|vigorara|prazo (?:contratual|de duracao)|contrato tera duracao)(?:(?!vigencia)[^;]){0,150}?\b(?P<n>\d{1,3}|" + "|".join(sorted(_EXTENSO, key=len, reverse=True)) + r") ?(?:\([^)]*\) ?)?(?P<u>meses|mes|anos?|dias)\b")
_LOCAL = re.compile(r"(?:(?P<uf>[a-z]{3,} ?[-/(,] ?[a-z]{2}\)?)|[a-z]{4,}),? ?[-–,]? ?(?:em |aos |data ?:? ?)?" + _DIA)
_OUTRA = re.compile(r"\blei|decreto|portaria|instrucao|resolucao|normativa|conjunta|abertura|processo|\bata\b|vigencia|vigorara|diario oficial|publicad|feira|contar|contados|\bate\b|\bde$")


def _data_de(g: tuple) -> date | None:
    try:
        return date(int(g[2]), int(g[1]), int(g[0])) if g[0] else date(int(g[5]), _MES.index(g[4]) + 1, int(g[3]))
    except (ValueError, TypeError):
        return None


def ficha(docs: list[Documento]) -> dict:
    """Rascunho do cadastro de um contrato que não está no PNCP: a pessoa confere cada campo. `onde` diz a página de cada um."""
    cs = [c for d in docs if not d.igual_a and not d.erro for c in d.clausulas if len(c.texto) > 1]
    x, onde_, t = "", [], ""
    for c in cs:  # o texto corrido, com a posição de cada cláusula: a frase costuma quebrar entre elas
        y = " ".join(c.texto.split())
        z = dobrar(y)
        onde_.append((len(x), c))
        x, t = x + (y if len(y) == len(z) else z) + " ", t + z + " "
    pagina = lambda p: next((c.pagina for a, c in reversed(onde_) if a <= p), None)
    out: dict = {k: None for k in ("orgao", "numero", "objeto", "valor", "assinatura", "inicio", "fim", "meses")}
    onde: dict = {}

    def poe(k: str, v, p: int) -> None:
        out[k], onde[k] = v, pagina(p)

    cabeca = t[:9000]
    if m := _NUMERO.search(cabeca):
        poe("numero", re.sub(r"\s", "", m["v"]), m.start())
    # o órgão é o último nome de instituição antes da palavra contratante, perto do CNPJ
    fim_ = next((m.start() for m in re.finditer(r"\bcontratante\b", cabeca) if m.start() > 150), 4000)
    # "CONTRATANTE: Empresa Brasileira ..." traz o nome depois da palavra
    longe = 400 if re.match(r"contratante ?:", cabeca[fim_ : fim_ + 14]) else 60
    ms = [m for m in _ORG.finditer(cabeca, 0, fim_ + longe) if re.search(r"cnpj|pessoa juridica|inscrit", cabeca[m.end() : m.end() + 260])]
    ms = [m for m in ms if len(m["v"].split()) > 1 and not re.search(r"outro lado|\btermo\b|procuradoria juridica|\b(?:de|do|da|o|e)$", m["v"])]
    if not ms and (m := re.search(r"(?:celebram|fazem)(?: entre si)?,? ?(?:de um lado,? )?(?:o|a|os|as) ", cabeca)):  # sem CNPJ perto: "que entre si celebram o Município de ..."
        ms = [m for m in [_ORG.match(cabeca, m.end())] if m and len(m["v"].split()) > 1]
    if ms:  # quem assina é o município ou o estado; a secretaria aparece antes só como setor
        m = next((m for m in ms if re.match(r"municipio|prefeitura|uniao|camara|fundo|consorcio|instituto", m["v"])), ms[0])
        nome = re.split(r"\. | contrato\b" + (r"| e " if re.match(r"municipio|prefeitura|camara", m["v"]) else r"| e (?:a|o) (?=.*\b(?:ltda|s\W?a|eireli|me|epp)\b)"), x[slice(*m.span("v"))], flags=re.I)[0]
        poe("orgao", re.sub(r"(?: (?:n[oa]|em|d[eoa]))+$", "", nome.strip(" .–-")) if " " in nome else None, m.start())
    # a palavra objeto volta em outras cláusulas: vale a que diz o que se contrata, no começo do contrato
    objs = sorted((m for r in (_OBJ, _OBJ2) for m in r.finditer(t[:20000]) if (f := _FAZ.search(m["v"])) and f.start() < 45), key=lambda m: m.start())
    if m := next(iter(objs), None):
        poe("objeto", x[slice(*m.span("v"))].strip(" :-–")[:500], m.start())
    notas = []
    for m in _VALOR.finditer(t):
        # a frase começa no último "valor total": antes dela pode vir o título ou outro preço
        meio = max((m["meio"][q.end() :] for q in re.finditer(r"\b(?:valor|preco)(?= (?:total|global))", m["meio"])), key=lambda y: -len(y), default=m["meio"])
        antes, n = t[max(0, m.start() - 60) : m.start()], float(m["v"].replace(".", "").replace(",", "."))
        nota = 3 * bool(re.search(r"\b(?:total|global)", meio[:60])) + 2 * bool(re.search(r"contrat", meio)) + bool(re.search(r"\b(?:e|sera|perfaz\w*|importa\w*)\b", meio)) - 3 * bool(re.search(r"unitari|mensal|\bitem\b|lote|multa|garantia|limite|ate o valor|hora|inferior|superior|empenho|estimad\w+ da multa", meio + antes))
        nota += bool(re.match(r" (?:total|global) d\w+ (?:presente )?(?:contrat|avenca)", meio)) + bool(re.fullmatch(r"(?: total| global)+(?: do contrato| contratado)? ?: ?", meio))
        notas.append((nota, -m.start(), n, m.start()))
    # entre os que dizem ser o total, o maior: parcela e preço unitário vêm com as mesmas palavras
    if notas and (alto := max(n[0] for n in notas)) >= 3:
        melhor = max((n for n in notas if n[0] >= max(3, alto - 1)), key=lambda n: n[2])
        poe("valor", melhor[2], melhor[3])
    avisos = []
    # "Cidade/UF, 12 de maio de 2026": a última do tipo, de preferência com a sigla do estado
    datas = [(bool(m["uf"]), m.start(), d) for m in _LOCAL.finditer(t) if (d := _data_de(m.groups()[1:])) and 2015 <= d.year <= 2100 and not _OUTRA.search(re.split(r"[.;] ", t[max(0, m.start() - 45) : m.start()])[-1] + m[0][:12])]
    if datas:
        poe("assinatura", *max(datas)[:0:-1])
        avisos.append("a data da assinatura é a escrita no texto: se foi assinado por meio eletrônico, vale a da última assinatura")
    for m in _DE_ATE.finditer(t):
        a, b = _data_de(m.groups()[:6]), _data_de(m.groups()[6:])
        if a and b and 25 <= (b - a).days <= 3700:
            poe("inicio", a, m.start())
            poe("fim", b, m.start())
            break
    if not out["fim"] and (m := next((m for m in _DURA.finditer(t) if not re.search(r"garantia|proposta|prorrog|ate o limite|entrega|periodo adicional|apolice|seguro|fianca|acrescid|antecedencia", m[0]) and not re.search(r"apolice|seguro|fianca", t[max(0, m.start() - 50) : m.start()]) and not (m["u"] == "dias" and "execucao" in m[0])), None)):
        n = int(_EXTENSO.get(m["n"], m["n"]))
        # "12 meses, contados de 27 de junho de 2025"
        d = re.match(r"[^;]{0,60}?(?:d[eo]|desde|em)(?: o)?(?: dia)? " + _DIA, t[m.end() : m.end() + 110])
        out["meses"] = None if m["u"] == "dias" else n * (12 if m["u"].startswith("ano") else 1)
        # "contados da ordem de serviço" ou "da publicação": a assinatura não serve de início
        outro = re.match(r"[^;.]{0,90}?\b(ordem de (?:inicio|servicos?|execucao)|publicacao)\b", t[m.end() : m.end() + 130])
        if not d and outro:
            avisos.append(f"o contrato diz {n} {'mês' if m['u'] == 'mes' else m['u']} de vigência, contados da {outro[1].replace('inicio', 'início').replace('servico', 'serviço').replace('execucao', 'execução').replace('publicacao', 'publicação')}: preencha as datas")
        elif a := (d and _data_de(d.groups())) or out["assinatura"]:
            poe("inicio", a, m.start())
            poe("fim", a + timedelta(n) if m["u"] == "dias" else mais_meses(a, n * (12 if m["u"].startswith("ano") else 1)), m.start())
            if not d:
                avisos.append(f"o contrato diz {n} {'mês' if m['u'] == 'mes' else m['u']} de vigência; contamos da data da assinatura, confira se é de outra")
        else:
            avisos.append(f"o contrato diz {n} {m['u']} de vigência, mas a data de início não foi localizada")
    if re.search(r"termo aditivo|apostilamento|rerratificacao|re-?ratificacao", t[:350]):
        avisos.append("o arquivo parece ser um aditivo ou apostilamento; para cadastrar, envie o contrato original")
    if len(re.findall(r"\bcontratad[ao] ?:", t)) >= 3 and len(re.findall(r"\bobjeto ?:", t)) >= 3:
        avisos.append("o arquivo parece uma página de diário oficial, com vários contratos: os dados podem ser de outro")
    if len(re.findall(r"\bclausula", t)) < 2 and re.search(r"\bparecer\b|\bdespacho\b|nota tecnica", t[:2500]):
        avisos.append("o arquivo parece ser um parecer ou despacho, e não o contrato assinado")
    if out["valor"] and out["valor"] < 1000:
        avisos.append("o valor parece baixo para o contrato todo: confira")
    falta = [n for k, n in (("orgao", "órgão"), ("valor", "valor"), ("inicio", "início"), ("fim", "fim da vigência")) if not out[k]]
    if falta:
        avisos.append(f"não localizado no arquivo: {', '.join(falta)}")
    if any(c.ocr for c in cs):
        avisos.append("lido de imagem: confira os números")
    return {**{k: v.isoformat() if isinstance(v, date) else v for k, v in out.items()}, "onde": onde, "avisos": avisos}


def montar(docs: list[Documento], meta: dict | None = None) -> dict:
    """O mesmo formato do relatório do edital, com só o que faz sentido num contrato assinado."""
    ruins = [{"documento": d.nome, "pagina": p or None, "motivo": m} for d in docs for p, m in sorted(d.inseguras.items())]
    ruins += [{"documento": d.nome, "pagina": None, "motivo": d.erro} for d in docs if d.erro]
    return {
        "contrato": True, "ficha": ficha(docs), "aviso": "Este resumo mostra onde o contrato trata de cada assunto. Leia o trecho antes de decidir. Aditivo que não foi publicado no PNCP não aparece aqui.",
        "contratacao": meta or {}, "fatos": {}, "regras": ler(docs), "nao_lido_com_seguranca": ruins,
        "documentos": [{"nome": d.nome, "tipo": d.tipo, "paginas": d.paginas, "clausulas": len(d.clausulas), "erro": d.erro, "igual_a": d.igual_a, "versao_antiga": False} for d in docs],
        "contradicoes": [], "anexos_nao_encontrados": [], "campos_em_branco": [], "retificacoes": [], "exigencias": [], "nao_encontrados": [], "dispensas": [],
        "cobertura": {"clausulas_com_obrigacao": 0, "sem_destino": [], "proporcao": 1},
    }  # fmt: skip
