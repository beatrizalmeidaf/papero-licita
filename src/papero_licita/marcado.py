"""O PDF original com os trechos marcados, como quem passou o marca-texto. Cada marca é uma anotação
com comentário: o leitor de PDF lista todas, e o conteúdo da página não muda."""

from __future__ import annotations

import ctypes
import io
from collections import defaultdict

from .habilitacao import TIPOS

CORES = {"exigido": (255, 224, 70), "revisar": (255, 190, 120), "mudou": (140, 225, 170), "difere": (255, 160, 160)}  # fmt: skip


def marcas(rel: dict) -> dict[str, dict[tuple, list[tuple[str, str]]]]:
    """{documento: {(página, caixa): [(cor, comentário)]}}"""
    from .relatorio_pdf import _dito, _efeito, _nome

    out: dict = defaultdict(lambda: defaultdict(list))

    def poe(f, cor, nota):
        if f and f.get("pagina") and f.get("bbox"):
            v = out[f["documento"]][f["pagina"], tuple(f["bbox"])]
            if (cor, nota) not in v:
                v.append((cor, nota))

    for e in rel["exigencias"]:
        diz = "Documento exigido: " if e["situacao"] == "exigido" else "Talvez exigido: "
        poe(e["fonte"], e["situacao"], diz + _nome(TIPOS[e["tipo"]][1] if e["tipo"] in TIPOS else e["nome"]))
    for c in rel["contradicoes"]:
        if not c.get("provavel_ruido"):
            for v in c["valores"]:
                for f in v["fontes"]:
                    poe(f, "difere", f"{c['nome']}: aqui é {_dito(v['valor'])}, em outro trecho é diferente")
    for r in rel["retificacoes"]:
        for m in r["mudancas"]:
            if m["afeta"]:
                poe(m["antes"], "mudou", f"Mudou na versão nova: {_efeito(m)}")
                poe(m["depois"], "mudou", f"Mudou em relação à versão anterior: {_efeito(m)}")
    return out


def marcar(dados: bytes, trechos: dict[tuple, list[tuple[str, str]]]) -> bytes:
    import pypdfium2 as pdfium
    import pypdfium2.raw as c

    pdf = pdfium.PdfDocument(dados)
    por_pagina = defaultdict(list)
    for (p, caixa), notas in trechos.items():
        por_pagina[p].append((caixa, notas))
    for p, lista in por_pagina.items():
        if not 1 <= p <= len(pdf):
            continue
        pagina = pdf[p - 1]
        w, h = pagina.get_size()

        def ponto(x, y, pagina=pagina, w=w, h=h):  # da vista (alto à esquerda) para o espaço da página
            a, b = ctypes.c_double(), ctypes.c_double()
            c.FPDF_DeviceToPage(pagina, 0, 0, round(w * 10), round(h * 10), 0, round(x * 10), round(y * 10), a, b)
            return a.value, b.value

        for (x0, y0, x1, y1), notas in lista:
            cantos = [ponto(x, y) for x, y in ((x0 - 1, y0 - 1), (x1 + 1, y0 - 1), (x0 - 1, y1 + 1), (x1 + 1, y1 + 1))]
            nota = c.FPDFPage_CreateAnnot(pagina, c.FPDF_ANNOT_HIGHLIGHT)
            if not nota:
                continue
            xs, ys = [x for x, _ in cantos], [y for _, y in cantos]
            c.FPDFAnnot_SetRect(nota, c.FS_RECTF(min(xs), max(ys), max(xs), min(ys)))
            c.FPDFAnnot_AppendAttachmentPoints(nota, c.FS_QUADPOINTSF(*(v for q in cantos for v in q)))
            cor = next(k for k in ("difere", "mudou", "exigido", "revisar") if any(k == x for x, _ in notas))
            c.FPDFAnnot_SetColor(nota, c.FPDFANNOT_COLORTYPE_Color, *CORES[cor], 255)
            for chave, valor in (("Contents", "\n".join(n for _, n in notas)), ("T", "Papero Licita")):
                bruto = (valor + "\0").encode("utf-16-le")
                buf = (c.FPDF_WCHAR * (len(bruto) // 2)).from_buffer_copy(bruto)
                c.FPDFAnnot_SetStringValue(nota, chave.encode(), buf)
            c.FPDFAnnot_SetFlags(nota, 4)  # aparece também na impressão
            c.FPDFPage_CloseAnnot(nota)
        pagina.close()
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()
