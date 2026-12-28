"""De que trata um contrato ou licitação: o núcleo do objeto, sem o texto de praxe, e a parecença entre dois objetos."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from functools import lru_cache

from .modelo import dobrar

COMUM = set("""contratacao contrato contratada contratado contratar empresa empresas especializada especializado especializadas especializados prestacao prestar servico servicos fornecimento fornecer
aquisicao execucao executar atender atendimento necessidade necessidades demanda demandas municipio municipios municipal municipais prefeitura secretaria secretarias estado estadual estaduais federal
orgao orgaos objeto presente registro preco precos futura futuras futuro futuros eventual eventuais conforme termo referencia condicoes especificacoes estabelecidas edital anexo anexos pregao eletronico
licitacao licitacoes lote lotes item itens unidade unidades visando incluindo inclusive mediante sobre entre para como pela pelo pelas pelos este esta deste desta neste nesta seus suas todos todas demais
outros outras forma regime continuo continua continuos continuas continuado continuada continuados continuadas natureza pessoa juridica quantidade quantidades exigencias instrumento periodo meses ano anos
valor total publico publica publicos publicas administracao administrativa geral diversos diversas tipo setor portal compras material materiais equipamento equipamentos produto produtos dedicacao exclusiva
obra mao parcelado parcelada parceladas sede local locais atividade atividades necessarios necessarias destinado destinados destinada destinadas licitanet contratual fins prorrogavel prorrogado prorrogada
igual iguais desde comprovada comprovado comprovadas vantajosidade vantajoso podendo prazo vigencia respectivo respectivos respectivas adesao aderindo integrantes consorcio fundo fundos assistencia social saude
educacao ambito rede acordo doze quatro cinco dois tres constitui consiste refere especial especiais comum comuns bens permanente permanentes modalidade formacao abertura possivel sendo fora dentro apoio parte
pessoas ficam faz fazem partes metros quadrados metodologia respectivamente""".split())  # fmt: skip
_PRAXE = [re.compile(p) for p in (
    r"\[[^\]]{3,40}\]", r"(?:com |pelo |por )?(?:um |o )?(?:prazo|periodo) (?:de vigencia |de validade )?(?:de |por )?(?:\d+|um|1|doze)[^,;.]{0,40}(?:ano|meses)[^,;.]{0,60}prorroga\w+[^,;.]{0,60}(?:periodo)?(?:,? desde que[^,;.]{0,60}vantajos\w+(?: dos precos)?)?",
    r"desde que[^,;.]{0,60}vantajos\w+(?: dos precos)?",
)]  # fmt: skip
_CAUDA = re.compile(r"\b(?:para (?:o )?atend\w+|para (?:suprir|uso) |visando|objetivando|destinad\w+ (?:a|ao|aos|as|para)\b|a ?fim de|de modo a|com vistas|em atendimento|conforme|nas condicoes|nos termos|de acordo com|"
                    r"pelo periodo|pelo prazo|podendo ser|no ambito|em conformidade|constantes? |especificad\w+ n|com vigencia|de interesse d|junto a[os]? |pertencentes? a)")  # fmt: skip
_FIM = re.compile(r"(?:coes|cao|mentos?|oes|ais|eis|es|os|as|a|o|e|s)$")


def _raizes(t: str) -> list[str]:
    out = []
    for d in re.findall(r"[a-z]{4,}", t):
        if d not in COMUM:
            r = _FIM.sub("", d)
            out.append((r if len(r) >= 4 else d)[:8])
    return out


@lru_cache(20000)
def nucleo(objeto: str) -> str:
    """O objeto sem as frases de praxe e sem o "para atender…", se antes disso já disse do que se trata."""
    t = dobrar(objeto)
    for p in _PRAXE:
        t = p.sub(" ", t)
    for m in _CAUDA.finditer(t):
        if _raizes(t[: m.start()]):
            return t[: m.start()]
    return t


def raizes(objeto: str) -> dict[str, str]:
    """As palavras do núcleo, sem flexão, e uma forma legível de cada uma, com acento."""
    forma: dict[str, str] = {}
    for p in re.findall(r"[^\W\d_]{4,}", objeto):
        forma.setdefault(dobrar(p), p.lower())
    out: dict[str, str] = {}
    for d in re.findall(r"[a-z]{4,}", nucleo(objeto)):
        if d not in COMUM:
            out.setdefault(_raizes(d)[0], forma.get(d, d))
    return out


def parecenca(a: str, b: str, peso: Callable[[str], float] = lambda k: 1.0) -> tuple[float, list[str]]:
    """De 0 a 1, quanto os dois objetos tratam do mesmo, e as palavras em comum."""
    return entre(raizes(a), raizes(b), peso)


def entre(x: dict[str, str], y: dict[str, str], peso: Callable[[str], float] = lambda k: 1.0) -> tuple[float, list[str]]:
    comum = [k for k in x if k in y]
    if not comum:
        return 0.0, []
    lado = lambda z: sum(map(peso, comum)) / sum(map(peso, z))
    nota = (max(lado(x), lado(y)) + min(lado(x), lado(y))) / 2 if min(len(x), len(y)) > 1 else max(lado(x), lado(y)) * 0.8
    if len(comum) == 1 and max(len(x), len(y)) > 1:
        nota = min(nota, 0.39)  # uma palavra só não basta para dizer que é o mesmo assunto
    return nota, [x[k] for k in comum]


def trocas(textos: list[str], frases: list[str], n: int = 4) -> dict[str, list[tuple[str, int]]]:
    """Para cada palavra da busca que os textos não usam, ou quase não usam, as que começam parecido e em quantos textos estão:
    quem escreve "transportadora" quer "transporte". Palavra que algum texto tem só ganha sugestão dez vezes mais comum."""
    out = {}
    dobrados = None
    for p in dict.fromkeys(x for f in frases for x in re.findall(r"[a-z0-9]+", dobrar(f))):
        if len(p) < 6:
            continue
        dobrados = dobrados if dobrados is not None else [dobrar(t) for t in textos]
        inteira = re.compile(rf"\b{re.escape(p)}")
        usos = sum(1 for t in dobrados if inteira.search(t))
        comeca = re.compile(rf"\b{re.escape(p[: max(5, -(-len(p) * 11 // 20))])}[a-z]*")
        vezes, forma = Counter(), {}
        for t, original in zip(dobrados, textos):
            for w in {w for w in comeca.findall(t) if not w.startswith(p)}:
                vezes[w] += 1
                if w not in forma:
                    forma[w] = next((o.lower() for o in re.findall(r"[^\W\d_]+", original) if dobrar(o) == w), w)
        # forma rara perto da mais usada é texto cortado ou erro de digitação ("transpor")
        vezes = {w: v for w, v in vezes.items() if v * 20 >= max(vezes.values())}
        # "transporte" já acha "transportes"
        soma = {w: sum(v for x, v in vezes.items() if x.startswith(w)) for w in vezes if not any(w != x and w.startswith(x) for x in vezes)}
        boas = [(forma[w], soma[w]) for w in sorted(soma, key=lambda w: (-soma[w], w)) if soma[w] > max(1, 10 * usos - 1)][:n]
        if boas or not usos:
            out[p] = boas
    return out
