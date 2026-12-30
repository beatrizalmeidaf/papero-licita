"""A data do orçamento estimado, tirada do edital. É dela que a lei conta o ano do reajuste
(Lei 14.133/2021, art. 25, § 7º), e o PNCP só publica a da assinatura do contrato.

Só responde quando o edital diz uma data só, ou datas do mesmo mês: o índice é mensal, a conta é a mesma."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import pypdfium2 as pdfium

from . import pacote, pncp
from .contrato_lido import _MES
from .modelo import dobrar

_DIA = r"(\d{1,2})[oº]?(?:[/.](\d{1,2})[/.]| de ([a-z]{4,9}) de )(\d{4})\b"
_DATA = re.compile(r"\borcamento(?: estimado| estimativo| de referencia)?[^.;\d]{0,70}(?:\(fls?\. ?\d+[^)]{0,30}\)[^.;\d]{0,20})?" + _DIA)
_FALA = re.compile(r"reajust|repactu|interregno|data-? ?base|data (?:de|do|da elaboracao do) orcamento")
_SERVE = re.compile(r"edital|termo de referencia|\btr\b|minuta|contrato|projeto basico|anexo")
MAXIMO = 40_000_000  # bytes; acima disso são plantas e projetos

Pagina = tuple[str, int, str]  # documento, página, texto


def paginas(pasta: Path) -> Iterable[Pagina]:
    for nome, dados in pacote.listar(pasta)[0]:
        if dados[:5] == b"%PDF-":
            try:
                pdf = pdfium.PdfDocument(dados)
            except pdfium.PdfiumError:
                continue
            for i in range(min(len(pdf), 400)):
                pg = pdf[i]
                tx = pg.get_textpage()
                yield nome, i + 1, tx.get_text_bounded()
                tx.close()
                pg.close()
            pdf.close()
        elif nome.lower().endswith((".docx", ".odt", ".rtf", ".doc")):
            d = pacote.ler(nome, dados)
            yield nome, 1, " ".join(c.texto for c in d.clausulas)


def na_pagina(ps: Iterable[Pagina], ate: date) -> dict | None:
    """`ate`: a assinatura do contrato. Orçamento depois disso é erro de digitação."""
    v: dict[date, dict] = {}
    for nome, n, texto in ps:
        if "or" not in texto:
            continue
        original = " ".join(texto.replace("\u00ad", "").replace("\ufffe", "-").split())
        t = dobrar(original)
        for m in _DATA.finditer(t):
            if not _FALA.search(t[max(0, m.start() - 260) : m.end() + 60]):
                continue
            try:
                dia = date(int(m[4]), int(m[2]) if m[2] else _MES.index(m[3]) + 1, int(m[1]))
            except ValueError:
                return None
            if ate - timedelta(730) <= dia <= ate:
                trecho = original[max(0, m.start() - 160) : m.end() + 5]
                v.setdefault(dia, {"data": dia.isoformat(), "documento": nome, "pagina": n, "trecho": trecho[trecho.find(" ") + 1 :]})
    if not v or len({(x.year, x.month) for x in v}) > 1:
        return None
    return v[max(v)]


def procurar(compra: str, ate: date, tempo: int = 120) -> dict | None:
    """O mesmo que `baixar_e_ler`, em outro processo: o leitor de PDF não serve a duas linhas de execução, e o
    arquivo vem de fora. Levanta `OSError` se o PNCP não responder."""
    try:
        r = subprocess.run([sys.executable, "-m", __name__, compra, ate.isoformat()], capture_output=True, text=True, timeout=tempo, start_new_session=True)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode:
        raise OSError("o PNCP não respondeu")
    return json.loads(r.stdout.strip().splitlines()[-1])


def baixar_e_ler(compra: str, ate: date) -> dict | None:
    cnpj, ano, seq = pncp.identificar(compra)
    base = f"/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos"
    try:
        lista = pncp._pega(base).json()
        servem = [a for a in lista if _SERVE.search(dobrar(f"{a.get('titulo') or ''} {a.get('tipoDocumentoNome') or ''}"))] or lista
        with tempfile.TemporaryDirectory(prefix="papero-orc-") as p:
            pncp._arquivos(base, servem[:12], Path(p), MAXIMO)
            return na_pagina(paginas(Path(p)), ate)
    except ValueError:  # não publicado, ou grande demais
        return None


if __name__ == "__main__":
    print(json.dumps(baixar_e_ler(sys.argv[1], date.fromisoformat(sys.argv[2])), ensure_ascii=False))
