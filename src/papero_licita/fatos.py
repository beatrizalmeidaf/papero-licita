"""Datas, valores, prazos e percentuais lidos por regra, e o choque entre eles: edital × termo
de referência × anexos × dados publicados no PNCP."""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import combinations

from .modelo import Clausula, Documento, dobrar

MESES = {
    m: i
    for i, m in enumerate(
        "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(),
        1,
    )
}
# ano de dois dígitos só com barra ("12.3.15." é número de item), e ano cortado pelo PDF ("17/07/202") não vale
_DATA = r"(?<![\d.])(\d{1,2})[/.](\d{1,2})(?:[/.](\d{4})|/(\d{2}))(?!\d)|(\d{1,2})o? de ([a-z]+) de (\d{4})"
_VALOR = r"r\$ ?:? ?(\d{1,3}(?:\.\d{3})*,\d{2,4}|\d+,\d{2}|\d{1,3}(?:\.\d{3})+(?:\.\d{2}(?!\d))?)"
_PRAZO = (
    r"(\d{1,4})(?:\.?o\b)? ?(?:\([^)]{2,40}\) ?)?(dias? uteis|dia util|dias? corridos|dias?|horas?|mes(?:es)?|anos?)"
)
_PCT = r"(\d{1,3}(?:,\d{1,4})?) ?%"

