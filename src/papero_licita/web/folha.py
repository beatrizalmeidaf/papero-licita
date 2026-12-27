"""Roda num processo à parte, com tempo e memória limitados: separa os PDFs do pacote e desenha
páginas. O PDF vem de fora, e um arquivo ruim não pode derrubar o servidor.

python -m papero_licita.web.folha separar PACOTE DESTINO
python -m papero_licita.web.folha imagem PDF PAGINA SAIDA.png [x0,y0,x1,y1]
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def limitar() -> None:
    mb = int(os.environ.get("PAPERO_LIMITE_MB", "0"))
    if mb:
        try:
            import resource
        except ImportError:  # Windows
            return
        resource.setrlimit(resource.RLIMIT_AS, (mb * 1_000_000, mb * 1_000_000))


def separar(pacote: Path, destino: Path) -> dict[str, str]:
    from ..pacote import listar

    destino.mkdir(parents=True, exist_ok=True)
    indice = {}
    for nome, dados in listar(pacote)[0]:
        if b"%PDF" in dados[:1024]:
            indice[nome] = f"{len(indice)}.pdf"
            (destino / indice[nome]).write_bytes(dados)
    (destino / "indice.json").write_text(json.dumps(indice, ensure_ascii=False), encoding="utf-8")
    return indice


def imagem(pdf: Path, pagina: int, saida: Path, caixa: list[float] | None = None) -> None:
    """A página em PNG, com o trecho destacado quando a posição dele é conhecida."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageChops, ImageDraw

    doc = pdfium.PdfDocument(pdf)
    if not 1 <= pagina <= len(doc):
        raise ValueError("página não existe")
    p = doc[pagina - 1]
    escala = min(2.0, 2200 / max(p.get_size()))
    img = p.render(scale=escala).to_pil().convert("RGB")
    if caixa:
        x0, y0, x1, y1 = (v * escala for v in caixa)
        marca = Image.new("RGB", img.size, "white")
        ImageDraw.Draw(marca).rectangle((x0 - 4, y0 - 3, x1 + 4, y1 + 3), fill=(255, 230, 92))
        img = ImageChops.multiply(img, marca)
    temporaria = saida.with_suffix(f".{os.getpid()}.tmp")
    img.save(temporaria, "PNG")
    temporaria.replace(saida)


if __name__ == "__main__":
    limitar()
    que, *a = sys.argv[1:]
    if que == "separar":
        separar(Path(a[0]), Path(a[1]))
    else:
        imagem(Path(a[0]), int(a[1]), Path(a[2]), [float(v) for v in a[3].split(",")] if len(a) > 3 else None)  # fmt: skip
