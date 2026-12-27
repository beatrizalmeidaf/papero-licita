"""OCR das páginas sem texto, com Tesseract (pacote `tesserocr`, que já traz o programa).

Precisa do modelo de português: por.traineddata em TESSDATA_PREFIX.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator

ITEM = re.compile(r"^\W*(?:\d{1,2}(?:\.\d{1,3})+\.?|\d{1,2}[.)]|[a-z]{1,4}[).])\s")


def paragrafos(texto: str) -> list[str]:
    """Junta as linhas do OCR; linha em branco ou começo de item abre outro parágrafo."""
    out: list[str] = []
    novo = True
    for linha in texto.splitlines():
        linha = " ".join(linha.split())
        if not linha:
            novo = True
            continue
        if novo or ITEM.match(linha) or not out:
            out.append(linha)
        elif out[-1].endswith("-"):
            out[-1] = out[-1][:-1] + linha
        else:
            out[-1] += " " + linha
        novo = False
    return out


def ler_paginas(
    dados: bytes, paginas: list[int], dpi: int = 200
) -> Iterator[tuple[int, list[str]]]:
    import pypdfium2 as pdfium

    try:
        import tesserocr
    except ImportError as e:
        raise RuntimeError("OCR pedido sem o pacote: pip install 'papero-licita[ocr]'") from e
    pdf = pdfium.PdfDocument(dados)
    pasta = os.environ.get("TESSDATA_PREFIX", "")
    with tesserocr.PyTessBaseAPI(lang="por", **({"path": pasta} if pasta else {})) as api:
        for p in paginas:
            api.SetImage(pdf[p - 1].render(scale=dpi / 72, grayscale=True).to_pil())
            api.SetSourceResolution(dpi)
            yield p, paragrafos(api.GetUTF8Text())
