"""Acha no PNCP o contrato que a pessoa enviou em PDF.

O contrato em papel nem sempre diz quando o prazo começa (conta da publicação, da ordem de serviço), e o cadastro do
PNCP diz. Só vale quando o órgão e o fornecedor são os do arquivo e mais alguma coisa confirma; na dúvida, não acha nada.
"""

from __future__ import annotations

import re
from datetime import date

from .modelo import dobrar

CAMPOS = ("valor", "assinatura", "inicio", "fim")


def _numero(s: str | None) -> tuple[int, int] | None:
    """ "Contrato nº 007/2025", "7/2025" e "00007/25" são o mesmo número."""
    m = re.search(r"(\d{1,6})\s*[./-]\s*(?:[A-Za-z]+\s*[./-]\s*)?(20\d\d|\d\d)(?!\d)", (s or "").replace("CT", ""))
    return (int(m[1]), int(m[2]) % 100) if m else None


def _dias(a: str | None, b: str | None) -> int | None:
    try:
        return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)
    except (TypeError, ValueError):
        return None


def nota(ficha: dict, r: dict) -> int:
    """Quanto o contrato `r` do PNCP parece o do arquivo."""
    n = 0
    a, b = _numero(ficha.get("numero")), _numero(r.get("numero"))
    if a and b:
        n += 4 if a == b else -2
    v, w = ficha.get("valor"), r.get("valor")
    if v and w:
        n += 4 if abs(v - w) < 0.02 else 2 if abs(v - w) <= 0.02 * w else -1
    d = _dias(ficha.get("assinatura"), r.get("assinatura"))
    if d is not None:
        n += 3 if d <= 1 else 2 if d <= 15 else 0 if d <= 60 else -3
    f = _dias(ficha.get("fim"), r.get("fim"))
    if f is not None:
        n += 2 if f <= 1 else 1 if f <= 15 else 0
    return n


def _mesmo_lugar(ficha: dict, r: dict) -> bool:
    o = dobrar(ficha.get("orgao") or "")
    return bool(o) and (dobrar(r["municipio"] or "-") in o or dobrar(r["orgao"] or "-") in o)


def achar(ficha: dict, indice, meus: tuple[str, ...] = ()) -> dict | None:
    """`meus`: CNPJs da empresa de quem enviou, para quando o do arquivo não deu para ler."""
    raizes = list(dict.fromkeys(c[:8] for c in [*(ficha.get("cnpjs") or []), *meus]))[:10]
    notas = []
    for raiz in raizes:
        for r in indice.do_fornecedor(raiz):
            orgao = r["orgao_cnpj"][:8]
            if orgao == raiz:
                continue
            n = nota(ficha, r)
            # o contrato às vezes traz o CNPJ do fundo ou da prefeitura, e o PNCP o do outro: aí o resto precisa bater mais
            # (e o lugar também: o mesmo fornecedor assina contratos iguais, no mesmo dia, com órgãos vizinhos)
            if n >= 5 and orgao in raizes or n >= 7 and _mesmo_lugar(ficha, r):
                notas.append((n + 2 * (orgao in raizes), r))
    if not notas:
        return None
    alto = max(n for n, _ in notas)
    melhores = [r for n, r in notas if n == alto]
    # o mesmo contrato publicado duas vezes serve; dois contratos diferentes empatados, não
    return melhores[0] if len({tuple(r[c] for c in CAMPOS) for r in melhores}) == 1 else None
