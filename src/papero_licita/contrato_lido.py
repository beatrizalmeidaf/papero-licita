"""Lê o contrato assinado e mostra onde ele trata do que a empresa precisa acompanhar.

Mostra o trecho e a página. Só afirma um dado curto (índice de reajuste, percentual da garantia, prazo de
pagamento) quando todos os trechos do assunto dizem o mesmo; se divergem, a pessoa lê."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from difflib import get_close_matches

from .contratos import cnpj_valido
from .modelo import Clausula, Documento, dobrar
from .reajuste import mais_meses

TEMAS = {k: (g, nome, re.compile(p), re.compile(m)) for k, (g, nome, p, m) in {
    "vigencia": ("Prazo", "Vigência e prorrogação", r"\bvigencia\b[^.;]{0,160}(contrat|meses|dias|ano|prorrog|inici|ate)|prazo (de|da) (vigencia|execucao)|prorrog(ad[oa]|acao|avel)", r"\d+ ?(\([^)]+\) ?)?(meses|dias|anos?)|prorrog"),
    "reajuste": ("Dinheiro", "Reajuste e repactuação", r"\b(ir)?reajust(e|es|ad\w+|ament\w+|ave\w+)\b|repactua\w+|data[- ]base", r"\bipca|\binpc|\bigp|\bincc|\bicti|indice|data do orcamento|orcamento estimado|um ano|12 \(doze\)|convencao"),
    "pagamento": ("Dinheiro", "Pagamento", r"pagamentos?[^.;]{0,120}(sera|serao|dias|prazo|mediante|devera)|prazo (de|para) (o )?pagamento", r"\d+ ?(\([^)]+\) ?)?dias"),
    "atraso": ("Dinheiro", "Se o órgão atrasar o pagamento", r"(atraso|mora)[^.;]{0,120}(pagamento|contratante|administracao)[^.;]{0,200}(corre|juros|atualiz|indice|encargos)|(atualizacao|correcao) (monetaria|financeira)[^.;]{0,160}(atraso|pagamento)|atraso superior a 2|nao (?:for )?efetuado o pagamento[^;]{0,220}(?:corrig|atualiz|juros)", r"%|indice|\bipca|juros|2 \(dois\) meses"),
    "garantia": ("Dinheiro", "Garantia do contrato", r"garantia (de|da) execucao|garantia contratual|garantia (do contrato|da contratacao)|seguro-garantia|(nao havera|dispensad\w+|sem) (a )?(exigencia de )?garantia", r"%|por cento|nao (havera|sera)|dispens"),
    "aditivo": ("Prazo", "Acréscimos e supressões", r"(acrescimos?|supress(ao|oes))[^.;]{0,160}(%|por cento|limite|quantitativ)", r"25|vinte e cinco|%"),
    "multa": ("Risco", "Multas", r"\bmultas?\b[^.;]{0,160}(%|por cento)", r"%|dia de atraso"),
    "extincao": ("Risco", "Quando o contrato pode acabar antes", r"(extincao|rescisao|extinto|rescindid\w+)[^.;]{0,160}(contrat|podera|motiv|sera|hipotes)", r"podera|sera|dias"),
    "recebimento": ("Execução", "Recebimento e medição", r"recebimento (provisorio|definitivo)|recebid[oa]s? (provisoria|definitiva)|medic(ao|oes)", r"\d+ ?(\([^)]+\) ?)?dias"),
    "fiscal": ("Execução", "Quem fiscaliza", r"(fiscal|gestor)(es)? (d[oe] |tecnico |administrativo )?contrato|fiscalizacao[^.;]{0,80}(sera|exercida|servidor)", r"servidor|matricula|designad"),
    "documentos": ("Execução", "O que manter em dia", r"(manter|manutencao)[^.;]{0,120}(habilitacao|regularidade)|(regularidade fiscal|certidoes?)[^.;]{0,160}(pagamento|vigencia|durante)", r"manter|pagamento"),
    "subcontratar": ("Execução", "Subcontratação", r"subcontrat\w+", r"vedad|permit|admit|nao (sera|e)"),
}.items()}  # fmt: skip
INDICES = {"IPCA-E": r"\bipca-?e\b", "IPCA": r"\bipca\b(?!-?e\b)|\bipc-a\b", "INPC": r"\binpc\b", "IGP-M": r"\bigp-?m\b", "IGP-DI": r"\bigp-?di\b", "INCC-DI": r"\bincc ?[-/]? ?di\b", "INCC-M": r"\bincc ?[-/]? ?m\b", "INCC": r"\bincc\b(?! ?[-/]? ?(?:di|m)\b)", "ICTI": r"\bicti\b", "SINAPI": r"\bsinapi\b"}  # fmt: skip
_INDICE = {k: re.compile(p) for k, p in INDICES.items()}
_PCT = re.compile(r"(\d{1,2}(?:,\d+)?) ?%")
_PAGA = re.compile(r"pagamentos?[^.;]{0,110}?(?:efetuad|realizad|feit|prazo)[^.;]{0,90}?(?:em ate|no prazo|ate o?|maximo de|sera de|prazo de)[^.;\d]{0,30}(\d{1,3}) ?(?:\([^)]+\) ?)?dias?( uteis| corridos)?")
_BASE = re.compile(r"(?:orcamento(?: estimado| estimativo| de referencia)?|data-? ?base)[^.;\d]{0,60}(\d{1,2})o?(?:[/.-](\d{1,2})[/.-]| de ([a-z]{4,9}) de )(\d{4})")
_BASE_ANTES = re.compile(r"(?:contad\w+|partir|contar)[^.;\d]{0,40}?(\d{1,2})o?(?:[/.-](\d{1,2})[/.-]| de ([a-z]{4,9}) de )(\d{4}),? ?\(?(?:que e a |a )?data (?:d[oe] |da elaboracao do )?orcamento")  # "um ano contado de 18/03/2025, data do orçamento"
_MES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
# trecho melhor para mostrar primeiro, e o que costuma ser só título ou caso particular
SOBE = {"vigencia": r"(vigencia|prazo)[^.;]{0,80}(e|sera|tera|de)[^.;]{0,30}\d+ ?(\([^)]+\) ?)?(meses|dias|anos?)", "reajuste": r"orcamento|fixos e irreajustaveis|interregno (?:minimo )?de (?:1|um|12)|\bipca|\binpc|\bigp|\bincc|\bicti", "pagamento": _PAGA.pattern, "garantia": r"\d ?%|nao havera"}  # fmt: skip
_SOBE = {k: re.compile(p) for k, p in SOBE.items()}
_DESCE = re.compile(r"subsequentes|automaticamente prorrogad|encontram-se|definid[oa]s? no termo|reposicao|vantajosidade|salarios?\b|decimo terceiro|empregados alocados|facultada a defesa|vedada a inclusao|demais custos|podera ser extinto|solicitada pel[oa] contratad[oa] se referir|desconto sobre o orcamento")

# fala das mesmas palavras, mas é outro assunto: não entra nem quando é o único trecho achado
_GARANTIA = re.compile(r"garantia (?:\w+ )?(?:for|seja) utilizad|respectiva reposicao|garantia (?:contratual )?devera ser (?:ajustada|renovada)|a garantia assegurara|nao pague o premio")
_ALHEIO = {k: re.compile(p) for k, p in {
    "reajuste": r"podera ser extinto em caso",
    "pagamento": r"^[\W\d]*nao (?:for )?efetuado o pagamento|pagamento eventualmente devido|pagamento d\w+ indenizac|divida ativa|pagamento (?:d\w+ |pelo contratado d\w+ )?(?:multas?|verbas|salarios?|subcontratad\w+|fornecedores)|(?:inadimplemento|descumprimento) d\w+ clausulas|recolhimento d\w (?:fgts|inss)|(?:prazo|data|forma)s? de pagamento d\w+ salario",
    "atraso": r"(?:nao|falta de|ausencia de) divulgacao d|atraso superior a [^;]{0,60}(?:autoriza|rescis|extin)\w*[^;]{0,60}(?:descumprimento|administracao a promover)",
}.items()}  # fmt: skip


def _nota(k: str, c: Clausula, t: str, m: re.Match, melhor: re.Pattern, assinado: bool) -> float:
    n = 3.0 * bool(melhor.search(t)) + 2.0 * (m.start() < 80) + 1.0 * (60 <= len(t) <= 900) + 3.0 * bool(k in _SOBE and _SOBE[k].search(t))
    n += 1.0 * bool(re.search(r"\b(sera|serao|devera|podera|fica|vedad|nao)\b", t)) + 3.0 * assinado - 2.0 * bool(_DESCE.search(t))
    n -= 1.5 * (k == "pagamento" and bool(re.search(r"\befetuar o pagamento", t)))  # a lista de obrigações só remete à cláusula de pagamento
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


def _ate_o_fim(cs: list[Clausula], i: int) -> Clausula:
    """A frase começada em `i` com as linhas de baixo do mesmo item, sem o cabeçalho ou rodapé da página que ficou no meio."""
    junto, paginas = [cs[i].texto], [*cs[i].continua]
    for c in cs[i + 1 : i + 5]:
        x = dobrar(c.texto)
        if c.numero != cs[i].numero or re.match(r"\d+\.\d", x) or len(" ".join(junto)) > 900:
            break
        if re.search(r"\bcep ?\d{2}|pagina ?:? ?\d+ ?(?:de|\||/)", x):
            continue
        junto.append(c.texto)
        paginas += [c.pagina] if c.pagina and c.pagina not in (cs[i].pagina, *paginas) else []
        if re.search(r"[.;:] ?$", x):
            break
    return replace(cs[i], texto=" ".join(junto), continua=paginas) if len(junto) > 1 else cs[i]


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
            if assinado and "reajust" in t and re.search(r"reajustad|aplicacao", t) and not re.search(r"[.;:] ?$", t):
                c = _ate_o_fim(d.clausulas, i)  # o PDF quebrou a frase antes do nome do índice
                t = dobrar(c.texto)
            for k, (_, _, p, melhor) in TEMAS.items():
                if (m := p.search(t)) and not (k in ("pagamento", "vigencia") and len(t) < 700 and _GARANTIA.search(t)) and not (k in _ALHEIO and _ALHEIO[k].search(t) and not (k in _SOBE and _SOBE[k].search(t))):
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
_NUM = r"(?:\d{4,8},\d\d(?![.,]?\d)|\d{1,3}(?:[.,]\d{3})*, ?\d\d(?:0{1,2})?(?![.,]?\d)|\d{1,3}(?:\.\d{3})+(?![.,]?\d)|\d{3,9}\.\d\d(?![.,]?\d))"  # "28.500,0000" e "696.723, 14" também saem de contratos
_RS = r"(?:r ?\.?[$§]|\brl\$|\brs)[ :|.(]{0,3}"
_VALOR = re.compile(r"(?P<q>valor|preco|importancia|quantia|total|pagamento(?= total))(?P<meio>[^;]{0,170}?|[^;]{0,25}; ?)(?:" + _RS + r"|(?<=total|lobal)[ :|]{1,4})(?P<v>" + _NUM + ")")
_SOLTO = re.compile(_RS + r"(?P<v>" + _NUM + ")")
_DIA = r"(?:(?<!\d)(\d{1,2})(?:º|o|°)? ?[/.-] ?(\d{1,2}) ?[/.-] ?(\d{4}|2\d(?![\d/-]|[.,]\d))|(\d{1,2})(?:º|o|°)?(?: de)? (" + "|".join(_MES) + r")(?: de| do ano de)? (\d{4}))"
_VIG = r"(?:vigencia|vigorara|vigorar|vigera|vigente (?:por|pelo|durante|ate)|validade|duracao d\w+ (?:presente )?contrato|contrato tera (?:sua )?duracao|prazo contratual|prazo d\w+ (?:presente )?contrato)"
_DE_ATE = re.compile(r"(?:" + _VIG + r"|(?P<prazo>prazo))[^;]{0,220}?" + _DIA + r"(?P<entre>[^\d;]{1,60}?)" + _DIA)
_ATE = re.compile(_VIG + r"(?:(?!prorrog\w*[^.;]{0,20} ate|garantia|proposta|prazo de entrega|certid(?:ao|oes) valida|calculado ate)[^;]){0,200}?\b(?:ate|termin\w+(?: previsto)?(?: d\w+ (?:sua )?vigencia)?(?: se dara)? (?:em|para|n[oa])|(?:encerra|find|expira)\w*(?: ?-? ?se)?(?: (?:em|n[oa]))?|final em|credito orcamentario em|extingu\w*(?: ?-? ?se)? em|vencimento (?:em|no)|limitad[ao] a)(?: (?:o|a|dia|data|de)){0,3} " + _DIA + r"|\bvigencia ?: ?" + _DIA + r"(?! ?(?:a|ate|-|–)\b)")
_GERAL = re.compile(r"\b(?:total (?:geral|global|estimado|da contratacao|do contrato)|valor geral)(?: geral| global| estimado)?(?:(?!mensal|lote|\bmes\b|unitari|item)[^;]){0,60}?(?<![\d.,])(?P<v>" + _NUM + ")")
_POR_MES = re.compile(r" ?(?:\([^)]{3,110}\)?)? ?,? ?(?:por mes\b|mensa(?:l|is)\b|/ ?mes\b|ao mes\b)")
_SOMA = re.compile(r"\b(?:total(?: geral| global| do contrato| r\$| \(r\$\)| ?:)*|valor global) ?[:|]{0,2} ?(?:r\$ ?)?[|: ]{0,3}(?:r\$ ?)?(?P<v>" + _NUM + ")")
_EXTENSO = {"seis": 6, "doze": 12, "dezoito": 18, "vinte e quatro": 24, "trinta": 30, "trinta e seis": 36, "quarenta e oito": 48, "sessenta": 60}
_DURA = re.compile(r"(?:vigencia|em vigor (?=por |pelo )|vigorara|vigorando|vigera|vigente (?:por|pelo|durante|ate)|validade d\w+ (?:presente )?(?:contrato|termo|instrumento|avenca)|(?:contrato|termo|instrumento) tera validade|prazo (?:contratual|de duracao)|(?:prazo|duracao) d[oae]s?t?[ea]? (?:presente )?(?:contrato|contratacao|termo de contrato|credenciamento)(?: decorrente)?(?= (?:e|sera) (?:de|por) )|(?:contrato|procedimento|credenciamento) tera (?:duracao|validade))(?:(?!vigencia)[^;]){0,150}?(?:\b|(?<=\bpor)|(?<=\bde))(?P<n>\d\.\d{3}|\d{1,4}|" + "|".join(sorted(_EXTENSO, key=len, reverse=True)) + r") ?(?:\([^)]{0,45}?(?:\)|(?=meses|dias|anos?)) ?)?(?P<u>meses|mes|anos?|dias)\b")
_NAO_DURA = re.compile(r"^vigencia(?: d\w+ \w+)? (?:ultrapass|exced)|licitar|inidoneidade|sancao|sancoes|garantia|proposta|prorrog(?!acao)|ate o limite|(?:igual|superior|inferior|maior|menor)(?: ou (?:igual|superior|inferior))? a\b|(?<!equivalente ao prazo de )entrega|periodo adicional|apolice|seguro|fianca|acrescid|antecedencia|inicio d[oa]s? (?:servic|obra|execuc)|implantacao|disponibiliz|atraso|reajust\w* |interregno|recebimento|pagamento|carencia|ata de registro|termo de responsabilidade")
_JA_DISSE = re.compile(r"\b\d{1,4} ?\([a-z ]{4,40}\) ?\w{4,6}\b.{0,140}(?:por ate|limite|maxim)")  # "12 (doze) meses, prorrogável por até 10 anos": o prazo é o primeiro
_INICIA = re.compile(r"(?:inicio|iniciando(?:-se)?|a partir|a contar)(?: previsto)?(?: (?:em|n[ao]|d[eoa]|dia|data|para)){1,4} " + _DIA)
_EXECUTA = re.compile(r"prazo (?:para (?:a )?|d[ea] |total d[ea] )?(?:execucao|realizacao|prestacao)[^;.]{0,60}? (?:e|sera) de (?P<n>\d{1,3}) ?(?:\([^)]{0,45}\) ?)?(?P<u>meses|mes|anos?|dias)\b[^;.]{0,60}?(?:assinatura)")
_DEPOIS = re.compile(r"[^;.]{0,45}?\b(?:a mais|alem do|(?:apos|a partir d)[ao]? ?(?:o |a )?(?:termino|encerramento|fim|conclusao))")
_CONTA = re.compile(r"[^;]{0,160}?\b(?P<o>assinatura(?! do termo de receb)|autorizacao (?:de|para)(?: o)? (?:inicio|fornecimento)|recebimento definitivo|nota de empenho|ordem de (?:inicio|servicos?|execucao|fornecimento)|publica\w{3,4}|divulgacao|portal nacional)\b")
# o que só se procura quando as regras acima não acham o prazo
_PRAZO = r"(?<!durante a )(?<!toda a )(?:prazo de vigencia|vigencia|vigorara|vigera)"
_DURA2 = re.compile(r"(?:" + _PRAZO + r"|\bprazo d\w+ (?:presente )?(?:termo de )?contrato(?= (?:e|sera) de))(?:(?!vigencia|garantia|proposta|prorrogad|cumprimento|definitiv|execucao)[^;]){0,280}?\b(?:encerramento em|com duracao de|ate|e de|sera de|seri de) (?P<n>\d{1,4}) ?(?:\([^)]{0,45}\) ?|\([^;.]{0,28}?)?(?P<u>meses|eses|mes|anos?|dias)\b(?! (?:uteis )?(?:apos|depois|antes|de antecedencia))")
_ATE_RUIM = re.compile(_PRAZO + r"[^;]{0,120}?\bate (?:o dia |dia )?(\d\d)[/1tli.](\d\d)[/1tli.](20\d\d)\b")
_ATE_A = re.compile(_PRAZO + r"[^;]{0,80}?\bde \d{1,2} de [a-z]{3,10} de \d{4} a " + _DIA)
_EXERCICIO = re.compile(_PRAZO + r"(?:(?!prorrog|subsequente)[^;]){0,240}?\b(?:(?:final|fim|termino|encerramento|ultimo dia) do |31 de dezembro do )(?:presente |corrente |respectivo |mesmo )?(?:exercicio|ano)(?: (?:financeiro|orcamentario|civil))?(?: de (20\d\d))?")
_CORRENTE = re.compile(_PRAZO + r"(?:(?!prorrog|subsequente)[^;]){0,240}?\b(\d{1,2}) de (" + "|".join(_MES) + r") d(?:o|este) (?:presente |corrente |mesmo |con?r?r?ente |[a-z]{0,3}rente )?(?:ano|exercicio)\b")
_FIM_ANO = re.compile(_PRAZO + r"(?:(?!prorrog|subsequente)[^;]){0,160}?\bate (?:o (?:final|fim|termino)|31 ?/ ?12) do (?:presente |corrente )?ano(?: vigente| corrente| civil| em curso)?\b(?! de)")
_APOS = re.compile(_PRAZO + r"(?:(?!prorrog|garantia|apolice| e por )[^;]){0,240}?\b(?P<n>\d{1,3}|trigesimo|[a-z]{4,9}(?: e [a-z]{4,6})?) (?:\([^)]{0,40}\) )?dias? (?:corridos |uteis )?(?:apos|depois d|subsequente)(?:(?!\. )[^;]){0,40}?\b(?P<o>recebimento definitivo|recebimento|termino|encerramento|conclusao|ultimo dia|realizacao|apresentacao|evento|show)")
_EVENTO = re.compile(_PRAZO + r"(?:(?!prorrog|garantia d|apolice|durante)[^;.]){0,170}?\b(?:ate|apos|adstrita|vinculad[ao]|encerra\w*(?:-se)? com|extingu\w*(?:-se)? com) ?(?:a|ao|o|as)? (?:dia d[ao] )?(?:efetiv[ao] |integral |total )?(?:cumprimento|conclusao|finalizacao|execucao|termino d\w+|entrega|apresentacao|realizacao|recebimento)")
_ENCERRA = re.compile(r"(?:\bcontrato|em vigor|assinatura|prazo de execucao|pelas partes)\b(?:(?!garantia|proposta|prorrog|certid|entrega)[^;]){0,160}?\b(?:encerra\w*|termina\w*|findara|findando)(?: ?-? ?se)?(?:[^;.\d]{0,70}? ate)?(?: (?:o|em|n[oa]|dia|a)){0,3} " + _DIA)
_NO_TR = re.compile(r"\bprazo de vigencia(?:(?!prorrog)[^;]){0,200}?\b(?:fixado|previsto|estabelecido|definido|constante)s? n[oa]s? (?:\w+ )?(?P<o>termo de referencia|projeto basico|edital)")
_CREDITO = re.compile(_PRAZO + r"(?:(?!prorrog)[^;.]){0,120}?\b(?:limitad|vinculad|adstrit)\w+ (?:\w+ ){1,4}(?:respectivos )?creditos orcamentarios")
_CNPJ = re.compile(r"(?<!\d)\d{2} ?\.? ?\d{3} ?\.? ?\d{3} ?[/.]? ?\d{4} ?[-–.]? ?\d{2}(?!\d)")
_LOCAL = re.compile(r"(?:(?P<uf>\b[a-z]{3,} ?[-/(,.] ?(?!em|n[oa]|d[eoa]|a[os]|os|um|ou|la)[a-z]{2}\b\)?)|[a-z]{4,}|[a-z]{3}(?=,))[,.]{0,2} ?[-–,.]? ?(?:(?:segunda|terca|quarta|quinta|sexta)(?:-feira)?, ?|(?:sabado|domingo), ?)?(?:[ec]m |aos |data ?:? ?)?" + _DIA)
# "Data da assinatura: 03/02/2026", "data ass.: 20/01/2025", "data do contrato: | 01 de setembro de 2025"
_CAMPO = re.compile(r"\b(?:(?:data|dt\.?) ?(?:d[aeo] )?(?:ass(?:inatura|\.)|contrato|celebracao)(?: do contrato)?|assinatura(?: do contrato)? em) ?[:|.]{0,6} ?[|]? ?" + _DIA)
_ADITIVO = re.compile(r"\b(?:primeiro|segundo|terceiro|\d ?[oº°]?)?\.? ?termo (?:de )?(?:aditivo|aditamento|apostilamento)(?: de \w+)?(?: d\w+ \w+)? ?(?:n[o.º°]|a[o]? (?:termo de )?contrato|d[oe] (?:termo de )?contrato|\d)")
_FINDA = r"(?:encerra|termin|find|expira|extingu)\w*(?: ?-? ?se)?"
# quadro do sistema de compras: "data inicial: 14/01/2025 | data final: 31/12/2025", "início 21/09/2026. fim 21/09/2027"
_INI_FIM = re.compile(r"\b(?:(?:data|dt\.?|vigencia) ?(?:de |da )?)?(?:inicial|inicio) ?[:|.]{0,3} ?" + _DIA + r"[ |.,;-]{0,5}(?:e )?(?:(?:data|dt\.?|vigencia) ?(?:de |da |do )?)?(?:final|fim|termino) ?[:|.]{0,3} ?" + _DIA)
_COLUNAS = re.compile(r"dt\. ?assinatura ?\|? ?dt\. ?inicio ?\|? ?dt\. ?fim[^\d]{0,30}" + _DIA + r"[ |]{1,4}" + _DIA + r"[ |]{1,4}" + _DIA)
_OUTRA = re.compile(r"\blei|decreto|portaria|instrucao|resolucao|normativa|conjunta|abertura|processo|\bata\b|vigencia|vigorara|diario oficial|publicad|contar|contados|\bate\b|\bde$|orcamento|estimad|proposta|homologa|empenho|emitid|emissao|\bdia\b|termino|inicio|expira|ratificad|gerado|impresso|certid|nascimento|vencimento|encerra|\bfind|validade|\bdata [a-z]{4,}|apresentacao|pagina|\bhora")
_ELETRONICA = re.compile(r"(?:assinad[oa]s? ?(?:por\b|digitalmente|eletronicamente|de forma digital|como|em\b|:)|assinatura (?:avancada|qualificada|simples|eletronica|digital)|hora da assinatura|digitally signed by)(?:(?!apresentacao|evento|vigencia|publicad|emissao|impress|validacao|certidao)[^;]){0,260}?" + _DIA + r"(?=[ ,.-]{0,3}(?:as |a )?\d{1,2}[:h]\d\d)")
_ELETRONICA2 = re.compile(r"\bdados: ?(\d{4})\.(\d\d)\.(\d\d) \d\d:\d\d")
_UNID = {p: n for n, p in enumerate("zero um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove".split())} | {"uma": 1, "duas": 2, "catorze": 14, "cem": 100, "hum": 1}
_UNID |= {p: 10 * n for n, p in enumerate("vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split(), 2)}
_UNID |= {p: 100 * n for n, p in enumerate("cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos".split(), 1)}


_PALAVRAS = (*(p for p in _UNID if len(p) > 2), "mil", "milhao", "milhoes", "bilhao", "bilhoes", "real", "reais", "centavo", "centavos")


def por_extenso(t: str) -> float | None:
    """'trinta e cinco mil, sessenta e seis reais e dez centavos' -> 35066.10. Palavra desconhecida: None."""
    total = grupo = 0
    reais = None
    for p in re.findall(r"[a-z]+", t):
        if p in ("e", "de"):
            continue
        if p in _UNID:
            grupo += _UNID[p]
        elif p == "mil":
            total, grupo = total + (grupo or 1) * 1000, 0
        elif p in ("milhao", "milhoes"):
            total, grupo = total + (grupo or 1) * 1_000_000, 0
        elif p in ("bilhao", "bilhoes"):
            total, grupo = total + (grupo or 1) * 1_000_000_000, 0
        elif p in ("real", "reais"):
            reais, total, grupo = total + grupo, 0, 0
        elif p in ("centavo", "centavos"):
            return (reais or 0) + (total + grupo) / 100
        else:
            return None
    return reais


def _extenso_torto(t: str) -> float | None:
    """O extenso com letras trocadas pela digitalização: "quarcnta rnil, sctcccntos c dozc rcais"."""
    return por_extenso(" ".join(next(iter(get_close_matches(q, _PALAVRAS, 1, 0.7)), q) for q in re.findall(r"[a-z]{3,}", t.replace("_", "").replace("rn", "m"))))


def _confere_extenso(t: str, fim: int, n: float) -> bool | None:
    """O valor escrito entre parênteses logo depois do número diz o mesmo? None quando não há ou não deu para ler."""
    m = re.match(r"[ ,-]{0,3}[({]([^)}]{6,220})[)}]", t[fim : fim + 230])
    v = por_extenso(m[1]) if m else None
    if v is None and m:  # letra trocada pela digitalização serve para confirmar, nunca para negar
        v = _extenso_torto(m[1])
        return True if v is not None and abs(v - n) < 0.005 else None
    return None if v is None else abs(v - n) < 0.005


# do segundo signatário em diante: "Fulana (CPF 111.XXX.XXX-11) em 26/02/2026 14:52:59", "Fulano assinou em 13/07/2026 às 13:17"
_ELETRONICA3 = re.compile(r"(?:\((?:cpf|cnpj) [^)]{8,20}\)|\bassinou) em " + _DIA + r"(?=[ ,.-]{0,3}(?:as |a )?\d{1,2}[:h]\d\d)")

# a lista de quem assinou: "Fulana | 19/11/2026 20:11:46 Beltrano | 23/11/2026 13:57:44"
_ELETRONICA4 = re.compile(_DIA + r" \d\d:\d\d:\d\d")


_ORDEM = re.compile(r"\b(?:nota de empenho|ordem de (?:compra|fornecimento|servico)|autorizacao de (?:fornecimento|compra|servico))")
_EMISSAO = re.compile(r"\b(?:(?:data|dt\.?)(?: d[ae])? ?(?:emissao|geracao|empenho|ordem)|emissao|emitid[oa] em|geracao|data) ?[):|]{0,3} ?[|]? ?" + _DIA + r"(?! ?(?:a|ate)\b)")


def _data_de(g: tuple) -> date | None:
    try:
        return date(int(g[2]) + 2000 * (len(g[2]) == 2), int(g[1]), int(g[0])) if g[0] else date(int(g[5]), _MES.index(g[4]) + 1, int(g[3]))
    except (ValueError, TypeError):
        return None


def _desdobra(y: str) -> str:
    """Negrito feito com o texto desenhado duas vezes sai do PDF como "p prraazzoo d dee v viiggeenncciiaa"."""
    if not re.search(r"(?:([^\W\d_])\1){5}|(?:([^\W\d_])\2\2){4}", y):
        return y
    # três vezes primeiro, depois duas; número fica como está: "1 1.500,00" não pode virar 11.500
    for n in (3, 2):
        y = re.sub(r"(?<![^ ])" + r"([^\W\d_]) " + r"\1 " * (n - 2) + r"(?=\1(?:([^\d ])" + r"\2" * (n - 1) + r")*(?: |$))", lambda m, n=n: m[1] * (n - 1), y)
        y = " ".join(p[::n] if len(p) % n == 0 and all(p[k::n] == p[::n] for k in range(n)) and not re.search(r"\d", p) else p for p in y.split(" "))
    return y


def _centavos(m: re.Match) -> str:
    """"R$ 336.367,so (... reais e cinquenta centavos)": os centavos ilegíveis saem do extenso, se os reais batem."""
    v = por_extenso(m[3]) or _extenso_torto(m[3])
    return m[1] + f"{v:.2f}"[-2:] if v is not None and f"{int(v):,}".replace(",", ".") + "," == re.sub(r"^\D+", "", m[1]) else m[0]


def _limpa(z: str) -> str:
    """Trocas de letra comuns em página digitalizada, sem mudar o tamanho do texto."""
    z = re.sub(r"\bvig\wncia", "vigencia", z)
    z = z.replace("rneses", "meses ").replace(" cm ", " em ").replace("sera determinada;", "sera determinada:")
    # "i2 (doze) meses", "ll(onze) meses", "i (um) ano": o extenso ao lado mostra que as letras são algarismos
    z = re.sub(r"(?<![\w.])[ilo\d]{1,2}(?= ?\((?:um|" + "|".join(list(_UNID)[2:]) + r")(?: e \w+)?\) ?(?:meses|mes|anos?|dias)\b)", lambda m: m[0].translate(str.maketrans("ilo", "110")), z)
    z = re.sub(r"(r\$ ?\d{1,3}(?:\.\d{3})+)['’´](?=\d\d\b)", r"\1,", z)
    z = re.sub(r"((?:r\$|rs) ?\d{1,3}(?:\.\d{3})*,)(?!\d\d)([\da-z]{2})(?= ?\(([^)]{6,220})\))", _centavos, z)
    return re.sub(r"(?<=r\$)( ?\d[\d.]*[\do]*,[\do]{2})(?!\w)", lambda m: m[0].replace("o", "0"), z)


def _numero(v: str) -> float:
    v = v.replace(" ", "")
    if re.fullmatch(r"\d+\.\d\d", v):  # "96898.05"
        return float(v)
    # "192.000,000" tem ponto de milhar e vírgula de centavos: são 192 mil, não 192 milhões
    virgula = v.count(",") > 1 or re.search(r",\d\d(?:00)?$", v) or re.search(r"\.\d{3},\d{3}$", v)
    inteiro, _, centavos = v.rpartition(",") if virgula else (v, "", "0")
    return float(re.sub(r"[.,]", "", inteiro) + "." + centavos)


def _total_geral(t: str) -> tuple[float, int] | None:
    """A linha de total da tabela de itens: "TOTAL GERAL | 12 vagas | 1500 | R$ 99.000,00"."""
    ls = [(v, m.start("v")) for m in _GERAL.finditer(t) if (v := _numero(m["v"])) and v >= 100]
    return max(ls) if ls and len({v for v, _ in ls}) == 1 else None


def _valor_dificil(t: str, notas: list) -> tuple[float, int] | None:
    """O total quando nenhuma frase o afirma com clareza, só se duas coisas no contrato apontam para o mesmo número."""
    soltos = [(_numero(m["v"]), m.start()) for m in _SOLTO.finditer(t) if not re.search(r"multa|garantia|limite|receita|capital|dispensa|empenho", t[max(0, m.start() - 120) : m.start()])]
    maior = max(soltos)[0] if soltos else 0
    # dito como valor do contrato e confirmado: por extenso, repetido, ou o maior do arquivo e também na tabela
    vezes = Counter(n[2] for n in notas if n[0] >= 2)
    for n in sorted((n for n in notas if n[0] >= 2), key=lambda n: -n[2]):
        escrito = f"{n[2]:,.2f}".translate(str.maketrans(",.", ".,"))
        # preço de item também se repete: não vale se há valor maior com o extenso ao lado
        repete = vezes[n[2]] > 1 and not any(o[2] > n[2] and o[4] is not None for o in notas)
        if n[4] and n[2] >= maior or repete or n[2] >= maior and t.count(escrito) > 1:
            return n[2], n[3]
    if (g := _total_geral(t)) and g[0] >= maior:
        return g
    # o maior valor do arquivo, por extenso e repetido na tabela
    for v, p in soltos:
        if v == maior and t.count(f"{v:,.2f}".translate(str.maketrans(",.", ".,"))) > 1 and re.search(r"\b(?:valor|total|preco)\b[^;.]{0,30}$", t[max(0, p - 60) : p]) and not re.search(r"mensal|unitari|estimativa de receita", t[max(0, p - 60) : p]):
            return v, p
    # lote único: o total do lote é o do contrato
    lotes = [(_numero(m["v"]), m.start()) for m in re.finditer(r"total (?:do |geral do )?lote ?\d*[ |x\d]{0,12}" + _RS + r"(?P<v>" + _NUM + ")", t)]
    if lotes and len({v for v, _ in lotes}) == 1 and lotes[0][0] >= maior:
        return lotes[0]
    # material + mão de obra = um valor que também está escrito
    mat = [_numero(m["v"]) for m in re.finditer(r"materia\w+ ?:? ?" + _RS + r"(?P<v>" + _NUM + ")", t)]
    mao = [_numero(m["v"]) for m in re.finditer(r"mao de obra ?:? ?" + _RS + r"(?P<v>" + _NUM + ")", t)]
    if len(mat) == len(mao) == 1:
        return next(((v, p) for v, p in soltos if abs(v - mat[0] - mao[0]) < 0.01 and v >= maior), None)
    # tabela de um item só, "3.299,6666 | 49.494,9990": o total é um número inteiro de vezes o preço que o texto repete
    real = lambda y: float(y.replace(".", "").replace(",", "."))
    pares = {(m[1], m[2]): m.start(2) for m in re.finditer(r"(?<![\d.,])(\d[\d.]*,\d{2,4}) ?\| ?(?:" + _RS + r")?(\d[\d.]*,\d{2,4})(?!\d)", t)}
    if len(pares) == 1:
        (a, b), p = next(iter(pares.items()))
        k = round(real(b) / real(a)) if real(a) else 0
        if k >= 2 and abs(real(b) - k * real(a)) < 0.005 and real(b) >= maior and t.count(a) > 1:
            return round(real(b), 2), p
    return None


# "valor: | R$ 91.200,00", "valor total 131.000,00": o campo do quadro do sistema, da nota de empenho e do extrato
_CAMPO_VALOR = re.compile(r"\b(?:valor|preco)(?: (?:global|total|contratual|contratado|inicial|d[oa] (?:contrato|contratacao|empenho)))* ?[:|.]{1,4} ?(?:" + _RS + r")?(?P<v>" + _NUM + ")")
_LINHA_TOTAL = re.compile(r"\btotal(?: geral| global| do fornecedor| da (?:proposta|compra|ordem)| do (?:pedido|item))?[ :|.]{1,40}(?:" + _RS + r")?(?P<v>" + _NUM + ")")
_ANUAL = re.compile(r"\b(?:anual|limite financeiro)(?: \w+){0,4} (?:e )?de " + _RS + r"(?P<v>" + _NUM + ")")


def _valor_do_quadro(t: str) -> tuple[float, int] | None:
    """O último recurso: campo do quadro, linha de total ou a tabela de itens somada. Só quando o arquivo aponta para um número só."""
    if len(re.findall(r"\bcontratad[ao] ?:", t)) >= 3:  # página do diário com vários contratos
        return None
    maior = max((_numero(m["v"]) for m in _SOLTO.finditer(t) if not re.search(r"multa|garantia|limite|receita|capital|dispensa|saldo|dotacao|orcament|seguro|apolice", t[max(0, m.start() - 120) : m.start()])), default=0)
    for r in (_CAMPO_VALOR, _LINHA_TOTAL, _ANUAL):
        vs = {}
        for m in r.finditer(t):
            if (v := _numero(m["v"])) >= 100 and not re.search(r"multa|garantia|saldo|dotacao|unit|mensal|estimad|proposta ini", t[max(0, m.start() - 45) : m.end("v") + 12]) and not _POR_MES.match(t[m.end() : m.end() + 130]):
                vs.setdefault(v, m.start("v"))
        if len(vs) == 1 and (v := next(iter(vs))) >= maior:
            return v, vs[v]
    from .capa import soma_inteira  # aqui dentro: capa também usa este módulo

    v, _, p = soma_inteira(t)
    return (v, p) if v >= max(100, maior) else None


def _por_periodo(t: str, v: float) -> tuple[float, int, str] | None:
    """"Valor total para 12 meses: X. Valor total para 36 meses: Y": o do contrato inteiro é o do período maior."""
    ps = {int(m["n"]): (_numero(m["v"]), m.start("v")) for m in re.finditer(r"valor total para (?:o periodo de )?(?P<n>\d{1,3}) ?(?:\([^)]{3,30}\) ?)?meses[ :|]*(?:" + _RS + r")?(?P<v>" + _NUM + ")", t)}
    if len(ps) < 2 or v not in {x for x, _ in ps.values()} or ps[max(ps)][0] <= v:
        return None
    n = max(ps)
    return *ps[n], f"o contrato traz o valor de {' e '.join(str(k) for k in sorted(ps))} meses: usamos o de {n} meses, confira"


def _lotes(t: str, v: float) -> tuple[float, int] | None:
    """O total lido é o de um lote só, e o contrato tem outros: vale a soma deles."""
    ls: dict[int, float] = {}
    for m in re.finditer(r"\b(?:(?:valor )?total (?:geral )?(?:do )?lote (?P<a>\d{1,3})|lote (?P<b>\d{1,3}) ?\|? ?(?:valor )?total)[ :|]*(?:" + _RS + r")?(?P<v>" + _NUM + ")", t):
        n, x = int(m["a"] or m["b"]), _numero(m["v"])
        if ls.setdefault(n, x) != x:
            return None
    return (round(sum(ls.values()), 2), len(ls)) if len(ls) > 1 and v in ls.values() and v < sum(ls.values()) else None


def _rivais(t: str, notas: list, melhor: tuple) -> list[float]:
    """Outros valores que o arquivo também chama de total, e que não são parcela nem parte do valor escolhido."""
    v, out = melhor[2], {}
    for nota, _, n, p, bate in notas:
        frase = t[max(0, p - 90) : p + 130].split(f"{n:,.2f}".translate(str.maketrans(",.", ".,")))[0]
        if nota < 3 or n == v or n < 0.02 * v or not (bate or nota >= 4 and "|" not in frase[90:]):
            continue
        if re.search(r"unit|garantia|exced|maxim|contratad[ao]: |capital|invalidez|estimad|\blote\b|\bitem\b", frase):
            continue
        r = max(n, v) / min(n, v)
        if not (n < v and 2 <= round(r) <= 120 and abs(r - round(r)) < 1e-5):
            out[n] = p
    # mão de obra + material = total: são partes
    return sorted(n for n in out if not any(abs(n + o - v) < 0.01 for o in out))


def _outro_fim(t: str, fim: date, ass: date | None) -> date | None:
    """Data de fim da vigência que contraria a que foi lida."""
    achadas = [_data_de(m.groups()[:6]) or _data_de(m.groups()[6:]) for m in _ATE.finditer(t) if re.search(r"vigencia|vigora|vigera", m[0])]
    achadas += [_data_de(m.groups()[8:]) for m in _DE_ATE.finditer(t) if re.search(r"vigencia|vigora|vigera", m[0])]
    achadas += [_data_de((None, None, None, m[1], m[2], ass.year)) for m in _CORRENTE.finditer(t)] if ass else []
    return next((d for d in achadas if d and 15 < (d - (ass or fim - timedelta(3700))).days <= 3700 and abs((d - fim).days) > 5), None)


def _sem_prazo(t: str, ass: date | None) -> tuple[date | None, int, str | None]:
    """Quando não há data nem duração clara: a data que ainda dá para tirar, ou o motivo de não haver."""
    vale = lambda d: d and (not ass or 1 <= (d - ass).days <= 3700)
    for r, aviso in ((_ATE_RUIM, "a data do fim está mal digitalizada"), (_ATE_A, "a data de início escrita na cláusula de vigência não bate ou está ilegível")):
        for m in r.finditer(t):
            if vale(d := _data_de((*m.groups(), None, None, None)[:6])):
                return d, m.start(), f"{aviso}: lemos o fim como {d:%d/%m/%Y}, confira"
    if ass and (m := _CORRENTE.search(t)) and vale(d := _data_de((None, None, None, m[1], m[2], ass.year))):
        return d, m.start(), f"o contrato vale até {d:%d/%m} do ano da assinatura: usamos {d:%d/%m/%Y}, confira"
    if ass and (m := _FIM_ANO.search(t)) and vale(d := date(ass.year, 12, 31)):
        return d, m.start(), f"o contrato vale até o fim do ano: usamos {d:%d/%m/%Y}, confira"
    if (m := _EXERCICIO.search(t)) and (ano := int(m[1]) if m[1] else ass and ass.year) and vale(d := date(ano, 12, 31)):
        return d, m.start(), f"o contrato vale até o fim do exercício: usamos {d:%d/%m/%Y}, confira"
    for m in _ATE.finditer(t):
        if ass and (d := _data_de(m.groups()[:6]) or _data_de(m.groups()[6:])) and d <= ass:
            return None, 0, f"o contrato diz que vale até {d:%d/%m/%Y}, mas foi assinado em {ass:%d/%m/%Y}: parece erro do próprio contrato, informe o fim certo"
    if m := _APOS.search(t):
        n = 30 if m["n"] == "trigesimo" else int(m["n"]) if m["n"].isdigit() else por_extenso(m["n"] + " reais")
        if n:
            o = {"realizacao": "conclusão", "apresentacao": "conclusão", "evento": "término", "show": "término"}.get(m["o"], m["o"]).replace("termino", "término").replace("conclusao", "conclusão").replace("ultimo", "último")
            return None, 0, f"o contrato vale até {int(n)} dias depois do {o} do objeto ou da execução: calcule o fim por essa data".replace("do conclusão", "da conclusão").replace("dia do objeto ou da execução", "dia do evento")
    # contrato sem cláusula de vigência: o prazo que ele traz é o de execução
    if ass and not re.search(r"vigencia|vigorar|vigera|em vigor", re.sub(r"durante a vigencia|vigencia d[ea] (?:garantia|apolice)", "", t)) and (m := _EXECUTA.search(t)):
        n = int(m["n"])
        d = ass + timedelta(n) if m["u"] == "dias" else mais_meses(ass, n * (12 if m["u"].startswith("ano") else 1))
        return d, m.start(), f"o contrato não fala em vigência: usamos o prazo de execução, {n} {'mês' if m['u'] == 'mes' else m['u']} contados da assinatura, confira"
    for m in _ENCERRA.finditer(t):
        if vale(d := _data_de(m.groups())):
            return d, m.start(), f"o contrato não diz a vigência com todas as letras: usamos a data em que ele diz que encerra, {d:%d/%m/%Y}, confira"
    if m := _NO_TR.search(t):
        return None, 0, f"o contrato não traz o prazo de vigência, manda ver no {m['o'].replace('referencia', 'referência').replace('basico', 'básico')}: informe o fim"
    if re.search(_PRAZO + r"[^;.]{0,80}?(?<!nao )(?:por |: ?)?(?:prazo |tempo )?indeterminad[oa]", t):
        return None, 0, "o contrato é por prazo indeterminado: informe até quando quer acompanhar"
    if _EVENTO.search(t):
        return None, 0, "o contrato vale até a conclusão do objeto e não traz a data: informe o fim"
    if _CREDITO.search(t) or re.search(_PRAZO + r"[^;.]{0,60}?observara o exercicio financeiro", t):
        return None, 0, "o contrato só diz que a vigência acompanha os créditos orçamentários, em geral até 31/12: confirme com o órgão e informe o fim"
    return None, 0, None


# de que campo cada aviso fala: a tela põe o aviso ao lado dele
_FALA = {k: re.compile(p) for k, p in {
    "valor": r"valor|preço por mês|\bo total é|diário oficial, com|ser um (?:aditivo|parecer)",
    "assinatura": r"^a data da assinatura|confira a data da assinatura|datado|emissão|diário oficial, com",
    "inicio": r"iníci|vigência começa|contamos da|calculamos pela|diário oficial, com",
    "fim": r"vigência vai até|calculamos|contamos da|vale até|vale por|máximo|usamos \d|usamos o prazo|usamos a data em que|diário oficial, com|lemos o fim|ser um (?:aditivo|parecer)|que lemos vai até|digitalizad",
}.items()}


# como a data foi obtida, e não sinal de erro: sai em quase todo contrato. O fim contado da assinatura é outra coisa: no
# teste em massa, um em cada três não é o do órgão, que conta da publicação ou da ordem de serviço
_ROTINA = re.compile(r"a data da assinatura é a (?:escrita no texto|da última)|; contamos da data da assinatura|não diz quando a vigência começa|diz só até quando vale")


def duvidas(avisos: list[str], rotina: bool = False) -> dict[str, list[str]]:
    """Os avisos de cada campo, para mostrar junto dele: os que pedem conferência ou, com `rotina`, os que só contam de onde
    a data saiu. "Não localizado" não entra: o campo já está em branco."""
    return {k: v for k, p in _FALA.items() if (v := [a for a in avisos if p.search(a) and bool(_ROTINA.search(a) and not (k == "fim" and "contamos da" in a)) == rotina and not a.startswith("não localizado")])}


def _sem_aditivo(docs: list[Documento]) -> list[Documento]:
    """O contrato sem os aditivos que vieram em outro arquivo: as datas e o valor deles não são os do contrato."""
    def tipo(d: Documento) -> str:
        t = dobrar(" ".join(c.texto for c in d.clausulas))
        if re.search(r"termo (?:de )?(?:aditivo|aditamento|apostilamento)|\bapostila\b|\baditivo n", t[:500]):
            return "aditivo"
        return "contrato" if len(re.findall(r"\bclausula", t)) >= 6 and "contratante" in t and re.search(r"\bvigencia|vigorar", t) else ""

    tipos = [tipo(d) if not d.igual_a and not d.erro else "" for d in docs]
    return [d for d, k in zip(docs, tipos) if k != "aditivo"] if "contrato" in tipos and "aditivo" in tipos else docs


def ficha(docs: list[Documento]) -> dict:
    """Rascunho do cadastro de um contrato que não está no PNCP: a pessoa confere cada campo. `onde` diz a página de cada um."""
    cs = [c for d in _sem_aditivo(docs) if not d.igual_a and not d.erro for c in d.clausulas if len(c.texto) > 1]
    x, onde_, t = "", [], ""
    for c in cs:  # o texto corrido, com a posição de cada cláusula: a frase costuma quebrar entre elas
        y = _desdobra(" ".join(c.texto.split()))
        z = _limpa(dobrar(y))
        onde_.append((len(x), c))
        x, t = x + (y if len(y) == len(z) else z) + " ", t + z + " "
    pagina = lambda p: next((c.pagina for a, c in reversed(onde_) if a <= p), None)
    out: dict = {k: None for k in ("orgao", "numero", "objeto", "valor", "assinatura", "inicio", "fim", "meses", "dias")}
    onde: dict = {}

    fim_em = 0

    def poe(k: str, v, p: int) -> None:
        nonlocal fim_em
        out[k], onde[k] = v, pagina(p)
        fim_em = p if k == "fim" else fim_em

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
    notas, avisos = [], []

    numero_ = lambda m: _numero(m["v"])

    # depois do contrato costuma vir a página do diário oficial, com o valor de outros contratos
    corte = next((m.start() for m in re.finditer(r"\bextrato (?:d[oe] )?(?:contrat|publica|instrument|termo)", t) if len(re.findall(r"\bclausula", t[: m.start()])) >= 5 and m.start() > 0.3 * len(t)), len(t))
    estimadas: set[int] = set()
    # depois da cláusula do foro vêm os anexos: a estimativa do termo de referência não é o valor do contrato
    if (f := next((m.start() for m in re.finditer(r"\bforo d", t) if len(re.findall(r"\bclausula", t[: m.start()])) >= 5), None)) is not None:
        corte = min(corte, f + 1500)
    for m in _VALOR.finditer(t):
        # a frase começa no último "valor total": antes dela pode vir o título ou outro preço
        meio = max((m["meio"][q.end() :] for q in re.finditer(r"\b(?:valor|preco)(?= (?:total|global))", m["meio"])), key=lambda y: -len(y), default=(" total" if m["q"] == "total" else "") + m["meio"])
        p = m.start() if meio.endswith(m["meio"]) else m.end("meio") - len(meio) - 5
        antes, n = t[max(0, p - 60) : p], numero_(m)
        nota = 3 * bool(re.search(r"\b(?:total|global)", meio[:60]) or re.search(r"totaliz\w+ (?:um|o) $", antes)) + 2 * bool(re.search(r"contrat", meio) or re.search(r"contrat\w+,? (?:(?:tera|tem|sera|e|perfaz|importa)\b[^.;|]{0,12}|(?:o|a) ?)$", antes)) + bool(re.search(r"\b(?:e|sera|perfaz\w*|importa\w*|corresponde)\b", meio)) + 2 * bool(re.search(r"\banual\b", meio[:40]))
        nota -= 3 * bool(re.search(r"unitari|mensal|\bitem\b|lote|multa|garantia|limite(?! maxim)|ate o valor|hora|inferior|superior|empenho|fianca|caucao|seguro|acrescim|credito|parcelas|\bminimo", meio + ("" if re.match(r" (?:total(?:iz\w+)?|global)\b", meio) else antes)) or re.search(r"garantia|fianca|caucao|\d ?%", t[max(0, p - 110) : p])) + 2 * bool(re.search(r"estimad|adesao|\bata\b|economia|investimento", meio[:80]))
        # "o valor total será pago assim: 50% na assinatura, que corresponde a R$ 126.500,00" é parcela
        nota -= 6 * bool(re.search(r"\d ?% [^;]{0,90}\b(?:corresponde\w*|equivale\w*|ou seja|no valor)\b", meio))
        nota -= (m["q"] == "total" and meio == m["meio"].join((" total", ""))) + 3 * bool(re.match(r"[^;]{0,12}\blote \d", t[m.end() : m.end() + 24]))
        nota -= 2 * bool(m["q"] == "total" and re.search(r"(?:custo|estimativa|estimad[oa]|media|cotac\w+)(?: \w+){0,2} ?$", antes))
        nota -= 6 * bool(re.search(r"observad[oa] o valor|\bmulta\b", meio))
        nota -= 4 * bool(_POR_MES.match(t[m.end() : m.end() + 130]))
        nota -= 6 * bool(re.search(r"\b(?:superior|inferior|acima|abaixo)(?: (?:ao|a|de|do))?(?: valor)?(?: de)? ?$", meio))  # "se for superior a R$ 10 milhões"
        nota += (2 if re.match(r" (?:total |global )?d\w+ (?:presente )?(?:termo de )?(?:contrat|avenca)", meio) else 0) + bool(re.fullmatch(r"(?: total| global)+(?: geral)?(?: do contrato| contratado)? ?[:|]? ?", meio))
        # o aditivo que vem no mesmo arquivo: "fica reajustado o valor total do contrato, passando a ser R$ ..."
        nota -= 6 * bool(re.search(r"\bpassa\w* (?:a ser|a viger|para|de|a vigorar)\b|\b(?:reajustad|repactuad|acrescid|suprimid|aditad)[oa]\b", antes[-45:] + meio))
        # estimativa do termo de referência ou da pesquisa de preços, que vem anexa
        estimativa = bool(re.search(r"\bcusto (?:total )?estimad|\bmedia total|estimad[oa] (?:total )?da contratacao|estimativa (?:prevista|d[eo] (?:preco|valor|custo))", " ".join((antes + " " + meio).split()))) and not re.search(r"\bd?o preco\b(?!.*custo)", antes + meio)
        # teto da lei ou do edital: "as adesões não poderão totalizar mais que R$ 80.000,00"
        nota -= 6 * bool(re.search(r"\bnao (?:\w+ )?(?:totaliz|ultrapass|exced)\w+|\bmais (?:de|que) ?$|\bate o limite", antes[-45:] + meio))
        # "altera-se a cláusula para incluir o valor total de": é o acréscimo do aditivo
        nota -= 6 * bool(re.search(r"\b(?:altera(?:-se)?|incluir|acrescentar|acrescer|passando)\b", antes[-45:] + meio))
        if m.start() > corte and any(x[0] >= 3 for x in notas):
            break
        if n < 100:  # "R$ 0,20 para cada real", preço de item
            continue
        bate = _confere_extenso(t, m.end("v"), n)
        notas.append((nota + bool(bate), -m.start(), n, m.start(), bate))
        if estimativa:
            estimadas.add(m.start())
    if any(n[0] >= 3 and n[3] not in estimadas for n in notas):  # só perde para quem afirma o valor do contrato
        notas = [(n[0] - 4 * (n[3] in estimadas), *n[1:]) for n in notas]
    # entre os que dizem ser o total, o maior: parcela e preço unitário vêm com as mesmas palavras
    melhor = None
    if notas and (alto := max(n[0] for n in notas)) >= 3:
        melhor = max((n for n in notas if n[0] >= max(3, alto - 1)), key=lambda n: n[2])
        # o termo de referência anexo traz a estimativa, sem extenso; a cláusula do contrato traz o valor por extenso
        if melhor[4] is None and (escritos := [n for n in notas if n[0] >= max(3, alto - 1) and n[4]]):
            c = max(escritos, key=lambda n: n[2])
            if abs(melhor[2] / c[2] - round(melhor[2] / c[2])) * c[2] > 0.01 * round(melhor[2] / c[2]):
                melhor = c
    elif estimado := [n for n in notas if n[0] >= 1 and (n[4] or n[4] is None and n[2] >= max(o[2] for o in notas)) and re.search(r"contrat", t[max(0, n[3] - 40) : n[3] + 90]) and not re.search(r"mensal|unitari", t[n[3] : n[3] + 60])]:
        melhor = max(estimado, key=lambda n: (bool(re.match(r"valor (?:total|global)", t[n[3] :])), n[0], n[2]))
        avisos.append("o contrato trata esse valor como estimado: confira")
    elif soltos := [(numero_(m), m.start(), _confere_extenso(t, m.end("v"), numero_(m))) for m in _SOLTO.finditer(t) if not _POR_MES.match(t[m.end() : m.end() + 130])]:
        # nenhum trecho diz "valor total": serve o maior do arquivo, se está escrito também por extenso
        maior = max(soltos)[0]
        if maior >= 100 and (p := next((p for n, p, bate in soltos if n == maior and bate and not re.search(r"multa|garantia|limite|mensal|receita|capital|dispensa|estimad|recuperad", t[max(0, p - 120) : p])), None)):
            melhor = (0, 0, maior, p, True)
            avisos.append("o contrato não diz com todas as letras qual é o valor total: usamos o maior valor escrito por extenso, confira")
    # o último item da tabela não passa na frente da linha de total logo abaixo dele
    if melhor and melhor[4] is not True and (g := _total_geral(t[:corte])) and g[0] > melhor[2] and g[0] >= max((n[2] for n in notas), default=0):
        melhor = (5, 0, *g, None)
    if melhor:  # o escolhido pode ser a parcela: vale o total que é 12 vezes ela, 60 vezes ela
        vezes = lambda n: round(n[2] / melhor[2])
        totais = [n for n in notas if n[4] and 2 <= vezes(n) <= 120 and abs(n[2] - vezes(n) * melhor[2]) < 0.01 * vezes(n) and re.search(r"\b(?:total|global|anual|totaliz\w+)\b", t[max(0, n[3] - 25) : n[3] + 130])]
        melhor = max(totais, key=lambda n: n[2], default=melhor)
        # "R$ 1.289,00 mensais, perfazendo o total anual de 15.468,00": o total vem na mesma frase
        if not totais and (_POR_MES.match(t[melhor[3] :].split(f"{melhor[2]:,.2f}".translate(str.maketrans(",.", ".,")), 1)[-1][:130]) or re.search(r"unitari", t[melhor[3] - 5 : melhor[3] + 60])):
            for m in re.finditer(r"(?<![\d.,])" + _NUM, t[melhor[3] : melhor[3] + 420]):
                v = _numero(m[0])
                k = round(v / melhor[2])
                if 2 <= k <= 120 and abs(v - k * melhor[2]) < 0.01 and re.search(r"\b(?:total|global|anual)", t[melhor[3] + m.start() - 40 : melhor[3] + m.end() + 130]):
                    melhor = (5, 0, v, melhor[3] + m.start(), None)
                    break
    # "abdome total | R$ 551,25" não passa na frente do valor da contratação escrito também por extenso
    if melhor and melhor[4] is not True and 0 < melhor[0] < 5 and (ditos := [n for n in notas if n[0] >= 2 and n[4] and n[2] > melhor[2]]):
        melhor = max(ditos, key=lambda n: n[2])
    if melhor and melhor[4] is not True and 0 < melhor[0] < 5 and any(numero_(m) > melhor[2] for m in _SOLTO.finditer(t) if not re.search(r"multa|garantia|limite|receita|capital|dispensa|estimad|credito|empenho|apolice|seguro", t[max(0, m.start() - 120) : m.start()])):
        melhor = None  # há valor maior no arquivo e nada confirma este: melhor deixar em branco
    if not melhor and ((v := _valor_dificil(t[:corte], notas)) and v[0] >= 1000 or (v := _valor_do_quadro(t[:corte]))):
        melhor = (0, 0, *v, None)
        avisos.append("o contrato não diz com todas as letras qual é o valor total: confira o que lemos")
    if melhor and (por := _por_periodo(t[:corte], melhor[2])):
        melhor = (*melhor[:2], *por[:2], None)
        avisos.append(por[2])
    if melhor and (lotes := _lotes(t[:corte], melhor[2])):
        melhor = (*melhor[:2], lotes[0], melhor[3], None)
        avisos.append(f"o valor é a soma dos {lotes[1]} lotes do contrato: confira")
    if melhor:
        poe("valor", melhor[2], melhor[3])
        if any(_numero(m["v"]) == melhor[2] and re.search(r"\bmensal\b[^.;\d]{0,30}$", t[max(0, m.start() - 60) : m.start()]) for m in _SOLTO.finditer(t)):
            avisos.append("esse mesmo valor aparece no contrato como mensal: confira se é o total")
        if melhor[4] is False:
            avisos.append("no contrato, o valor em número é diferente do valor por extenso: confira qual vale")
        # a cláusula diz um total e a tabela de itens soma outro, quase igual: um dos dois foi digitado errado
        perto = {v for m in _SOMA.finditer(t[:corte]) if (v := _numero(m["v"])) and 0.004 < abs(v - melhor[2]) <= 0.1 * melhor[2]}
        if perto:
            avisos.append(f"em outro trecho o total é R$ {min(perto):,.2f}".translate(str.maketrans(",.", ".,")) + ": confira qual vale")
        # duas cláusulas afirmam o total do contrato e não batem
        firmes = {n[2] for n in notas if n[0] >= max(5, melhor[0] - 1) and n[4]} - {melhor[2]}
        # a parcela que cabe um número inteiro de vezes no total (12 x 2.700 = 32.400) não é outro total
        firmes = {v for v in firmes if not (v < melhor[2] and 2 <= round(melhor[2] / v) <= 120 and abs(round(melhor[2] / v) * v - melhor[2]) < 0.01)}
        firmes = firmes or not perto and _rivais(t[:corte], [n for n in notas if n[3] < corte], melhor)
        if melhor[0] < 8 and melhor[4] is None and t.count(f"{melhor[2]:,.2f}".translate(str.maketrans(",.", ".,"))) < 2 and not any("valor" in a for a in avisos):
            avisos.append("o valor aparece uma vez só no arquivo, sem o extenso que o confirme: confira")
        perto_ = t[max(0, melhor[3] - 200) : melhor[3]]
        if re.search(r"\bnovo (?:periodo|valor)|prorrogacao (?:pelo|por|do) |termo aditivo|\bpassando\b", perto_):
            avisos.append("esse valor está num trecho que fala de prorrogação ou aditivo: confira se é o do contrato original")
        elif re.search(r"\blote ?[:|]* ?(?:r\$ ?)?$", perto_):
            avisos.append("esse valor está escrito como total de um lote: confira se o contrato tem outros")
        if firmes and melhor[0]:
            avisos.append("o arquivo traz mais de um valor total (" + ", ".join(f"R$ {v:,.2f}".translate(str.maketrans(",.", ".,")) for v in sorted(firmes)[:2]) + "): confira qual vale")
    # "Cidade/UF, 12 de maio de 2026": a última do tipo, de preferência com a sigla do estado
    # (o próprio campo "Data da assinatura:" vale como a sigla)
    embutidas = [date.fromisoformat(d) for doc in docs for d in getattr(doc, "assinaturas", ())]
    datas = []
    for m in _LOCAL.finditer(t):
        campo = "assinatura" in m[0]
        if re.search(r"(?<![\d.])\d{1,2}\.\d{1,2}\.\d\d$", m[0]):  # "11.1.20 - efetuar o fornecimento" é número de item
            continue
        # o modelo da AGU acaba em "da Lei nº 14.133/2021" sem ponto, e a cidade vem logo depois
        antes = re.sub(r"(?:d?[ae] )?lei (?:federal )?(?:n\w?[°º.]* ?)?14\.? ?133(?: ?/ ?(?:20)?2[1l]|,? de (?:1\w? de abril de )?2021)?", ". ", t[max(0, m.start() - 75) : m.start()])
        frase = re.split(r"[.;] ", antes[-45:])[-1] + re.sub(_DIA, "", m[0]).replace("data da assinatura", "")
        # "usuário externo, em 27/03/2026, às 10:23": é o carimbo de uma das assinaturas, não a data do fecho
        carimbo = not campo and re.match(r"[ ,.-]{0,3}(?:as |a )?\d{1,2}[:h]\d\d", t[m.end() : m.end() + 14])
        if re.search(r"feira|sabado|domingo", m[0]) and re.search(r"diario|eletronico oficial", t[max(0, m.start() - 90) : m.start()]) or re.match(r"[ |,.-]{0,4}(?:ano\b|edicao|pagina|n[o°º] ?\d)", t[m.end() : m.end() + 14]):
            continue  # cabeçalho do diário oficial
        if (d := _data_de(m.groups()[1:])) and 2015 <= d.year <= 2100 and not carimbo and not _OUTRA.search(frase):
            fecho = bool(re.search(r"igual teor|testemunha|assinad[oa]|assinam|assinatura|de acordo|\bforo\b|lavrad|contratante|contratad", t[max(0, m.start() - 320) : m.start()] + t[m.end() : m.end() + 160]))
            # sem as frases de costume, ainda é o fecho se logo depois vem quem assina
            nomes = re.match(r"[ .]{0,3}(?:_{5}|[^;]{0,90}?\b(?:prefeit[oa]|secretari[oa]|municipio de|diretor|presidente|representante|cpf)\b)", t[m.end() : m.end() + 130]) and re.search(r"\bclausula", t[: m.start()])
            if m["uf"] or fecho or nomes:
                perto = any(0 <= (e - d).days <= 10 for e in embutidas)  # a assinatura digital do arquivo confirma
                final = bool(re.search(r"igual teor|testemunha|lavrad|\bforo\b", t[max(0, m.start() - 320) : m.start()]))
                datas.append((campo * 2 + bool(m["uf"]) + fecho + perto + final, m.start(), d))
    campos = [(m.start(), d) for m in _CAMPO.finditer(t) if (d := _data_de(m.groups())) and 2015 <= d.year <= 2100]
    # campos com datas diferentes: são extratos de vários contratos na página do diário
    datas += [(1 + 3 * (len({d for _, d in campos}) == 1) + any(0 <= (e - d).days <= 10 for e in embutidas), p, d) for p, d in campos]
    if m := _COLUNAS.search(t):
        datas += [(3, m.start(), d)] if (d := _data_de(m.groups()[:6])) else []
    # aditivo e apostilamento no mesmo arquivo, depois do contrato: a data do fecho deles não é a do contrato
    segundo = next((m.start() for m in _ADITIVO.finditer(t) if len(re.findall(r"\bclausula", t[: m.start()])) >= 4 and any(p < m.start() and n >= 3 for n, p, _ in datas)), len(t))
    # data lá na frente é erro de leitura, ou é o fim do contrato
    datas = [(n - 3 * (p > segundo), p, d) for n, p, d in datas if d <= date.today() + timedelta(60)]
    escrita = max(datas) if datas else None
    firme = bool(escrita) and escrita[0] >= 2
    # assinatura eletrônica: o carimbo no texto e a que vem embutida no PDF. Vale a última, que é quando o contrato se forma
    carimbos = {d: m.start() for r in (_ELETRONICA, _ELETRONICA3) for m in r.finditer(t) if (d := _data_de(m.groups()))}
    carimbos |= {d: m.start() for m in _ELETRONICA2.finditer(t) if (d := _data_de((m[3], m[2], m[1], None, None, None)))}
    # na lista de quem assinou só o primeiro carimbo traz "assinado por": os seguintes valem se vêm logo depois
    fim_do_ultimo = {m.end() for r in (_ELETRONICA, _ELETRONICA3) for m in r.finditer(t)}
    for m in _ELETRONICA4.finditer(t):
        if any(0 <= m.start() - f <= 160 for f in fim_do_ultimo) and (d := _data_de(m.groups())) and not re.search(r"emitid|emissao|impress|gerad|validad|consulta|pagina|registro", t[max(0, m.start() - 60) : m.start()]):
            fim_do_ultimo.add(m.end())
            carimbos.setdefault(d, m.start())
    eletronicas = dict.fromkeys(embutidas) | carimbos
    # ano digitado errado no fecho: um ano depois da data escrita é que começa a vigência, ou é que todos assinaram
    trocado = None
    if escrita and (escrita[2].month, escrita[2].day) != (2, 29):
        certa = escrita[2].replace(year=escrita[2].year + 1)
        comecos = {a for m in _DE_ATE.finditer(t) if "vigencia" in t[max(0, m.start() - 60) : m.end()] and (a := _data_de(m.groups()[1:7])) and (b := _data_de(m.groups()[8:])) and a < b}
        if certa in comecos and escrita[2] not in comecos or carimbos and all(0 <= (d - certa).days <= 20 for d in carimbos):
            trocado, escrita = escrita[2], (*escrita[:2], certa)
    # quem publica o arquivo meses depois também assina o PDF: essa não é do contrato
    if firme:
        eletronicas = {d: p for d, p in eletronicas.items() if -5 <= (d - escrita[2]).days <= 45}
    ultima = max(eletronicas) if eletronicas else None
    if escrita and (firme or not ultima):  # a data do fecho é a que o órgão costuma registrar
        poe("assinatura", escrita[2], escrita[1])
        if trocado:
            avisos.append(f"o contrato está datado de {trocado:%d/%m/%Y}, mas o resto do arquivo indica {escrita[2]:%Y}: o ano parece digitado errado, confira a data da assinatura")
        elif ultima and ultima != escrita[2]:
            avisos.append(f"o contrato está datado de {escrita[2]:%d/%m/%Y}, mas a última assinatura eletrônica é de {ultima:%d/%m/%Y}: confira qual o órgão usa para contar o prazo")
        elif embutidas and not ultima:
            avisos.append(f"o texto traz {escrita[2]:%d/%m/%Y}, mas o arquivo foi assinado digitalmente em {max(embutidas):%d/%m/%Y}: confira a data da assinatura")
        elif not ultima:
            avisos.append("a data da assinatura é a escrita no texto: se foi assinado por meio eletrônico, vale a da última assinatura")
    elif ultima:
        out["assinatura"], onde["assinatura"] = ultima, pagina(eletronicas[ultima]) if eletronicas[ultima] is not None else None
        avisos.append("a data da assinatura é a da última assinatura eletrônica do arquivo" + (f"; a primeira é de {min(eletronicas):%d/%m/%Y}" if len(eletronicas) > 1 else ""))
    # nota de empenho e ordem de fornecimento fazem as vezes do contrato (Lei 14.133, art. 95): a data é a da emissão
    if not escrita and len(re.findall(r"\bclausula", t)) < 2 and (m := _ORDEM.search(t[:2500])) and not _NUMERO.search(t[: m.start()]) and not re.search(r"entre si|contratante", t[: m.start()]):
        dias = {d for x in re.finditer(_DIA, t) if (d := _data_de(x.groups())) and 2015 <= d.year <= 2100}
        emitida = next((d for x in _EMISSAO.finditer(t) if (d := _data_de(x.groups())) and 2015 <= d.year <= 2100), dias.pop() if len(dias) == 1 else None)
        if emitida and emitida <= date.today():
            poe("assinatura", emitida, m.start())
            avisos.append("o arquivo é uma nota de empenho ou ordem de fornecimento: usamos a data de emissão no lugar da assinatura, confira")
    ass, contado = out["assinatura"], False  # contado: o prazo corre de outro ato, cuja data não está no contrato
    # a frase que diz "o prazo de vigência é de N" vale mais que outra com vigência e um número de dias
    duras = [m for m in _DURA.finditer(t) if m["n"].strip("0") and (m["u"] != "dias" or int(m["n"].replace(".", "") if m["n"][0].isdigit() else 30) >= 15) and not _NAO_DURA.search(m[0]) and not _JA_DISSE.search(m[0][: m.start("n") - m.start()]) and not re.search(r"apolice|seguro|fianca|encerre a $|(?:impediment\w*|impedid\w*|suspens\w*|inidone\w*)[^.;]*$", t[max(0, m.start() - 50) : m.start()]) and not re.search(r"prazo (?:de|da) execucao(?!.*(?:duracao|vigorara|vigencia))", m[0]) and not (m["u"] == "dias" and "execucao" in m[0] and "contrat" not in m[0])]
    certas = [m for m in duras if re.search(r"(?:\be|\bc|sera|tera\w*|vigorara|vigorando|vigera|duracao|encerramento|extinguindo-se|:|contratual|contrato|contratacao|equivalente ao prazo de entrega|em vigor)(?: (?:vigencia|duracao|validade|(?:o |pelo )?(?:prazo|periodo)))?(?: de| por| em){0,2}(?: ate)? ?$", t[max(0, m.start() - 5) : m.start("n")])]
    depois = next((m for m in certas if _DEPOIS.match(t[m.end() : m.end() + 90])), None)
    duras, certas = ([m for m in x if not _DEPOIS.match(t[m.end() : m.end() + 90])] for x in (duras, certas))
    # "prazo ... de X a Y" sem a palavra vigência pode ser de outra coisa: só vale se nada mais diz o prazo
    dias_de = lambda m: int(_EXTENSO.get(m["n"], m["n"].replace(".", ""))) * (1 if m["u"] == "dias" else 365.25 if m["u"].startswith("ano") else 30.44)
    faixas = []
    for m in _DE_ATE.finditer(t):
        g = m.groups()[1:]
        a, b = _data_de(g[:6]), _data_de(g[7:])
        if a and b and a > b and re.search(r"inicio|a partir", m["entre"]):  # "término em 30/12/2025, com início em 31/12/2024"
            a, b = b, a
        if certas and re.search(r"\b(?:fica\w* |sera |automaticamente )?prorrogad[oa]|\bprorrogar\b", t[max(0, m.start() - 60) : m.start("entre")]):
            continue  # o período é o da prorrogação; a cláusula do contrato diz o prazo original
        if re.search(r"fgts|certid|certific|\bcrf\b", t[max(0, m.start() - 160) : m.end() + 60]) and not re.search(r"vigencia|vigora", m[0]):
            continue
        # contrato de show e de evento vale poucos dias: só com todas as letras, "o prazo de vigência do contrato será de"
        menor = 2 if re.fullmatch(r"[ ,]*(?:a|ate)(?: o dia| dia)? ", m["entre"]) and re.search(r"\bvigencia d\w+ (?:presente |deste )?(?:termo de )?contrat", t[max(0, m.start() - 9) : m.start() + 80]) else 25
        if a and b and menor <= (b - a).days <= 3700 and not re.search(r"\.\s+[a-z]|enquanto|vigencia ate", m["entre"]) and not re.search(r"\blei\b|decreto", t[max(m.start(), m.start("entre") - 60) : m.start("entre")]):
            # um intervalo que contraria o prazo escrito na cláusula de vigência é de outra coisa
            bate = any(abs((b - a).days - dias_de(c)) <= 5 for c in certas)
            # a cláusula conta da assinatura e o intervalo está longe dela, no extrato do diário: é de outro contrato
            if certas and ass and abs(m.start() - certas[0].start()) > 3000 and abs((a - ass).days) > 5 and re.match(r"[^;]{0,60}?\bassinatura\b", t[certas[0].end() : certas[0].end() + 90]):
                continue
            if bate or not (certas or depois) or not m["prazo"] and certas and abs(m.start() - certas[0].start()) < 300:
                faixas.append((not bate, bool(m["prazo"]) and not re.search(r"vigencia|vigora", m[0]), m.start(), a, b))
    if not faixas and not certas:
        for m, g in [(m, m.groups()) for m in _INI_FIM.finditer(t)] + [(m, m.groups()[6:]) for m in _COLUNAS.finditer(t)]:
            a, b = _data_de(g[:6]), _data_de(g[6:])
            if a and b and 2 <= (b - a).days <= 3700:
                faixas.append((True, True, m.start(), a, b))
    if faixas:
        # o diário oficial que vem junto traz a vigência de outros contratos: vale a que começa perto da assinatura
        *_, p, a, b = min(faixas, key=lambda f: (f[0], 0 if not (ass and escrita and escrita[0] >= 3) or -2 <= (f[3] - ass).days <= 35 else 1 if -5 <= (f[3] - ass).days < 0 else 2, *f[1:]))
        poe("inicio", a, p)
        poe("fim", b, p)
    if not out["fim"]:
        # "prazo de execução até 29/01/2027, enquanto a vigência até 10/03/2027": vale a segunda
        ate = next(((m, d) for m in sorted(_ATE.finditer(t), key=lambda m: bool(re.search(r"prazo de execucao", m[0]))) if not re.search(r"\bapolice|\bpremio\b|\bsusep\b|seguradora", t[max(0, m.start() - 160) : m.end() + 120]) and (d := _data_de(m.groups()[:6]) or _data_de(m.groups()[6:])) and (not ass or 1 <= (d - ass).days <= 3700)), None)
        duras = certas or [m for m in duras if m["u"] != "dias" or dias_de(m) >= 30]
        duras = duras or [m for m in _DURA2.finditer(t) if m["u"] != "dias" or int(m["n"]) >= 15][:1]
        if depois and not certas:
            avisos.append(f"o contrato vale por {depois['n']} {depois['u']} além do prazo de execução: calcule o fim da vigência pela data em que a execução termina")
        elif ate and not any(c.end() < ate[0].end() and c.start() >= ate[0].start() - 5 and re.search(r"\. ?\d{1,2}\.\d|entrega|execucao", t[c.end() : ate[0].end()]) for c in certas) and (not certas or ate[0].start() <= certas[0].start() + 200):
            m, d = ate
            poe("fim", d, m.start())
            if ass and not re.search(r"publicacao|ordem de|empenho", m[0]):
                poe("inicio", ass, m.start())
                avisos.append("o contrato diz só até quando vale; o início é a data da assinatura, confira")
        elif duras:
            m = certas[0] if certas else duras[0]
            n = int(_EXTENSO.get(m["n"], m["n"].replace(".", "")))
            mes = m["u"] != "dias"
            n_ = n * (12 if m["u"].startswith("ano") else 1)
            tempo = f"{n} { {'mes': 'mês', 'eses': 'meses'}.get(m['u'], m['u'])} de vigência"
            out["meses" if mes else "dias"] = n_
            # "12 meses, contados de 27 de junho de 2025"
            d = re.match(r"(?:(?!\blei\b|decreto|\bart|\. |\bate\b|" + _FINDA + r")[^;]){0,60}?(?:d[eo]|desde|em)(?: o)?(?: dia)? " + _DIA, t[m.end() : m.end() + 110]) or _INICIA.search(t[m.start() : m.start("n")])
            # "contados da ordem de serviço" ou "da publicação": a assinatura não serve de início
            de = _CONTA.match(t[m.end() : m.end() + 200])
            antes = re.search(r"publicacao|ordem de (?:inicio|servicos?)|autorizacao de fornecimento", t[m.start() : m.start("n")])  # "contado da publicação, com encerramento em 7 meses"
            de = antes[0] if antes else de["o"] if de and not re.search(r"\. (?!\d)", de[0]) else "assinatura"
            if not d and de != "assinatura" and ate and re.match(r"vigencia|vigora|vigera", ate[0][0]):  # outra cláusula de vigência traz a data
                poe("fim", ate[1], ate[0].start())
            elif not d and ass and re.match(r"publica|divulga|portal nacional", de):
                # a publicação vem dias depois da assinatura: contar da assinatura nunca dá prazo maior que o real
                poe("inicio", ass, m.start())
                poe("fim", mais_meses(ass, n_) if mes else ass + timedelta(n_), m.start())
                avisos.append(f"o contrato diz {tempo}, contados da publicação, e a data dela não está no arquivo: calculamos pela assinatura, que vem antes. Troque o início pela data da publicação no PNCP")
            elif not d and de != "assinatura":
                contado = True
                qual = {"divulgacao": "publicação", "portal nacional": "publicação"}.get(de) or re.sub(r"^publica\w+", "publicação", de).replace("inicio", "início").replace("servico", "serviço").replace("execucao", "execução").replace("publicacao", "publicação").replace("autorizacao", "autorização")
                avisos.append(f"o contrato diz {tempo}, contados da {qual}: preencha a data de início que calculamos o fim")
            elif a := (d and _data_de(d.groups())) or ass:
                poe("inicio", a, m.start())
                # "11 meses, encerrando-se em 11 de dezembro de 2026": vale a data escrita
                e = re.match(r"[^;]{0,120}?\b" + _FINDA + r"(?:[^.;\d]{0,20}? (?:em|dia|para)| ate(?: o dia)?|:)? " + _DIA, t[m.end() : m.end() + 200])
                e = _data_de(e.groups()) if e else None
                poe("fim", e if e and e > a else mais_meses(a, n_) if mes else a + timedelta(n_), m.start())
                if not d:
                    avisos.append(f"o contrato diz {tempo}; contamos da data da assinatura, confira se é de outra. Há órgão que encerra um dia antes")
            else:
                avisos.append(f"o contrato diz {tempo}, mas a data de início não foi localizada: preencha o início que calculamos o fim")
            if "limitad" in m[0]:
                avisos.append("esse prazo é o máximo: o contrato pode acabar antes, se o objeto for concluído")
        else:
            d, p, motivo = _sem_prazo(t, ass)
            if d:
                poe("fim", d, p)
                if ass:
                    poe("inicio", ass, p)
            if motivo:
                avisos.append(motivo)
    # o prazo começa na assinatura, a não ser que o contrato diga outra coisa
    if not out["inicio"] and ass and not contado:
        out["inicio"], onde["inicio"] = ass, onde.get("assinatura")
        if not any("início é a data da assinatura" in a for a in avisos):
            avisos.append("o contrato não diz quando a vigência começa: usamos a data da assinatura, confira")
    # só o preço do mês está escrito: o total é ele vezes o prazo
    meses = out["meses"] or (out["dias"] or 1) / 30
    if not out["valor"] and meses >= 2 and meses == int(meses):
        mes = {_numero(m["v"]): m.start() for m in _SOLTO.finditer(t[:corte]) if _confere_extenso(t, m.end("v"), _numero(m["v"])) and (_POR_MES.match(t[m.end("v") : m.end("v") + 130]) or re.search(r"\b(?:valor|preco|pagamento|importancia) mensal\b[^.;\d]{0,60}$", t[max(0, m.start() - 90) : m.start()]))}
        if len(mes) == 1:
            v, p = next(iter(mes.items()))
            poe("valor", round(v * meses, 2), p)
            avisos.append(f"o contrato só diz o preço por mês, R$ {v:,.2f}".translate(str.maketrans(",.", ".,")).replace("mês. R$", "mês, R$") + f": multiplicamos por {int(meses)} meses, confira")
    if out["fim"] and (outro := _outro_fim(t, out["fim"], ass)):
        avisos.append(f"outro trecho do arquivo diz que a vigência vai até {outro:%d/%m/%Y}: confira qual vale")
    if out["fim"] and (m := re.search(r"prorrogad[oa]|prorrogar|prorrogacao d[ea] (?:sua )?vigencia|passando a acrescentar|segue vigente", t[max(0, fim_em - 220) : fim_em + 60])) and not re.search(r"podera|podendo|permitid|admitid", t[max(0, fim_em - 260) : fim_em + 60]):
        avisos.append("a vigência que lemos vai até a data de uma prorrogação, e não a do contrato original: confira")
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
    return {**{k: v.isoformat() if isinstance(v, date) else v for k, v in out.items()}, "onde": onde, "avisos": avisos, **{n: {k: v for k, v in duvidas(avisos, r).items() if out[k]} for n, r in (("duvidas", False), ("notas", True))}, "cnpjs": list(dict.fromkeys(filter(None, (cnpj_valido(m[0]) for m in _CNPJ.finditer(t)))))[:12]}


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
