"""Roda num processo à parte, com tempo e memória limitados: separa os PDFs do pacote e desenha
páginas. O PDF vem de fora, e um arquivo ruim não pode derrubar o servidor.

python -m papero_licita.web.folha separar PACOTE DESTINO
python -m papero_licita.web.folha marcar PDFS RELATORIO.json DESTINO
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


def marcar(pdfs: Path, relatorio: Path, destino: Path) -> Path | None:
    """Os originais com os trechos marcados: um PDF, ou um ZIP se houver marcas em vários."""
    import zipfile

    from ..marcado import marcar as pinta
    from ..marcado import marcas

    indice = json.loads((pdfs / "indice.json").read_text(encoding="utf-8"))
    m = marcas(json.loads(relatorio.read_text(encoding="utf-8")))
    prontos = [(n, pinta((pdfs / indice[n]).read_bytes(), m[n])) for n in indice if n in m]
    if not prontos:
        return None
    saida = destino / ("marcado.pdf" if len(prontos) == 1 else "marcado.zip")
    temporaria = destino / f"marcado.{os.getpid()}.tmp"
    if len(prontos) == 1:
        temporaria.write_bytes(prontos[0][1])
    else:
        with zipfile.ZipFile(temporaria, "w", zipfile.ZIP_DEFLATED) as z:
            for k, (n, b) in enumerate(prontos, 1):
                z.writestr(f"{k:02} {Path(n).stem[-80:]} (marcado).pdf", b)
    temporaria.replace(saida)
    return saida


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
    elif que == "marcar":
        marcar(Path(a[0]), Path(a[1]), Path(a[2]))
    else:
        imagem(Path(a[0]), int(a[1]), Path(a[2]), [float(v) for v in a[3].split(",")] if len(a) > 3 else None)  # fmt: skip
