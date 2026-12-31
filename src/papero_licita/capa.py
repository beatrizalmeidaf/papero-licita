"""Data da sessão e valor estimado quando o edital não os escreve na frase de costume: na capa em duas linhas ("DATA DA SESSÃO
PÚBLICA" em cima, "Dia 15/12/2025 às 9h" embaixo), no quadro de datas ou com outras palavras. Cada candidato ganha pontos pelo que
está escrito em volta; sem ponto bastante, fica em branco. Serve só para o resumo: não entra na busca de contradições."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace

from .contrato_lido import _desdobra
from .fatos import _DATA, Fato, _depois_da_publicacao, _norma
from .modelo import Documento, dobrar

LER = ("edital", "aviso", "termo_referencia", "etp", "outro")
_D = re.compile(_DATA)
_V = re.compile(r"(?<![\d.,])(?:r\$ ?:? ?\|? ?)?(\d{1,3}(?:\.\d{3})+,\d{2}|\d{1,3}(?:\.\d{3})*,\d{2}|\d{4,},\d{2})(?![\d%]| ?%)")
# o rótulo que fica logo antes da data, do mais certo para o mais fraco
SESSAO = [
    (6, r"(data|dia)( e (hora|horario))?( da| de| para)?( a)? (realizacao da |abertura da |inicio da )?(sessao|disputa|licitacao|certame|abertura)|sessao publica|(abertura|inicio|realizacao) d[aeo]s? (\w+ d[aeo] )?(sessao|disputa|licitacao|certame|pregao|concorrencia|lances|propostas)|abertura e (julgamento|disputa)|sessao (de|para) (abertura|disputa|lances)|inicio (do )?pregao|nova data|periodo (oficial )?da disputa|data de abertura|abertura ?/ ?(analise|julgamento) das propostas|\babertura ?:? ?$|\babertura as \d|(data|dia) ?/ ?hor\w+|\bfica (re)?designada[^.;]{0,30}|\bencerramento ?: ?$"),
    (5, r"(fim|final|termino|encerramento|limite|ate|prazo)[^.;]{0,45}(propostas?|acolhimento|cadastr\w+|credenciamento|envelopes)|(propostas?|envelopes|acolhimento|requerimentos?|inscric\w+)[^;]{0,60}\bate\b|(recebimento|entrega|envio|acolhimento) d[aeo]s? (propostas?|envelopes)"),
    (3, r"\bdata ?:|\bas \d{1,2} ?(h|:)[^.;]{0,25}(do dia|de)|\bdo dia\b|\bno dia\b|periodo[^.;]{0,30}(disputa|lances|propostas)"),
]  # fmt: skip
SESSAO = [(n, re.compile(p)) for n, p in SESSAO]
# a data é de outra coisa
NAO_SESSAO = re.compile(r"impugna|esclarec|publicad|publicacao|\blei\b|decreto|portaria|instrucao|resolucao|acordao|nascimento|vigencia|validade|assinatura|assinado|emissao|orcamento|\bdoe\b|diario oficial|retirad|disponivel (a partir|em)|credito|empenho|visita|vistoria|\bantes d[ao]|anterior|alterad|pesquisa|base sinapi|elaborad|referencia:|recurso")
DISPUTA = re.compile(r"periodo (?:oficial )?da disputa ?:? ?das ?:?\d{1,2}[^.;]{0,20} de $")
SESSAO_DE = re.compile(r"\bdata da sessao(?: publica)? de $")  # modelo de dispensa eletrônica: "data da sessão de 14/05/2025"
# o que vem depois da data diz que ela é de outra coisa, ou que é só o começo do período
DEPOIS_SESSAO = re.compile(r"^(?: ?:| -|,)? ?(?:limite|prazo|data)[^.;:]{0,20}(?:esclarec|impugna)|^[ \d:hs]{0,9}(?:→|->|ate|a) ?(?:as \d{1,2}[:h\d]{0,4} ?(?:horas |h |hs )?(?:do dia |de )|o dia |dia )?(?:encerramento|\d\d/\d\d|\d{1,2} de [a-z]{4})")
# "as inscrições acontecerão no período de 12/07/2024 a 02/08/2024": vale o fim do período
ATE_O_FIM = re.compile(r"^[ \d:hs]{0,9}(?:a|ate)(?: o)?(?: dia)? $")
INSCREVE = re.compile(r"\b(?:inscric\w+|credenciamento|recebimento|propostas?|requerimentos?|documentacao|envelopes)\b")
MUDOU = re.compile(r"nova data|leia-se|\b(?:fica|foi) (?:re)?designada|remarcad|passa a ser")
COMECO = re.compile(r"\b(inicio|a partir|abertura)[^.;]{0,30}(recebimento|acolhimento|cadastr\w+|envio|encaminhamento|lancamento)[^.;]{0,25}$|\ba partir d\w+[^.;]{0,30}$|\binicio (do )?(acolhimento|recebimento)|\bde\W*$|\b(?:propostas?|documentos|envelopes|habilitacao|lances|periodo|cadastr\w+)\b[^;]{0,60}\b(?:inicio|inicial)\W{0,3}$|\bdas \d{1,2}[^.;]{0,20}(?:do|de) (?:dia )?$|\brecebimento[^.;]{0,20}inicio[^.;]{0,20}$")
FIXO = r"(estimad\w+|maxim\w+|total|global|orcad\w+|referencia\w*|previst\w+)"
VALOR = [
    (6, rf"(valor|custo|preco|orcamento|despesa|estimativa|montante)(es)?( \w+)? {FIXO}[^;]{{0,70}}(contratacao|licitacao|certame|aquisicao|objeto|obra|servicos?|credenciamento|presente)"),
    (6, r"(valor|custo|estimativa|despesa|orcamento)[^.;]{0,25}(da|desta|do|deste|para a|com a) (presente |futura )?(contratacao|licitacao|certame|aquisicao|credenciamento|obra)"),
    (5, r"(valor|custo|total|montante|preco|orcamento)s? (total ?|global ?|geral ?|maximo ?|estimado ?|anual ?){1,3}(estimad|maxim|da|do|e de|:)|total estimado|estimado (total|global)|valor (total|global|maximo|estimado)\b"),
    (5, r"\btotal (geral|d[ao]s (lotes|itens))\b|\b(valor|preco) (total |global )?(maximo|limite)( aceit\w+| admitid\w+)?( (para|pela|pelo|d[aeo]) (este |esta |presente )?\w+)?|(teto|limite) (limite |maximo )?global|valor acima d[aeo]"),
    (3, r"(perfaz\w*|totaliz\w+|importa\w*|corresponde\w*|estimad\w+) (em|de|o|a|n)|valor global"),
]  # fmt: skip
VALOR = [(n, re.compile(p)) for n, p in VALOR]
VALOR_APERTO = [(6, re.compile(r"\bvalor de referencia no montante de (r\$ ?)?$|\b(valor|preco|custo)( total| global| geral| contratado)*:? ?(r\$ ?)?$|totalizando( o valor)?( total)? de|(valor|preco) (total |global )?(contratado|d[oe] (presente )?contrato) e? ?de|\btotal ?:? ?(r\$ ?)?$"))]
SIGILO = re.compile(r"(?:orcamento|valor(?! final)(?:es)?|preco|custo|estimativa)s?\b(?:(?! nao\b) \w+){0,6} ?[:|(\"-]{0,3} ?(?:(?:e|sera|possui|tera|tem|de|carater|orcamento|compra) ){0,4}sigilos[oa]s?\b(?! (?:e|sera|ate)\b)")
NAO_VALOR = re.compile(r"multa|penalidade|patrimonio|capital (?:social|sera|de)|unitari|\bitem\b|\bitens\b|\blotes?\b|\bgrupo\b|cota\b|mensal|por mes|garantia d|seguro|atestad|receita|volume medio|limite de|dispensa de licitacao|inferior|superior|art\.|\blei\b|homologad|adjudicad|taxa|diaria|minim|parcela|exercicio|salari|pesquisa|cotacao|fornecedor|empresa[ :]|proponente|\bfavor d[aeo]\b|\bacima de\b|readequada|proposta apresentada|arremat|familia|outorga|preliminar|tabela \d|projeto basico de |\(?final\)?:|valor final")
# a frase inteira: "o custo estimado total da contratação, que é o máximo aceitável, é de R$ ..."
AFIRMA = re.compile(r"\b(?:valor|custo)\b[^.;]{0,50}\b(?:contratacao|licitacao|certame|registro|aquisicao)\b[^.;]{0,60}\be (?:de|o de) (?:r\$ ?)?$")
# "valor total da contratação R$ 48.233,22 (quarenta e oito mil...)": rótulo inteiro, colado no número escrito por extenso
COLADO = re.compile(r"\b(?:valor|custo|preco) (?:(?:total|global|maximo|estimado|referencial|previsto|orcado) ){0,3}(?:estimado |maximo )?(?:(?:d[aeo]|para) (?:est[ae] |presente )?(?:contratacao|licitacao|certame|pregao|aquisicao|registro de precos)|(?:global|total) maximo aceitavel(?: pel[ao] \w+)?|total estimado(?= ?:)) ?(?:e |sera )?(?:de )?[:\-]? ?(?:r\$ ?)?$")
AFIRMA_DITO = re.compile(AFIRMA.pattern[:-1] + r"[\d.]")
# cabeçalho de tabela e já a primeira linha de itens: "valor total estimado (r$) 1 | cx | 650 | ácido ... | r$ 0,04 | "
DE_ITEM = re.compile(r"(?:valor|total|estimad\w+|\(r\$\)) ?\|? ?0*1 \|(?:[^|;]*\|){2,}[^|;]*$")
# "... | r$ 30,00 | r$ 30.000,00 valor total geral: |": depois dos itens, a linha do total
DE_TOTAL = re.compile(r"\b(?:valor \|? ?)?total(?: \|? ?(?:geral|estimado|global|d[ao]s (?:lotes|itens)))?(?: \(r\$\))? ?(?::[ |]*(?:r\$)?[ |]*|[ |]*r\$[ |]*)$")
# parte do total: "a garantia da proposta ... no valor de", "1% (um por cento) do valor estimado ... o que perfaz"
DE_PARTE = re.compile(r"garantia d[ae] (?:proposta|execucao|contrat)[^.;]*$|\d ?% ?(?:\([^)]*\) ?)?d[oe] (?:valor|total|custo)[^.;]*$")
DEPOIS_NAO = re.compile(r"^[^.;]{0,25}?\b(mensa|por mes|ao mes|unitari|por (item|lote|unidade|hora|km)|/ ?(mes|un|kg|h|km))")


MINIMO, DITO, SOMADO, CLARO = 6, 9, 8, 8


_DH = r"\d\d/\d\d/\d{4}(?: \d\d:\d\d)?"
_QUADRO = re.compile(rf"final de propostas ?\|? ?inicio da sessao ?\|? ?(?P<datas>{_DH}(?: ?\|? ?{_DH}){{2,4}})")


def _pontos(antes: str, regras, perto: int) -> tuple[int, int, int]:
    """A nota do melhor rótulo, a que distância ele termina do número e onde ele começa."""
    melhor = (0, -999, 0)
    for n, p in regras:
        for m in p.finditer(antes):
            d = len(antes) - m.end()
            if d <= perto:
                melhor = max(melhor, (n - (d > 60) - (d > 120), -d, m.start()))
    return melhor


def _sem_barra(t: str) -> str:
    """O texto sem as divisões da tabela: "valor | total: | r$" é "valor total: r$"."""
    return re.sub(r" ?\| ?", " ", t)


def _corrido(d: Documento) -> tuple[str, list[int]]:
    t, onde = [], []
    p = 0
    for c in d.clausulas:
        x = re.sub(r"r\$ ?(?=r\$)", "", _desdobra(" ".join(dobrar(c.texto).split())))  # "R$ R$ 62.559,96"
        onde.append(p)
        t.append(x)
        p += len(x) + 1
    return " ".join(t), onde


_N = re.compile(r"(?<![\d.,/])(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,4})?(?![\d/%]|[.,]\d)")


def _linhas(t: str) -> list[tuple[int, int, float]]:
    """As linhas da tabela de itens em que quantidade vezes preço unitário dá o total escrito ao lado: onde começa e acaba, e o total."""
    ns = [(m.start(), m.end(), "," in m[0], float(m[0].replace(".", "").replace(",", "."))) for m in _N.finditer(t)]
    out, fim = [], -1
    for j in range(2, len(ns)):
        (ini, ate, cent, total), (iu, fu, centu, unit) = ns[j], ns[j - 1]
        if not (cent and centu and total > 0 and unit > 0) or iu < fim or ini - fu > 14:
            continue
        for iq, fq, _, qtd in reversed(ns[max(0, j - 7) : j - 1]):
            if iq < fim:
                break
            if qtd >= 1 and iu - fq < 400 and abs(qtd * unit - total) < 0.022:
                out.append((ini, ate, total))
                fim = ate
                break
    return out


def soma_dos_itens(t: str) -> tuple[float, int, int]:
    """A tabela de itens somada. Devolve a soma, quantas linhas e onde começa a primeira."""
    ls = _linhas(t)
    return round(sum(x[2] for x in ls), 2), len(ls), ls[0][0] if ls else 0


def soma_inteira(t: str) -> tuple[float, int, int]:
    """A soma que pode ser mostrada como valor do edital: só quando quase todo preço da tabela entrou na conta.
    Linha que não fecha, coluna de outro fornecedor ou item sem preço deixam a soma pela metade, e aí não se mostra nada."""
    ls = _linhas(t)
    n = len(ls)
    limite = len(t)
    if n % 2 == 0 and n and [x[2] for x in ls[: n // 2]] == [x[2] for x in ls[n // 2 :]]:  # a mesma tabela no edital e no anexo
        limite = ls[n // 2][0] - 60
        ls = ls[: n // 2]
    if not ls:
        return 0.0, 0, 0
    soma = round(sum(x[2] for x in ls), 2)
    a, b = max(0, ls[0][0] - 250), min(limite, ls[-1][1] + 400)
    precos = [float(m[1].replace(".", "").replace(",", ".")) for m in _V.finditer(t, a, b)]
    sobra = sum(1 for x in precos if x > 0 and abs(x - soma) > 0.02 or x > 0 and len(ls) == 1) - 2 * len(ls)
    return (soma, len(ls), ls[0][0]) if sobra <= 0.1 * len(ls) else (0.0, 0, 0)


def procurar(docs: list[Documento], quais: set[str], ditos: dict | None = None) -> dict[str, list[Fato]]:
    """`_procurar` nos papéis de sempre e, se o valor não apareceu, no resto do pacote; por último, a soma da tabela de itens."""
    out = _procurar(docs, quais, ditos)
    if "valor_total" in quais and "valor_total" not in out:
        out |= _procurar(docs, {"valor_total"}, ditos, aperto=True) or _somado(docs)
    return out


def do_quadro(docs: list[Documento]) -> tuple[str, list[Fato]] | None:
    """A sessão no quadro que o portal (BLL, BNC) põe no processo: vale a data do sistema, não a digitada na capa.
    Se as folhas trazem quadros diferentes, vale o mais novo."""
    achou = {}
    for d in docs:
        if d.igual_a or d.erro:
            continue
        t, onde = _corrido(d)
        for m in _QUADRO.finditer(t):
            x = list(_D.finditer(m["datas"]))[-1]
            if v := _norma("data", x[0]):
                achou[v] = Fato("sessao", v, x[0], d.clausulas[bisect_right(onde, m.start("datas") + x.start()) - 1], d.tipo)
    return (v := max(achou), [achou[v]]) if achou else None


def _somado(docs: list[Documento]) -> dict[str, list[Fato]]:
    for tipos in (("edital", "aviso"), ("termo_referencia",), ("outro", "minuta_contrato")):
        ds = [d for d in docs if d.tipo in tipos and not (d.igual_a or d.erro or _depois_da_publicacao(d))]
        if tipos[0] == "outro" and any(d.tipo in ("edital", "termo_referencia") for d in docs):
            break
        achou = {}
        for d in ds:
            t, onde = _corrido(d)
            soma, linhas, p = soma_inteira(t)
            if linhas and soma >= 500:
                achou[soma] = (linhas, d, onde, p, t)
        if len(achou) == 1:  # duas tabelas com totais diferentes: não dá para saber qual é a do edital
            [(soma, (linhas, d, onde, p, t))] = achou.items()
            dito = m[0] if (m := _V.search(t, max(0, p - 4))) else ""
            return {"valor_total": [Fato("valor_total", soma, dito, d.clausulas[bisect_right(onde, p) - 1], d.tipo, linhas)]}
    return {}


def sigiloso(docs: list[Documento]) -> Fato | None:
    """O edital diz que o orçamento é sigiloso: o valor em branco não é falha da leitura."""
    for d in docs:
        if d.igual_a or d.erro or d.tipo not in LER:
            continue
        t, onde = _corrido(d)
        if m := SIGILO.search(t):
            return Fato("valor_sigiloso", True, m[0], d.clausulas[bisect_right(onde, m.start()) - 1], d.tipo)
    return None


def _procurar(docs: list[Documento], quais: set[str], ditos: dict | None = None, aperto: bool = False) -> dict[str, list[Fato]]:
    """O melhor candidato de cada fato pedido, com a cláusula de onde saiu. `ditos` (valor -> lista) são os totais que
    `fatos.extrair` já achou na frase de costume: concorrem com os daqui, menos o que é preço de um item da tabela."""
    notas: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    so_minuta = not any(d.tipo in LER for d in docs)  # o edital todo saiu classificado como minuta do contrato
    sem_edital = not any(d.tipo in ("edital", "aviso", "termo_referencia") for d in docs)
    for d in docs:
        # no aperto (nada foi achado), o ofício e a minuta de um pacote sem edital também valem
        if d.igual_a or d.erro or d.tipo not in LER and not so_minuta and not (aperto and sem_edital and d.tipo == "minuta_contrato") or _depois_da_publicacao(d) and not (aperto and sem_edital):
            continue
        t, onde = _corrido(d)
        peso = 2 * (d.tipo == "edital") - (d.tipo in ("etp", "outro")) * (not aperto)
        if "sessao" in quais:
            # quadro do portal (BLL e BNC): os rótulos vêm todos numa linha, e a sessão é a última data da linha seguinte
            for m in _QUADRO.finditer(t):
                x = list(_D.finditer(m["datas"]))[-1]
                if v := _norma("data", x[0]):
                    notas["sessao"][v].append((13, d, onde, m.start("datas") + x.start(), x[0]))
            for m in _D.finditer(t):
                antes = _sem_barra(t[max(0, m.start() - 170) : m.start()])
                depois = t[m.end() : m.end() + 45]
                # outra data no meio do caminho: o rótulo de antes é dela, a menos que seja um intervalo "de ... a ..."
                tudo = antes
                if o := list(_D.finditer(antes)):
                    antes = antes[o[-1].end() :]
                n, dist, ini = _pontos(antes, SESSAO, 150)
                # "Recebimento de propostas: início: 03/11 às 18h término: 09/11": o rótulo ficou antes da primeira data
                if o and n < 5 and re.search(r"\b(termino|fim|final|encerramento|ate)\b[^.;\d]{0,25}$", antes) and re.search(r"propostas?\b|requerimentos?\b|inscric\w+", tudo) and not NAO_SESSAO.search(tudo[-110:]):
                    n = 5
                if o and n < 5 and ATE_O_FIM.match(antes) and INSCREVE.search(tudo) and not NAO_SESSAO.search(tudo[: o[-1].start()][-90:]):
                    n = 5
                # com rótulo certo, o que veio antes dele ("orçamento sigiloso", "publicado em") é de outro campo
                perto = antes[max(ini - 14, len(antes) - 75, 0) :] if n >= 5 else antes[-75:]
                if n < 3 or NAO_SESSAO.search(perto) or COMECO.search(antes[-75:]) and not DISPUTA.search(antes) and not SESSAO_DE.search(antes) or DEPOIS_SESSAO.match(depois) or re.search(r"\bantes da data\b", antes[-110:]):
                    continue
                v = _norma("data", m[0])
                if not v or not "2021" <= v[:4] <= "2035":
                    continue
                hora = bool(re.match(r"[^.;]{0,25}?\d{1,2} ?(h|:\d\d|hor)", t[m.end() : m.end() + 40]) or re.search(r"\d{1,2} ?(h|:\d\d|hor)[^;]{0,30}$", antes[-40:]))
                n += peso + 2 * hora + (m.start() < 6000) + 2 * ("horario de brasilia" in depois) + (2 if d.tipo == "aviso" else 4) * bool(MUDOU.search(antes[-70:]))
                # o estudo técnico cita as licitações de outros órgãos que serviram de preço
                n -= 3 * (d.tipo == "etp" and "divulgada no pncp" in t)
                notas["sessao"][v].append((n, d, onde, m.start(), m[0]))
        if "valor_total" in quais:
            soma, linhas, _ = soma_dos_itens(t)
            for m in _V.finditer(t):
                cru = t[max(0, m.start() - 170) : m.start()]
                antes = _sem_barra(cru)
                n, dist, ini = _pontos(antes, VALOR + VALOR_APERTO if aperto else VALOR, 110)
                if DE_ITEM.search(cru) and not DE_TOTAL.search(cru) or DE_PARTE.search(antes[-130:]):
                    continue
                perto = antes[max(ini - 14, len(antes) - 70, 0) :] if n >= 5 else antes[-70:]
                v = round(float(m[1].replace(".", "").replace(",", ".")), 2)
                # o número é a soma exata da tabela de itens: é o total, com qualquer rótulo
                if linhas > 1 and abs(v - soma) < 0.02:
                    notas["valor_total"][v].append((max(SOMADO, n + 7 if n >= 5 and not NAO_VALOR.search(perto) else 0) + peso, d, onde, m.start(), m[0]))
                    continue
                if n < 3 or NAO_VALOR.search(perto) or DEPOIS_NAO.match(t[m.end() : m.end() + 60].split(")")[-1] if "(" in t[m.end() : m.end() + 4] else t[m.end() : m.end() + 60]):
                    continue
                if v < 500:
                    continue
                extenso = bool(re.match(r" ?\(? ?[a-z]+ (mil|milh|cento|e |reais)", t[m.end() : m.end() + 40]))
                n += peso + 2 * extenso + 2 * bool(AFIRMA.search(antes)) + (2 + 4 * (m.start() < 6000 and d.tipo == "edital")) * bool(extenso and COLADO.search(antes)) + (m[0].startswith("r$")) - 2 * (len(o) > 0 if (o := _V.findall(antes)) else 0)
                notas["valor_total"][v].append((n, d, onde, m.start(), m[0]))
    for v, fs in (ditos or {}).items():
        for f in fs:
            if v >= 500 and not DE_ITEM.search(f.dito[: f.dito.rfind(" ") + 1]):
                notas["valor_total"][v].append((DITO + 2 * (f.tipo_doc == "edital") + bool(AFIRMA_DITO.search(f.dito)) * 2, None, None, 0, f))
    out = {}
    for k, vs in notas.items():
        # o mesmo valor dito em mais de um lugar confirma; cada repetição conta pouco
        nota = {v: max(x[0] for x in xs) + min(3, len(xs) - 1) for v, xs in vs.items()}
        # empate: data mais nova é a da republicação, e valor maior é o total
        v = max(nota, key=lambda v: (nota[v], v))
        if nota[v] < MINIMO:
            continue
        # outro candidato quase tão bom, ou rótulo fraco: quem lê confere antes de usar
        n2, outro = max(((nota[o], o) for o in nota if o != v), default=(-99, None))
        duvida = str(outro) if n2 >= max(MINIMO, nota[v] - 3) else "sim" if nota[v] < CLARO else ""
        if k == "valor_total" and ditos and v in ditos:
            out[k] = [replace(f, duvida=duvida) for f in ditos[v]]
            continue
        _, d, onde, p, dito = max(vs[v], key=lambda x: x[0])
        out[k] = [Fato(k, v, dito, d.clausulas[bisect_right(onde, p) - 1], d.tipo, duvida=duvida)]
    return out