# fato: (nome, rótulo, espécie, distância máxima, vetos na cláusula)
FATOS = {
    "sessao": ("Data da sessão pública", r"(data (da|de) (sessao|abertura)|abertura (d[ae] se[sc]s?ao|das propostas|do certame)|sessao publica|inicio da (sessao|disputa))[^.;]{0,60}?", "data", r"recurso|prorrog|impugna"),
    "valor_total": ("Valor total estimado", r"(?:(valor|custo) (total |global |maximo |estimado )*(estimado|maximo|total|orcado|global d[aeo] (objeto|obra|contratacao|licitacao)|da contratacao|da licitacao|de referencia)|preco (global )?maximo|orcamento (global |total )?(estimado|basico|de referencia))[^;]{0,90}?", "valor", r"multa|\bitem\b|itens|unitario|unidade|mensal|lote|grupo|homologad|ultrapass|superior a|inferior a|sem (material|bdi)|parametro|programa de integridade|(licitacao|contratacao|orcado|estimado) ?= ?r\$|\bexemplo|administracao ?= ?r\$|implica n[oa]"),
    "prazo_entrega": ("Prazo de entrega", r"(prazo (maximo )?(de|para|da) ?a? ?(execucao/entrega|entrega|fornecimento)|entreg(a|ue|ues)[^.;]{0,40}no prazo)[^.;]{0,80}?", "prazo", r"substitu|recurso|proposta|amostra|descritivo|catalogo|document|atestado|irregularidade|regularizad|ocorrencias|recebimento provisorio|entrega imediata|antes do venc|garantia|habilita|recusad|refeit|defeito|propostas|recolhid|empregados"),
    "prazo_pagamento": ("Prazo de pagamento", r"(pagamento[^.;]{0,60}(prazo|ate|em ate)|pagamentos? (sera|serao)[^.;]{0,130}\bate o\b|prazo (de|para) (o )?pagamento)[^.;]{0,60}?", "prazo", r"nao pagamento|para (a )?apresentacao d|comprovantes? de pagamento|prazo (maximo )?(de|para) execucao|multa|penalidade|em favor d[aeo]|rescindir|rescis|nao efetuar|requerid|fica obrigad|suspens|atraso|regulariz|reten|juros|correcao|fiador|diarias|garantia|indisponibilidade|insuficiente|debitos trabalhistas|verbas|salari"),
    "prazo_execucao": ("Prazo de execução da obra ou do serviço", r"prazo (maximo |total |global |previsto |estimado )*(de|para|da) (a )?(execucao|conclusao)[^.;]{0,90}?", "prazo", r"confund|consorcio|multa|prorrog|inici|parcial|etapa|\bfase|parcela|correc|corrig|refaz|recebimento|garantia|atras|vigencia|proposta|recurso|document|substitu|reparo|entrega|horas|ultrapass|(men|superi|inferi)or|suspens|complexidade|atestad|concessionaria"),
    "validade_proposta": ("Validade da proposta", r"(validade (minima )?(da|das|de) propostas?|propostas?[^.;]{0,30}validade)[^.;]{0,60}?", "prazo", r"produto|garantia d[ae]|renovar|prorroga(cao|r) d[oa]"),
    "vigencia_contrato": ("Vigência do contrato", r"(vigencia (d[oa] )?(presente )?(contrat\w+|contratacao)|contrato (tera|vigorara)[^.;]{0,30}?)[^.;]{0,60}?", "prazo", r"durante a vigencia|ata de registro|garantia|minimo de antecedencia"),
    "vigencia_ata": ("Vigência da ata de registro de preços", r"(vigencia|validade) da ata[^.;]{0,60}?", "prazo", r"\bcontrato\b[^.;]*vigencia"),
    "garantia_execucao": ("Garantia de execução", r"garantia (de execucao|contratual|da contratacao)[^.;]{0,120}?", "pct", r"multa|adicional|inexeq"),
    "impugnacao": ("Prazo para impugnar", r"impugna\w*[^.;]{0,120}?(ate)[^.;]{0,20}?", "prazo", r"respo(sta|nd)|decidi|julgar"),
}  # fmt: skip
_ESP = {"data": _DATA, "valor": _VALOR, "prazo": _PRAZO, "pct": _PCT}
PADROES = {k: re.compile(v[1] + "(?:" + _ESP[v[2]] + ")") for k, v in FATOS.items()}
VETOS = {k: re.compile(v[3]) for k, v in FATOS.items()}
# assunto da cláusula inteira que descarta o fato, mesmo longe do número
VETO_CLAUSULA = {
    "sessao": re.compile(
        r"impugna|esclareciment|dias? (uteis )?antes|reabertura|anteriormente|retomad|remarcad|\bsorteio\b|foi publicad|a partir da divulgacao"
    ),
    "vigencia_contrato": re.compile(
        r"acrescid[oa] de (mais )?\d+ ?(\([^)]*\) )?dias (uteis |corridos )?(para|apos)|vigencia (contratual )?acrescid|vigencia de execucao|reajustamento dos precos sera concedido|transferencia (final )?de conhecimento|transicao contratual|recebimento (definitivo|provisorio)|fiscais|extint|extincao antecipada|antes do termino|findo|encerrad|ultrapass|apos o termino|entrega parcelada|\bmais \d+|prazo de execucao"
    ),
    "prazo_pagamento": re.compile(r"\bapolices?\b|pagamento d[eo]s? premio|incorrera em multa|pagamento a prazo|\bescritura\b|titulos? de capitalizacao|seguradora|fiador|sinistro|incorrec|reapresenta|pagamentos? a fornecedor|\bboleto"),
    "vigencia_ata": re.compile(r"podera alcancar|mediante prorrogacao|prestar as informacoes|solicitacao|convocac"),
    "prazo_entrega": re.compile(r"para entrega imediata|projeto (basico|executivo) devera ser entregue|complexidade|entrevistas|primeira entrega|entrega do grupo|excepcionalmente|comprovacao de que trata|mediante o preenchimento|antecedencia"),
    "impugnacao": re.compile(r"\d horas do dia|exequi|diligencia|elementos concretos"),
    "valor_total": re.compile(
        r"\bcontratada: ?\w|venceu a licitacao|anteprojeto|data de assinatura|valor total da ata de registro|\bcotas?\b|reservad[oa]|\bpca\b|plano de contratacoes|planejamento preliminar|80\.000,00|multa|localidade|compromisso|contratado em \d|rescindido em \d|pesquisa de precos|mobilizacao|adjudicad|mediana|empresas? vencedora|custo total de propriedade|por (item|lote)\b|preliminar de|estimado preliminar|correspondente a [\d.,]+ ?%|atual do contrato|sendo fornecedor|% ?(\([^)]{0,40}\) )?d[oe] (valor (global|total|estimado|maximo)|total)|\bindividual\b|(grande|medio|menor|pequeno) vulto|\bblocos?\b|planejad[oa] acumulad|\bsinapi\b"
    ),
}
# ETP, avisos e diários citam outros valores e outras licitações: ficam de fora
FONTES = {"edital", "termo_referencia", "minuta_contrato", "minuta_arp"}


# atas, decisões e respostas que o nome do arquivo não denuncia: falam do que já aconteceu
JA_ACONTECEU = re.compile(
    r"mensagem (do )?pregoeiro|\bata (da|de) (sessao|realizacao)|termo de (adjudicacao|homologacao|julgamento)|empresas? vencedora"
    r"|impugnacao ao edital|pedido de impugnacao|impugnante|valor total adjudicado"
)


def _depois_da_publicacao(d: Documento) -> bool:
    """O começo do documento diz que é ata, adjudicação ou impugnação, ou ele é um chat da sessão."""
    inicio = dobrar(" ".join(c.texto for c in d.clausulas[:8]))[:400]
    if re.search(r"\b(edital de|preambulo|torna publico)", inicio):
        return False
    return (
        bool(JA_ACONTECEU.search(inicio))
        or sum("mensagem pregoeiro" in dobrar(c.texto) for c in d.clausulas) > 3
    )


