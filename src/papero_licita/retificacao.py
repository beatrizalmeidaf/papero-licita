"""O que mudou entre duas versões, cláusula a cláusula, e o que isso pode afetar."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import replace
from difflib import SequenceMatcher

from .fatos import FATOS, VETOS, extrair
from .fatos import PADROES as FATO
from .habilitacao import FORTE, analisar
from .habilitacao import PADROES as HAB
from .modelo import Clausula, Documento, dobrar

_SEM_NUM = re.compile(r"^\s*(?:\d{1,3}\.)*\d{0,3}[.)]?\s*[-–]?\s*")
_PAL = re.compile(r"\w+(?:[.,/]\w+)*%?|r\$")
PARECIDO = 0.55


def _chave(c: Clausula) -> str:
    return re.sub(r"\W+", " ", _SEM_NUM.sub("", dobrar(c.texto))).strip()


def _semelhanca(a: Counter, b: Counter) -> float:
    n = sum((a & b).values())
    return 2 * n / max(1, sum(a.values()) + sum(b.values()))


def _afeta(texto_antes: str, texto_depois: str) -> list[str]:
    a, b = dobrar(texto_antes), dobrar(texto_depois)
    pa, pb = _PAL.findall(a), _PAL.findall(b)
    mudou = (Counter(pa) - Counter(pb)) + (Counter(pb) - Counter(pa))
    out = []
    if any(re.search(r"\d", w) for w in mudou):
        out += [
            "fato:" + k
            for k, p in FATO.items()
            if (p.search(a) or p.search(b)) and not VETOS[k].search(a + b)
        ]
        out.append("numero_data_ou_valor")
    ha, hb = ({k for k, p in HAB.items() if p.search(t)} for t in (a, b))
    out += ["habilitacao:" + k for k in sorted(ha ^ hb)]
    if ha & hb and mudou:
        out += ["habilitacao:" + k for k in sorted(ha & hb)]
    if set(mudou) & {
        "nao",
        "vedado",
        "vedada",
        "salvo",
        "exceto",
        "dispensada",
        "dispensado",
        "facultado",
        "facultada",
    }:
        out.append("negacao_ou_excecao")
    if bool(FORTE.search(a)) != bool(FORTE.search(b)):
        out.append("obrigacao")
    return sorted(set(out))


def _de_imagem(d: Documento) -> bool:
    return sum(bool(c.ocr) for c in d.clausulas) > 0.2 * len(d.clausulas)


def _so_fatos(antes: Documento, depois: Documento) -> dict:
    """Uma das versões é digitalizada. Letra trocada pelo OCR faria cada cláusula parecer alterada:
    aqui só se comparam os valores, prazos e datas e os tipos de documento exigidos."""
    lados, cita = [], []
    for d in (antes, depois):
        achado: dict[str, dict] = {}
        for f in extrair([replace(d, igual_a="")]):
            achado.setdefault("fato:" + f.fato, {}).setdefault(str(f.valor), (f.clausula, f.janela(300)))
        ex = analisar([d]).exigencias
        cita.append({"habilitacao:" + e.tipo for e in ex})
        for e in ex:
            if e.situacao == "exigido" and e.tipo not in ("outro_documento", "sicaf"):
                achado.setdefault("habilitacao:" + e.tipo, {}).setdefault("", (e.clausula, e.trecho))
        lados.append(achado)
    out, iguais = [], 0
    for k in dict.fromkeys([*lados[0], *lados[1]]):
        a, b = (x.get(k, {}) for x in lados)
        iguais += len(a.keys() & b.keys())
        if k in cita[0] and k in cita[1]:
            continue  # nos dois; num deles sem clareza
        sai, entra = ([v for n, v in x.items() if n not in y] for x, y in ((a, b), (b, a)))
        # o mesmo valor está nos dois e um deles o repete com outro: não há como dizer que mudou
        if a.keys() & b.keys() and not (sai and entra):
            continue
        for n in range(max(len(sai), len(entra))):
            x, y = (v[n] if n < len(v) else None for v in (sai, entra))
            out.append({"mudanca": "alterada" if x and y else "removida" if x else "incluida",
                        "antes": x and x[0].citar(x[1]), "depois": y and y[0].citar(y[1]), "afeta": [k],
                        "_ab": (x and x[0].id, y and y[0].id)})  # fmt: skip
    return {
        "antes": antes.nome, "depois": depois.nome, "iguais": iguais, "parcial": False, "mudancas": out,
        "relevantes": len(out), "inseguras": sorted({*antes.inseguras, *depois.inseguras}), "por_imagem": True,
    }  # fmt: skip


def comparar(antes: Documento, depois: Documento) -> dict:
    """Pareia as cláusulas iguais (fora a numeração), depois as parecidas; o resto entrou ou saiu."""
    if _de_imagem(antes) or _de_imagem(depois):
        return _so_fatos(antes, depois)
    A = [c for c in antes.clausulas if _chave(c)]
    B = [c for c in depois.clausulas if _chave(c)]
    ka, kb = [_chave(c) for c in A], [_chave(c) for c in B]
    livres_a, livres_b, pares = set(range(len(A))), set(range(len(B))), []
    for tag, i1, i2, j1, _ in SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                livres_a.discard(i1 + k)
                livres_b.discard(j1 + k)
    onde = defaultdict(list)  # cláusula só movida de lugar
    for j in sorted(livres_b):
        onde[kb[j]].append(j)
    for i in sorted(livres_a):
        if onde.get(ka[i]):
            livres_b.discard(onde[ka[i]].pop(0))
            livres_a.discard(i)
    # texto que só foi cortado em outros blocos (a página quebrou em outro ponto)
    corrido_a, corrido_b = " ".join(ka), " ".join(kb)
    refeitas_a = {i for i in livres_a if len(ka[i]) > 12 and f" {ka[i]} " in f" {corrido_b} "}
    refeitas_b = {j for j in livres_b if len(kb[j]) > 12 and f" {kb[j]} " in f" {corrido_a} "}
    pa = {i: Counter(ka[i].split()) for i in livres_a}
    pb = {j: Counter(kb[j].split()) for j in livres_b}
    notas = []
    for i in livres_a:
        for j in livres_b:
            s = _semelhanca(pa[i], pb[j])
            if A[i].numero and A[i].numero == B[j].numero:
                s += 0.15
            if s >= PARECIDO:
                notas.append((s, -abs(i / len(A) - j / len(B)), i, j))
    for _, _, i, j in sorted(notas, reverse=True):
        if i in livres_a and j in livres_b:
            livres_a.discard(i)
            livres_b.discard(j)
            pares.append((i, j))
    # par em que um lado inteiro existe no outro documento é só quebra diferente
    pares = [(i, j) for i, j in pares if not (i in refeitas_a and j in refeitas_b)]
    livres_a -= refeitas_a
    livres_b -= refeitas_b
    # um arquivo que traz o outro dentro ("edital + anexos" × só o edital): o que sobra no
    # maior não entrou nem saiu
    iguais = len(A) - len(pares) - len(livres_a)
    parcial = max(len(A), len(B)) > 1.4 * min(len(A), len(B)) and iguais > 0.6 * min(len(A), len(B))
    if parcial and len(A) > len(B):
        livres_a = set()
    elif parcial:
        livres_b = set()
    out = []
    for i, j in sorted(pares, key=lambda p: p[1]):
        out.append({"mudanca": "alterada", "antes": A[i].citar(A[i].texto), "depois": B[j].citar(B[j].texto),
                    "afeta": _afeta(A[i].texto, B[j].texto), "_ab": (A[i].id, B[j].id)})  # fmt: skip
    for j in sorted(livres_b):
        out.append({"mudanca": "incluida", "antes": None, "depois": B[j].citar(B[j].texto), "afeta": _afeta("", B[j].texto), "_ab": (None, B[j].id)})  # fmt: skip
    for i in sorted(livres_a):
        out.append({"mudanca": "removida", "antes": A[i].citar(A[i].texto), "depois": None, "afeta": _afeta(A[i].texto, ""), "_ab": (A[i].id, None)})  # fmt: skip
    return {
        "antes": antes.nome, "depois": depois.nome, "iguais": iguais, "parcial": parcial,
        "mudancas": out, "relevantes": sum(bool(m["afeta"]) for m in out),
        "inseguras": sorted({*antes.inseguras, *depois.inseguras}),
    }  # fmt: skip


def nome_fato(chave: str) -> str:
    return FATOS[chave.split(":", 1)[1]][0] if chave.startswith("fato:") else chave


VERSAO = re.compile(r"retific|republic|atualizad|alterad|vers[ao]o|\bv\d\b|corrigid|novo\b")


def data_do_nome(nome: str) -> str:
    """A data que o nome do arquivo traz (24072026, 24-07-2026, 240726, 2026-07-24), ou ""."""
    n = nome.split("/")[-1]
    for padrao, ordem in (
        (r"(?<!\d)(20\d\d)[-_. ]?(\d\d)[-_. ]?(\d\d)(?!\d)", (0, 1, 2)),
        (r"(?<!\d)(\d\d)[-_. ]?(\d\d)[-_. ]?(20\d\d)(?!\d)", (2, 1, 0)),
        (r"(?<!\d)(\d\d)[-_. ]?(\d\d)[-_. ]?(2\d)(?!\d)", (2, 1, 0)),
    ):
        for m in re.finditer(padrao, n):
            a, me, d = (int(m.groups()[i]) for i in ordem)
            if 1 <= me <= 12 and 1 <= d <= 31:
                return f"{a % 100:02}-{me:02}-{d:02}"
    return ""


def _em_ordem(a: Documento, b: Documento) -> tuple[Documento, Documento]:
    """O mais antigo primeiro. Vale a ordem do pacote, a não ser que os nomes digam o contrário:
    duas datas diferentes, ou só o primeiro se dizer retificado."""
    da, db = data_do_nome(a.nome), data_do_nome(b.nome)
    if da and db:
        return (b, a) if da > db else (a, b)
    diz = [bool(VERSAO.search(dobrar(d.nome.split("/")[-1]))) for d in (a, b)]
    return (b, a) if diz == [True, False] else (a, b)


def versoes(docs: list[Documento]) -> list[tuple[Documento, Documento]]:
    """Pares de documentos do mesmo tipo e muito parecidos: versões um do outro, na ordem do
    pacote ou na das datas dos nomes. A pessoa pode inverter."""
    out = []
    for tipo in ("edital", "termo_referencia", "minuta_contrato", "etp"):
        ds = [d for d in docs if d.tipo == tipo and not d.igual_a and len(d.clausulas) >= 20]
        ks = [{_chave(c) for c in d.clausulas} for d in ds]
        for n in range(1, len(ds)):
            melhor = max(
                range(n),
                key=lambda m: (len(ks[m] & ks[n]) / max(1, min(len(ks[m]), len(ks[n]))), m),
            )
            if len(ks[melhor] & ks[n]) / max(1, min(len(ks[melhor]), len(ks[n]))) >= 0.4:
                out.append(_em_ordem(ds[melhor], ds[n]))
    return out


def substituidas(docs: list[Documento]) -> set[str]:
    """Versões antigas que saem da lista de exigências. Só quando a mais nova repete quase tudo
    (80%, nos dois sentidos): na dúvida os dois documentos ficam, para não sumir exigência."""
    fora = set()
    for a, b in versoes(docs):
        ka, kb = ({_chave(c) for c in d.clausulas} for d in (a, b))
        if len(ka & kb) >= 0.8 * max(len(ka), len(kb)):
            fora.add(a.nome)
    return fora
