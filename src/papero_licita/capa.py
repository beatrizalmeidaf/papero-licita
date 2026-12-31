"""Data da sessão e valor estimado quando o edital não os escreve na frase de costume: na capa em duas linhas ("DATA DA SESSÃO
PÚBLICA" em cima, "Dia 15/12/2025 às 9h" embaixo), no quadro de datas ou com outras palavras. Cada candidato ganha pontos pelo que
está escrito em volta; sem ponto bastante, fica em branco. Serve só para o resumo: não entra na busca de contradições."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict

from .fatos import _DATA, Fato, _depois_da_publicacao, _norma
from .modelo import Documento, dobrar

LER = ("edital", "aviso", "termo_referencia", "etp", "outro")
_D = re.compile(_DATA)
_V = re.compile(r"(?<![\d.,])(?:r\$ ?:? ?\|? ?)?(\d{1,3}(?:\.\d{3})+,\d{2}|\d{1,3}(?:\.\d{3})*,\d{2}|\d{4,},\d{2})(?![\d%]| ?%)")
# o rótulo que fica logo antes da data, do mais certo para o mais fraco
SESSAO = [
    (6, r"(data|dia)( e (hora|horario))?( da| de| para)?( a)? (realizacao da |abertura da |inicio da )?(sessao|disputa|licitacao|certame|abertura)|sessao publica|(abertura|inicio|realizacao) d[aeo]s? (\w+ d[aeo] )?(sessao|disputa|licitacao|certame|pregao|concorrencia|lances|propostas)|abertura e (julgamento|disputa)|sessao (de|para) (abertura|disputa|lances)|inicio (do )?pregao|nova data"),
    (5, r"(fim|final|termino|encerramento|limite|ate|prazo)[^.;]{0,45}(propostas?|acolhimento|cadastr\w+|credenciamento|envelopes)|(propostas?|envelopes|acolhimento)[^;]{0,60}\bate\b|(recebimento|entrega|envio|acolhimento) d[aeo]s? (propostas?|envelopes)"),
    (3, r"\bdata ?:|\bas \d{1,2} ?(h|:)[^.;]{0,25}(do dia|de)|\bdo dia\b|\bno dia\b|periodo[^.;]{0,30}(disputa|lances|propostas)"),
]  # fmt: skip
SESSAO = [(n, re.compile(p)) for n, p in SESSAO]
# a data é de outra coisa
NAO_SESSAO = re.compile(r"impugna|esclarec|publicad|publicacao|\blei\b|decreto|portaria|instrucao|resolucao|acordao|nascimento|vigencia|validade|assinatura|assinado|emissao|orcamento|\bdoe\b|diario oficial|retirad|disponivel (a partir|em)|credito|empenho|visita|vistoria|\bantes d[ao]|anterior|alterad|pesquisa|base sinapi|elaborad|referencia:|recurso")
COMECO = re.compile(r"\b(inicio|a partir|abertura)[^.;]{0,30}(recebimento|acolhimento|cadastr\w+|envio|encaminhamento|lancamento)[^.;]{0,25}$|\ba partir d\w+[^.;]{0,30}$|\binicio (do )?(acolhimento|recebimento)|\bde\W*$|\b(?:propostas?|documentos|envelopes|habilitacao|lances|periodo|cadastr\w+)\b[^;]{0,60}\b(?:inicio|inicial)\W{0,3}$|\bdas \d{1,2}[^.;]{0,20}(?:do|de) (?:dia )?$|\brecebimento[^.;]{0,20}inicio[^.;]{0,20}$")
FIXO = r"(estimad\w+|maxim\w+|total|global|orcad\w+|referencia\w*|previst\w+)"
VALOR = [
    (6, rf"(valor|custo|preco|orcamento|despesa|estimativa|montante)(es)?( \w+)? {FIXO}[^;]{{0,70}}(contratacao|licitacao|certame|aquisicao|objeto|obra|servicos?|credenciamento|presente)"),
    (6, r"(valor|custo|estimativa|despesa|orcamento)[^.;]{0,25}(da|desta|do|deste|para a) (presente |futura )?(contratacao|licitacao|certame|aquisicao|credenciamento|obra)"),
    (5, r"(valor|custo|total|montante|preco|orcamento)s? (total |global |geral |maximo |estimado |anual ){1,3}(estimad|maxim|da|do|e de|:)|total estimado|estimado (total|global)|valor (total|global|maximo|estimado)\b"),
    (3, r"(perfaz\w*|totaliz\w+|importa\w*|corresponde\w*|estimad\w+) (em|de|o|a|n)|total geral|valor global"),
]  # fmt: skip
VALOR = [(n, re.compile(p)) for n, p in VALOR]
NAO_VALOR = re.compile(r"multa|penalidade|patrimonio|capital social|unitari|\bitem\b|\bitens\b|\blotes?\b|\bgrupo\b|cota\b|mensal|por mes|garantia d|seguro|atestad|receita|volume medio|limite de|dispensa de licitacao|inferior|superior|art\.|\blei\b|homologad|adjudicad|taxa|diaria|minim|parcela|exercicio|salari|pesquisa|cotacao|fornecedor|empresa |readequada|proposta apresentada|arremat|familia|outorga|preliminar|tabela \d|projeto basico de ")
DEPOIS_NAO = re.compile(r"^[^.;]{0,25}?\b(mensa|por mes|ao mes|unitari|por (item|lote|unidade|hora|km)|/ ?(mes|un|kg|h|km))")


_DH = r"\d\d/\d\d/\d{4}(?: \d\d:\d\d)?"
_QUADRO = re.compile(rf"final de propostas ?\|? ?inicio da sessao ?\|? ?(?P<datas>{_DH}(?: ?\|? ?{_DH}){{2,4}})")


def _pontos(antes: str, regras, perto: int) -> tuple[int, int]:
    """A nota do rótulo mais próximo, e a que distância ele termina do número."""
    melhor = (0, 999)
    for n, p in regras:
        for m in p.finditer(antes):
            d = len(antes) - m.end()
            if d <= perto:
                melhor = max(melhor, (n - (d > 60) - (d > 120), -d), key=lambda x: (x[0], x[1]))
    return melhor


def _corrido(d: Documento) -> tuple[str, list[int]]:
    t, onde = [], []
    p = 0
    for c in d.clausulas:
        x = " ".join(dobrar(c.texto).split())
        onde.append(p)
        t.append(x)
        p += len(x) + 1
    return " ".join(t), onde


def procurar(docs: list[Documento], quais: set[str]) -> dict[str, list[Fato]]:
    """O melhor candidato de cada fato pedido, com a cláusula de onde saiu."""
    notas: dict[str, dict] = defaultdict(lambda: defaultdict(list))
    for d in docs:
        if d.igual_a or d.erro or d.tipo not in LER or _depois_da_publicacao(d):
            continue
        t, onde = _corrido(d)
        peso = 2 * (d.tipo == "edital") - (d.tipo in ("etp", "outro"))
        if "sessao" in quais:
            # quadro do portal (BLL e BNC): os rótulos vêm todos numa linha, e a sessão é a última data da linha seguinte
            for m in _QUADRO.finditer(t):
                x = list(_D.finditer(m["datas"]))[-1]
                if v := _norma("data", x[0]):
                    notas["sessao"][v].append((13, d, onde, m.start("datas") + x.start(), x[0]))
            for m in _D.finditer(t):
                antes = t[max(0, m.start() - 170) : m.start()]
                # outra data no meio do caminho: o rótulo de antes é dela, a menos que seja um intervalo "de ... a ..."
                tudo = antes
                if o := list(_D.finditer(antes)):
                    antes = antes[o[-1].end() :]
                n, dist = _pontos(antes, SESSAO, 150)
                # "Recebimento de propostas: início: 03/11 às 18h término: 09/11": o rótulo ficou antes da primeira data
                if o and n < 5 and re.search(r"\b(termino|fim|final|encerramento|ate)\b[^.;\d]{0,25}$", antes) and re.search(r"propostas?\b", tudo) and not NAO_SESSAO.search(tudo[-110:]):
                    n = 5
                if n < 3 or NAO_SESSAO.search(antes[-75:]) or COMECO.search(antes[-75:]):
                    continue
                v = _norma("data", m[0])
                if not v or not "2021" <= v[:4] <= "2035":
                    continue
                hora = bool(re.match(r"[^.;]{0,25}?\d{1,2} ?(h|:\d\d|hor)", t[m.end() : m.end() + 40]) or re.search(r"\d{1,2} ?(h|:\d\d|hor)[^;]{0,30}$", antes[-40:]))
                n += peso + 2 * hora + (m.start() < 6000) + 3 * ("nova data" in antes[-60:])
                notas["sessao"][v].append((n, d, onde, m.start(), m[0]))
        if "valor_total" in quais:
            for m in _V.finditer(t):
                antes = t[max(0, m.start() - 170) : m.start()]
                n, dist = _pontos(antes, VALOR, 110)
                if n < 3 or NAO_VALOR.search(antes[-70:]) or DEPOIS_NAO.match(t[m.end() : m.end() + 60].split(")")[-1] if "(" in t[m.end() : m.end() + 4] else t[m.end() : m.end() + 60]):
                    continue
                v = round(float(m[1].replace(".", "").replace(",", ".")), 2)
                if v < 500:
                    continue
                extenso = bool(re.match(r" ?\(? ?[a-z]+ (mil|milh|cento|e |reais)", t[m.end() : m.end() + 40]))
                n += peso + extenso + (m[0].startswith("r$")) - 2 * (len(o) > 0 if (o := _V.findall(antes)) else 0)
                notas["valor_total"][v].append((n, d, onde, m.start(), m[0]))
    out = {}
    for k, vs in notas.items():
        # o mesmo valor dito em mais de um lugar confirma; cada repetição conta pouco
        ordem = sorted(vs, key=lambda v: (max(x[0] for x in vs[v]) + min(3, len(vs[v]) - 1), v), reverse=True)
        minimo = 7
        v = ordem[0]
        n, d, onde, p, dito = max(vs[v], key=lambda x: x[0])
        if n + min(3, len(vs[v]) - 1) < minimo:
            continue
        c = d.clausulas[bisect_right(onde, p) - 1]
        out[k] = [Fato(k, v, dito, c, d.tipo)]
    return out