@dataclass
class Fato:
    fato: str
    valor: object
    dito: str
    clausula: Clausula
    tipo_doc: str
    somado: int = 0  # o edital não escreve o total: é a soma de tantas linhas da tabela de itens
    duvida: str = ""  # outro valor que o edital diz com quase a mesma clareza, ou "sim" quando a frase é fraca

    def janela(self, n: int) -> str:
        """Trecho literal da cláusula em volta do valor lido, com até `n` caracteres."""
        texto, t = self.clausula.texto, dobrar(self.clausula.texto)
        if len(texto) <= n:
            return texto
        fim = (max(0, t.find(self.dito)) + len(self.dito)) * len(texto) // max(1, len(t))
        a = min(max(0, fim - n * 2 // 3), len(texto) - n)
        a = texto.find(" ", a) + 1 if a else 0
        b = texto.rfind(" ", a, a + n) if a + n < len(texto) else len(texto)
        return texto[a:b]


_CORTADO = re.compile(r"(?<!,\d\d)[ _,']{0,3}\|? ?,? ?\d\d\b(?! ?(?:%|\w))")


# o que se entrega no prazo é amostra ou papel, e não o objeto
_NAO_E_O_OBJETO = re.compile(r"\bamostras?\b|descritivo|catalogo|atestado de|seguintes documentos")


# proposta que o fornecedor mandou para a pesquisa de preços, juntada aos anexos
_COTACAO = re.compile(r"((esta|a) proposta (tem|e valida)|^(\d[\d.]* ?)?(proposta com validade de|validade da proposta:))[^.;\d]{0,30}(\d|[12]\d|30) ?(\([^)]*\) ?)?dias")


def _norma(especie: str, trecho: str):
    # "9 0 (noventa)": o PDF separa os algarismos; só junta quando o extenso vem logo depois
    trecho = re.sub(r"(?<![\d.,/])(\d) (\d)(?= ?\()", r"\1\2", trecho)
    ms = list(re.finditer(_ESP[especie], trecho))
    if not ms:
        return None
    g = ms[-1].groups()
    if especie == "data":
        d, m, a = (g[0], g[1], g[2] or g[3]) if g[0] else (g[4], MESES.get(g[5] or ""), g[6])
        if not m or not (1 <= int(d) <= 31 and 1 <= int(m) <= 12):
            return None
        a = int(a) + (2000 if int(a) < 100 else 0)
        return f"{a:04}-{int(m):02}-{int(d):02}"
    if especie == "valor":
        n = re.sub(r"\.(\d{2})$", r",\1", g[0])  # "825.047.84": ponto no lugar da vírgula
        return round(float(n.replace(".", "").replace(",", ".")), 2)
    if especie == "pct":
        return float(g[0].replace(",", "."))
    n, u = int(g[0]), g[1]
    if u.startswith("ano"):
        return (12 * n, "meses")
    if u.startswith("mes"):
        return (n, "meses")
    if u.startswith("hora"):
        return (n, "horas")
    return (n, "dias úteis" if "util" in u or "uteis" in u else "dias")


_ORDINAL = re.compile(r"\d\.?o\b ?(\([^)]*\) ?)?dias?( util| uteis| corridos?)?$")


def extrair(docs: list[Documento]) -> list[Fato]:
    out = []
    for d in docs:
        if d.igual_a or d.tipo not in FONTES or _depois_da_publicacao(d):
            continue
        for n, c in enumerate(d.clausulas):
            t = dobrar(c.texto)
            if n and d.clausulas[n - 1].pagina == c.pagina and re.match(r"r\$ ?[\d.]+,\d\d(?!\d)", t) and re.fullmatch(r"\D{0,60}(estimad|contratacao|licitacao|maxim|referencia|orcad)\D{0,30}", antes := dobrar(d.clausulas[n - 1].texto)):
                t = f"{antes} {t}"  # na capa, "VALOR TOTAL DA CONTRATAÇÃO" numa linha e o valor na outra
            nega = n and re.search(r"nao se confunde com[^.;]{0,12}$", dobrar(d.clausulas[n - 1].texto))
            for k, p in PADROES.items():
                if nega and k == "prazo_execucao":
                    continue  # "a vigência, que não se confunde com o / prazo de execução, é de 12 meses"
                if k == "validade_proposta" and _COTACAO.search(t):
                    continue
                m = p.search(t)
                # "até o 30º dia após o ateste" é prazo de pagamento; "1º dia útil" e "15º dia do mês" não são prazo
                if m and _ORDINAL.search(m.group(0)) and (k != "prazo_pagamento" or re.match(r" ?(util )?(do|de cada) mes|[^.;]{0,20}mes (sub)?seguinte|[^.;]{0,20}mes subsequente", t[m.end():])):
                    continue
                if k in VETO_CLAUSULA and VETO_CLAUSULA[k].search(t):
                    continue
                # condição própria de um lote ou item, e prazo de prorrogação, não são o fato geral
                if (
                    m
                    and FATOS[k][2] == "prazo"
                    and (
                        re.search(r"\blotes? \d|\bitens \d{1,3}(?![\d.]*\d)", t)
                        or "prorrog" in m.group(0)
                    )
                ):
                    continue
                if not m or VETOS[k].search(t[max(0, m.start() - 60) : m.end() + 30]) or k == "prazo_entrega" and _NAO_E_O_OBJETO.search(t[m.end() : m.end() + 110]):
                    continue
                if re.search(r"[☐□]|\( ?\)", c.texto) and re.search(r"[☒☑■✓✔]|\( ?[xX] ?\)", c.texto) and k != "valor_total":
                    continue  # opções de formulário: o número lido pode ser o da que não foi marcada
                if "[" in m.group(0) or FATOS[k][2] == "valor" and _CORTADO.match(t, m.end()):
                    continue  # "[indicar o prazo, limitado a 5 anos]" é o modelo, e "30.148, | 99" é um número partido
                v = _norma(FATOS[k][2], m.group(0))
                if isinstance(v, tuple) and not v[0]:
                    continue
                if k == "prazo_entrega" and isinstance(v, tuple) and v[1] == "meses" and "ata" in t:
                    continue  # duração da ata, não prazo de cada entrega
                if k.startswith("vigencia") and isinstance(v, tuple) and v[1] == "horas":
                    continue
                if v is not None and v != 0.0:
                    out.append(Fato(k, v, m.group(0)[-160:], c, d.tipo))
    return out


def _igual(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) < 0.005
    if isinstance(a, tuple) and isinstance(b, tuple) and {a[1], b[1]} == {"dias", "meses"}:
        dias = lambda x: x[0] * (30 if x[1] == "meses" else 1)
        return abs(dias(a) - dias(b)) <= max(5, dias(a) * 0.02)
    if isinstance(a, tuple) and isinstance(b, tuple) and {a[1], b[1]} == {"dias", "horas"}:
        horas = lambda x: x[0] * (24 if x[1] == "dias" else 1)
        return horas(a) == horas(b)
    return a == b


def _sem_parcelas(valores: list) -> list:
    """Tira os valores que, somados, dão o maior deles: são os lotes do total."""
    if len(valores) < 3:
        return valores
    maior = max(v for v, _ in valores)
    partes = [x for x in valores if x[0] != maior][:10]
    for n in range(len(partes), 1, -1):
        for c in combinations(partes, n):
            if abs(sum(v for v, _ in c) - maior) < 0.02:
                return [x for x in valores if x not in c]
    return valores


def _gravidade(valores: list, difere) -> str:
    """Diferença de valor abaixo de 0,1% costuma ser arredondamento: fica, mas no fim da lista."""
    vs = [v for v, _ in valores if isinstance(v, float)] + (
        [difere] if isinstance(difere, float) else []
    )
    return "baixa" if len(vs) > 1 and max(vs) - min(vs) <= 0.001 * max(vs) else "alta"


def _da_pncp(meta: dict | None) -> dict:
    """O que a contratação publicada diz, nos mesmos termos."""
    c = (meta or {}).get("contratacao", meta or {})
    out = {}
    if (c.get("valorTotalEstimado") or 0) > 1:  # R$ 0,01 ou R$ 1,00 é preenchimento de quem não quis informar
        out["valor_total"] = float(c["valorTotalEstimado"])
    datas = [
        str(c[k])[:10] for k in ("dataEncerramentoProposta", "dataAberturaProposta") if c.get(k)
    ]
    if datas:
        out["sessao"] = datas
    return out


def _sem_faixas(valores: list) -> list:
    """Três prazos diferentes na mesma página são a tabela de prazos por tipo de serviço, não uma divergência."""
    paginas: dict[tuple, set] = {}
    for n, (_, fl) in enumerate(valores):
        for f in fl:
            paginas.setdefault((f.clausula.doc, f.clausula.pagina), set()).add(n)
    faixas = set().union(*(ns for (_, p), ns in paginas.items() if p and len(ns) > 2))
    return [x for n, x in enumerate(valores) if n not in faixas]


# "VALOR TOTAL | R$ 6.007,13": linha de tabela que não diz de que é o total
_LINHA_DE_TABELA = re.compile(r"^(valor|custo) (total|global) ?\|")


def _sem_linhas_soltas(valores: list, publicado: float | None) -> list:
    """O total de uma linha de tabela pode ser de uma etapa ou composição: só conta se estiver perto do total declarado."""
    solta = lambda fl: all(_LINHA_DE_TABELA.search(f.dito) for f in fl)
    ditos = [v for v, fl in valores if not solta(fl)] + ([publicado] if publicado else [])
    return [(v, fl) for v, fl in valores if not solta(fl) or not ditos or any(0.5 * w <= v <= 2 * w for w in ditos)]


# "valor total de R$ X", sem dizer estimado, máximo ou da contratação: pode ser de outra obra, do repasse ou do piso
_SO_TOTAL = re.compile(r"^(valor|custo) total(?! (global|estimado|maximo|orcado|d[aeo] (contratacao|licitacao|objeto|obra|presente|referencia)))")


def _sem_outros_totais(valores: list, publicado: float | None) -> list:
    """Com o total da licitação já declarado, o "valor total" sem qualificação só conta se estiver a até 15% dele."""
    fraco = lambda v, fl: not (publicado and abs(v - publicado) < 0.005) and all(_SO_TOTAL.search(f.dito) and "estima-se" not in dobrar(f.clausula.texto) for f in fl)
    firmes = [v for v, fl in valores if not fraco(v, fl)]
    return [(v, fl) for v, fl in valores if not fraco(v, fl) or not firmes or any(abs(v - w) <= 0.15 * w for w in firmes)]


def _soma_ou_mensal(pub: float, valores: list) -> bool:
    """O publicado é a soma do valor lido com outro da mesma frase (repasse e contrapartida), ou o valor mensal vezes os meses."""
    for v, fl in valores:
        for f in fl:
            t = dobrar(f.clausula.texto)
            outros = [_norma("valor", m.group(0)) for m in re.finditer(_VALOR, t)]
            if any(o and abs(v + o - pub) < 0.02 for o in outros) or "mensa" in t and any(abs(v * k - pub) < 0.02 * k for k in (6, 12, 24, 30, 36, 48, 60)):
                return True
    return False


def _sem_derivados(valores: list) -> list:
    """Valor mensal (1/12), valor de um ano no contrato de vários e percentual sobre o estimado (10% ou 5%, de
    patrimônio e garantia) são contas sobre o total, não outro total."""
    vs = [v for v, _ in valores]
    return [
        (v, fl)
        for v, fl in valores
        if not any(abs(v * k - w) <= 0.01 * k for w in vs if w > v for k in (2, 3, 4, 5, 10, 12, 20, 24, 30, 36, 48, 60))
    ]


def _nivel(fato: str, valores: list) -> str:
    """`principal`: valor total, ou o mesmo número em unidades diferentes (30 dias × 30 dias úteis).
    `conferir`: os outros prazos e datas, em que dois valores costumam ser de coisas diferentes."""
    if fato == "valor_total":
        return "principal"
    vs = [v for v, _ in valores]
    if len(vs) > 1 and all(isinstance(v, tuple) for v in vs) and len({v[0] for v in vs}) == 1:
        return "principal"
    return "conferir"


def _cita_o_publicado(valor: float, fs: list[Fato]) -> bool:
    """"UFC: R$ 1.401.365,37; UFC e participantes: R$ 1.560.178,23": o total publicado está na mesma frase da parcela."""
    inteiro = f"{int(valor):,}".replace(",", ".")
    return valor >= 1000 and any(re.search(rf"(?<![\d.]){re.escape(inteiro)}(?![\d.])", f.clausula.texto) for f in fs)


def _limite_e_o_do_pncp(dia: str, fs: list[Fato]) -> bool:
    """O PNCP publica o fim das propostas. Se o edital diz a mesma data ao lado da que lemos como sessão, os dois batem."""
    for f in fs:
        for m in re.finditer(_DATA, dobrar(f.clausula.texto)):
            if dia == _norma("data", m.group(0)):
                return True
    return False


def contradicoes(docs: list[Documento], pncp: dict | None = None) -> list[dict]:
    """Só a versão mais nova de cada documento entra: o que mudou entre versões é assunto de
    `retificacao`. Um mesmo fato com valores diferentes. É sempre para revisar: pode ser contradição, ou
    dois itens/lotes com condições próprias."""
    from .retificacao import versoes

    velhas = {a.nome for a, _ in versoes(docs)}
    docs = [d for d in docs if d.nome not in velhas]
    grupos: dict[str, list[Fato]] = {}
    for f in extrair(docs):
        grupos.setdefault(f.fato, []).append(f)
    oficial = _da_pncp(pncp)
    out = []
    for k, fs in grupos.items():
        valores: list[tuple[object, list[Fato]]] = []
        for f in fs:
            for v, lista in valores:
                if _igual(v, f.valor):
                    lista.append(f)
                    break
            else:
                valores.append((f.valor, [f]))
        difere = None
        if k == "sessao" and k in oficial and _limite_e_o_do_pncp(oficial[k][0], fs):
            oficial.pop(k)
        if k == "valor_total" and k in oficial and not any(int(v) == int(oficial[k]) for v, _ in valores) and _cita_o_publicado(oficial[k], fs):
            oficial.pop(k)
        if k == "valor_total" and k in oficial and _soma_ou_mensal(oficial[k], valores):
            oficial.pop(k)
        if k == "sessao" and k in oficial:  # "30/04/20 0226": ano que o PDF quebrou
            valores = [(v, fl) for v, fl in valores if int(v[:4]) >= int(oficial[k][0][:4]) - 1]
            if not valores:
                continue
        if k in oficial:
            pub = oficial[k]
            if not any(
                v in pub if isinstance(pub, list) else abs(v - pub) < 0.005 for v, _ in valores
            ):
                difere = pub
            # parcelas (por dotação, por lote) que somam o total publicado não se contradizem
            if (
                k == "valor_total"
                and len(valores) > 1
                and abs(sum(v for v, _ in valores) - pub) < 0.005
            ):
                continue
        if FATOS[k][2] == "prazo":
            valores = _sem_faixas(valores)
            if k == "prazo_entrega" and len(valores) > 3:
                continue  # cada produto com o seu prazo
        if k == "valor_total":
            # preço de um item, não total: menos de 1% do maior valor, ou do publicado
            maior = max([v for v, _ in valores] + [difere or 0.0])
            valores = [(v, fl) for v, fl in valores if v >= maior / 100]
            if not valores:
                continue
            valores = _sem_derivados(_sem_parcelas(_sem_outros_totais(_sem_linhas_soltas(valores, _da_pncp(pncp).get(k)), _da_pncp(pncp).get(k))))
            if not valores:
                continue
        if k == "prazo_execucao":
            # quinze dias num contrato de trinta meses é o prazo de um serviço, não o da obra
            dias = lambda v: v[0] * (30 if v[1] == "meses" else 1)
            maior = max(dias(v) for v, _ in valores) if valores else 0
            valores = [(v, fl) for v, fl in valores if dias(v) >= maior / 6]
        if len(valores) < 2 and difere is None:
            continue
        out.append(
            {
                "fato": k, "nome": FATOS[k][0], "situacao": "revisar",
                "valores": [
                    {"valor": v, "fontes": [{**f.clausula.citar(f.janela(300)), "contexto": f.janela(900)} for f in fl[:4]]}
                    for v, fl in valores
                ],
                "pncp": difere,
                "gravidade": _gravidade(valores, difere),
                "nivel": _nivel(k, valores),
                "entre_documentos": len({f.clausula.doc for f in fs}) > 1 and len(valores) > 1,
            }
        )  # fmt: skip
    return sorted(out, key=lambda a: (a["nivel"] != "principal", a["gravidade"] == "baixa"))


MODELO = re.compile(
    r"\[(?:indicar|inserir|preencher|descrever|informar|citar|especificar)[^\]]{0,120}\]|\((?:descri[cç][aã]o do objeto|indicar [^)]{3,60})\)",
    re.IGNORECASE,
)


def campos_em_branco(docs: list[Documento]) -> list[dict]:
    """Instrução de modelo que foi publicada sem preencher ("[indicar o prazo]") no edital ou
    no termo de referência. Minutas têm lacunas de propósito e ficam de fora."""
    return [
        {"campo": m.group(0), "situacao": "revisar", "fonte": c.citar(c.texto[:300])}
        for d in docs
        if d.tipo in ("edital", "termo_referencia") and not d.igual_a
        for c in d.clausulas
        if (m := MODELO.search(c.texto))
        and not re.search(r"minuta|modelo|declara|\bata\b|contrato", dobrar(c.secao))
        # opção não marcada de formulário e qualificação das partes, que se preenche na assinatura
        and not re.search(
            r"[☐□]|(?i:especificar:|x{3}|n{4}|neste ato representad|domic[ií]lio na|contrato n)",
            c.texto,
        )
    ]


# "16.11.3. Anexo III – Minuta de Ata de Registro de Preços": número e título, numa lista
ANEXO = re.compile(
    r"\banexo ([ivxl]{1,6}|\d{1,2}) ?[-–—:.)] ?([a-z][^;]{5,90}?)(?=;|\(|(?<!\bart)\.(?: |$)| anexo |$)"
)
TIPO_DO_TITULO = {
    "termo de referencia": "termo_referencia", "projeto basico": "termo_referencia", "estudo tecnico": "etp",
    "contrato": "minuta_contrato", "registro de precos": "minuta_arp",
}  # fmt: skip
VAZIAS = {
    "de",
    "da",
    "do",
    "das",
    "dos",
    "e",
    "a",
    "o",
    "para",
    "modelo",
    "minuta",
    "copia",
    "com",
    "em",
    "no",
    "na",
}


def _raizes(t: str) -> set[str]:
    """Palavras do título sem o plural: "item(ns)", "itens" e "item" são a mesma."""
    t = re.sub(r"\((?:n?s|es|oes|is)\)", "", t)
    return {re.sub(r"(?<=[a-z]{3})s$", "", re.sub(r"ns$", "m", w)) for w in re.findall(r"[a-z]{2,}", t) if w not in VAZIAS}


def _so_na_lista(cs: list[Clausula]) -> set[int]:
    """Posições em que o parágrafo é uma linha da lista de anexos: há outro anexo, com título, logo acima ou abaixo."""
    ks = [i for i, c in enumerate(cs) if ANEXO.match(dobrar(c.texto).lstrip("•-–;. \t0123456789)"))]
    return {k for i, j in zip(ks, ks[1:]) if j - i <= 2 for k in range(i, j + 1)}


# como abre um modelo ou uma minuta; "DA PROPOSTA FINANCEIRA" é a seção do edital que trata do assunto
_ABRE_MODELO = re.compile(r"^\W*(anexo\b.{0,45}?\W)?(modelo|minuta|termo de contrato|contrato|proposta|carta|ata|declaracao|formulario|planilha)\b(?!.*\b(sera|serao|devera|deverao|deve)\b)")


def anexos_ausentes(docs: list[Documento]) -> list[dict]:
    """Anexos que o edital lista, com número e título, e cujo título não abre nenhum trecho
    nem dá nome a nenhum arquivo do pacote. Citação sem título não gera alerta."""
    romano = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10,
              "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15, "xvi": 16, "xvii": 17, "xviii": 18}  # fmt: skip
    listados: dict[int, tuple[str, Clausula, tuple]] = {}
    lugares: list[tuple] = []
    aberturas: list[tuple[tuple, set[str], bool, bool | str]] = []
    titulos: list[tuple[tuple, int]] = []  # "ANEXO IV" no começo de um trecho, ou no nome do arquivo
    for d in docs:
        nome = dobrar(d.nome).replace("_", " ").replace("-", " ")
        aberturas.append(((d.nome, 0), _raizes(nome), True, True))
        titulos += [
            ((d.nome, 0), int(n) if n.isdigit() else romano.get(n, 0))
            for n in re.findall(r"\banexo ([ivxl]{1,6}|\d{1,2})\b", nome)
        ]
        # Word, ODT e RTF não têm página: o lugar da lista são os próprios parágrafos dela
        sem_pagina = not any(c.pagina for c in d.clausulas)
        na_lista = _so_na_lista(d.clausulas) if sem_pagina else set()
        for i, c in enumerate(d.clausulas):
            t = dobrar(c.texto)
            onde = (d.nome, ("lista" if i in na_lista else "corpo") if sem_pagina else c.pagina)
            aberturas.append((onde, _raizes(t[:140]), len(t) < 160, bool(_ABRE_MODELO.search(t[:140])) or t[:60]))
            if m := re.search(
                r"^\W*anexo ([ivxl]{1,6}|\d{1,2})\b(?! (?:d[aeo]|deste|desta)\b)|(?<!no )(?<!do )(?<!conforme )(?<!\()\banexo ([ivxl]{1,6}|\d{1,2})$",
                t,
            ):
                n = m.group(1) or m.group(2)
                titulos.append((onde, int(n) if n.isdigit() else romano.get(n, 0)))
            if re.match(r"\W*termo de referencia\b", t):
                titulos += [(onde, k) for k, (nome_k, *_) in listados.items() if nome_k.startswith("termo de referencia")]
            if (
                c.confiavel
                and d.tipo == "edital"
                and not d.igual_a
                and "instrucao normativa" not in t
            ):
                for n, titulo in ANEXO.findall(t):
                    k = int(n) if n.isdigit() else romano.get(n)
                    if k and _raizes(titulo) and not re.search(r"^(anexo|(minuta d[eo] )?edital)\b|\.(p|pd|pdf|docx?|xlsx?)$", titulo):
                        if k not in listados:
                            lugares.append(onde)
                        listados.setdefault(k, (titulo.strip(), c, onde))
    tipos = {d.tipo for d in docs}
    # página com um anexo só é o próprio anexo (título); a lista traz dois ou mais
    listas = {p for p in lugares if lugares.count(p) > 1 and p[1] != "corpo"}
    listados = {k: v for k, v in listados.items() if v[2] in listas}
    out = []
    for k, (titulo, c, _) in sorted(listados.items()):
        chave = [w for w in re.findall(r"[a-z]{2,}", re.sub(r"\((?:n?s|es|oes|is)\)", "", titulo)) if w not in VAZIAS][:3]
        chave = _raizes(" ".join(chave))
        if any(
            x in titulo.replace("termo referencia", "termo de referencia") and y in tipos
            for x, y in TIPO_DO_TITULO.items()
        ):
            continue
        # a própria lista (e a página seguinte, se ela continua) não conta como presença
        if any(n == k and onde not in listas for onde, n in titulos):
            continue
        modelo = bool(re.match(r"(modelo|minuta)\b", titulo))
        nu = re.sub(r"^(modelo|minuta) (?:d[aeo]s? )?", "", titulo)[:25]
        if any(chave <= w and (curto or onde[1] != "corpo") and (not modelo or abre is True or abre.lstrip(" -.").startswith(nu)) for onde, w, curto, abre in aberturas if onde not in listas):
            continue
        p = dobrar(c.texto).find(titulo)  # com acento e maiúsculas, quando a posição coincide
        bonito = c.texto[p : p + len(titulo)] if p >= 0 and dobrar(c.texto[p : p + len(titulo)]) == titulo else titulo
        out.append({"anexo": k, "titulo": bonito, "situacao": "revisar", "citado_em": c.citar()})
    return out


_OBJETO = re.compile(
    r"\bobjeto\b(?:\s+(?:d[aeo]st?[ae]?|d[ao]|a|o|presente|deste|desta|licita[çc][ãa]o|certame|preg[ãa]o|eletr[ôo]nic[oa]|presencial|concorr[êe]ncia|dispensa|edital|instrumento|termo|de|refer[êe]ncia|contrata[çc][ãa]o|procedimento|aviso|direta|licitat[óo]rio|processo|credenciamento|chamamento|p[úu]blico)\b)*"
    r"\s*(?:[:–-]|,?\s*(?:é|e(?! que\b)|ser[áa]|consiste|constitui|compreende|visa|refere-se|destina-se|tem por objeto)\b(?:-se)?)\s*(?:n?[ao]\s|em\s)?(.{25,})",
    re.IGNORECASE | re.DOTALL,
)
_SO_TITULO = re.compile(r"^\W*[\d.]*\W*(?:d[oa] )?objeto(?: da (?:licitacao|contratacao))?\W*$")


_ABRE = re.compile(  # o que vem antes do objeto de verdade
    r"^(?:(?:(?:constitui |[oa] )?(?:objeto d[ao]|presente) (?:presente )?(?:licita[çc][ãa]o|certame|preg[ãa]o|contrata[çc][ãa]o)(?: eletr[ôo]nic[oa])?,? ?(?:[ée] (?:a de |[oa] )?|visa (?:[oa] )?|consiste (?:em|n[oa]) |tem (?:por|como) (?:objeto|finalidade) (?:[oa] )?|[oa] )?)"
    r"|(?:[oa] )?(?:escolha|sele[çc][ãa]o) d[ae] proposta mais vantajosa(?: para)?(?: [oa])? )+",
    re.IGNORECASE,
)


def objeto(docs: list[Documento]) -> str:
    """O que se compra, nas palavras do edital: dá nome à licitação que chega sem os dados do PNCP."""
    vivos = [d for d in docs if not d.erro and not d.igual_a]
    for tipo in ("edital", "termo_referencia"):
        for d in vivos:
            if d.tipo != tipo:
                continue
            titulo = False
            for c in d.clausulas[:120]:
                t = " ".join(c.texto.split())
                if _SO_TITULO.match(dobrar(t)):
                    titulo = True
                    continue
                achou = _OBJETO.search(t[:1500])
                # longe do começo da cláusula, só vale "tem como objeto: ..."
                perto = achou and (achou.start() < 260 or re.search(r"(?:como|por|cujo)\s$", t[: achou.start()], re.IGNORECASE))
                resto = achou[1] if perto else re.sub(r"^[\d.\s–-]+", "", t) if titulo and len(t) > 40 else ""
                titulo = False
                resto = re.split(r";|\.\s+(?=[A-ZÀ-Ú0-9])|,? (?:conforme|nos termos|de acordo com|nas condi[çc][õo]es|segundo) (?=\w)", resto)[0].strip(" .,:“”\"'")
                resto = _ABRE.sub("", resto)
                if len(resto) >= 25 and "....." not in resto and not re.match(r"(?:a|o|à|ao)?\s*(?:que\b|concord|descri[çc]|compatibil|classificad|contrata[çc][ãa]o (?:é|ser))", resto, re.IGNORECASE):
                    return resto[0].upper() + resto[1:300]
    return ""
