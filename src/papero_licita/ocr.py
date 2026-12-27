"""OCR das páginas sem texto, com Tesseract (pacote `tesserocr`, que já traz o programa).

Precisa do modelo de português: por.traineddata em TESSDATA_PREFIX.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

ITEM = re.compile(r"^\W*(?:\d{1,2}(?:\.\d{1,3})+\.?|\d{1,2}[.)]|[a-z]{1,4}[).])\s")
Linha = tuple[str, list[float], float, bool]  # texto, caixa em pontos, confiança, abre bloco


def disponivel() -> bool:
    try:
        import tesserocr
    except ImportError:
        return False
    pasta = os.environ.get("TESSDATA_PREFIX", "")
    if pasta:
        return (Path(pasta) / "por.traineddata").exists()
    return "por" in tesserocr.get_languages()[1]


def paragrafos(linhas: list[Linha]) -> list[tuple[str, list[float], float]]:
    """Junta as linhas do OCR; bloco novo ou começo de item abre outro parágrafo. A confiança do
    parágrafo é a da pior linha: basta uma mal lida para o texto não ser seguro."""
    out: list[tuple[str, list[float], float]] = []
    for texto, cx, conf, abre in linhas:
        if abre or ITEM.match(texto) or not out:
            out.append((texto, list(cx), conf))
            continue
        t, a, c = out[-1]
        t = t[:-1] + texto if t.endswith("-") else t + " " + texto
        out[-1] = (t, [min(a[0], cx[0]), min(a[1], cx[1]), max(a[2], cx[2]), max(a[3], cx[3])], min(c, conf))  # fmt: skip
    return out


def _linhas(api, imagem, escala: float) -> list[Linha]:
    from tesserocr import RIL, iterate_level

    api.SetImage(imagem)
    api.SetSourceResolution(round(72 * escala))
    api.Recognize()
    out: list[Linha] = []
    it = api.GetIterator()
    if it is None:
        return out
    for x in iterate_level(it, RIL.TEXTLINE):
        if x.Empty(RIL.TEXTLINE):
            continue
        texto = " ".join((x.GetUTF8Text(RIL.TEXTLINE) or "").split())
        cx = x.BoundingBox(RIL.TEXTLINE)
        if texto and cx:
            out.append((texto, [round(v / escala, 1) for v in cx], x.Confidence(RIL.TEXTLINE), x.IsAtBeginningOf(RIL.PARA)))  # fmt: skip
    return out


def _media(ls: list[Linha]) -> float:
    n = sum(len(t) for t, *_ in ls)
    return sum(c * len(t) for t, _, c, _ in ls) / n if n else 0.0


def ler_paginas(
    dados: bytes, paginas: list[int], dpi: int = 200
) -> list[tuple[int, list[tuple[str, list[float] | None, float]]]]:
    """De cada página, os parágrafos com a caixa (em pontos) e a confiança de 0 a 100."""
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")  # quem divide o trabalho é o `abrir`
    import pypdfium2 as pdfium

    try:
        import tesserocr
    except ImportError as e:
        raise RuntimeError("OCR pedido sem o pacote: pip install 'papero-licita[ocr]'") from e
    pdf = pdfium.PdfDocument(dados)
    pasta = os.environ.get("TESSDATA_PREFIX", "")
    out = []
    with tesserocr.PyTessBaseAPI(lang="por", **({"path": pasta} if pasta else {})) as api:
        for p in paginas:
            pagina = pdf[p - 1]
            escala = min(dpi / 72, 5000 / max(pagina.get_size()))
            im = pagina.render(scale=escala, grayscale=True).to_pil()
            ls = _linhas(api, im, escala)
            virada = False
            if ls and _media(ls) < 60:  # folha digitalizada de lado ou de cabeça para baixo
                for g in (90, 270, 180):
                    outra = _linhas(api, im.rotate(g, expand=True), escala)
                    if _media(outra) > max(_media(ls), 60) + 10:
                        ls, virada = outra, True
                        break
            out.append((p, [(t, None if virada else cx, c) for t, cx, c in paragrafos(ls)]))
            pagina.close()
    return out
