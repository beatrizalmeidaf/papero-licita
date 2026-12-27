"""python ocr_latencia.py ocr DADOS CACHE | latencia DADOS

ocr: as páginas anotadas viram imagem (200 dpi, 0,4° de inclinação, ruído, JPEG 60) e passam
pelo OCR; compara com o texto digital e com a anotação.
latencia: segundos por processo, do arquivo ao relatório, num núcleo só e com 4.
"""

import io
import json
import os
import pickle
import re
import statistics as st
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from papero_licita import habilitacao, relatorio
from papero_licita.modelo import dobrar
from papero_licita.pacote import _pdf, abrir

AQUI = Path(__file__).parent


def _um(arg):
    import numpy as np
    import pypdfium2 as pdfium
    from PIL import Image

    g, pid, nome, dados, cache = arg
    d = next(x for x in pickle.load(open(cache / f"{pid}.pkl", "rb")) if x.nome == nome)
    if ".zip/" in nome:
        return None
    a, b = g["janela"]
    pags = sorted({c.pagina for c in d.clausulas[a : b + 1]})
    src = pdfium.PdfDocument(dados / pid / nome)
    rng = np.random.default_rng(0)
    ims = []
    for p in pags:
        im = src[p - 1].render(scale=200 / 72, grayscale=True).to_pil().rotate(0.4, fillcolor=255)
        x = np.clip(np.asarray(im, float) + rng.normal(0, 12, (im.height, im.width)), 0, 255).astype("uint8")
        f = io.BytesIO()
        Image.fromarray(x).save(f, "JPEG", quality=60)
        ims.append(Image.open(f))
    f = io.BytesIO()
    ims[0].save(f, "PDF", save_all=True, append_images=ims[1:], resolution=200)
    t = time.time()
    o = _pdf("ocr.pdf", f.getvalue(), True)
    t = time.time() - t
    o.tipo = "edital"
    pal = lambda cs: Counter(re.findall(r"\w{2,}", " ".join(dobrar(c.texto) for c in cs)))
    ref, lido = pal([c for c in d.clausulas if c.pagina in pags]), pal(o.clausulas)
    ouro = {t for ts in g["exige"].values() for t in ts} - {"outro_documento"}
    achou = {e.tipo for e in habilitacao.analisar([o]).exigencias}
    return sum((ref & lido).values()), sum(ref.values()), len(ouro & achou), len(ouro), len(pags), t


def ocr(dados, cache):
    div = json.loads((AQUI / "divisao.json").read_text())
    gs = json.loads((AQUI / "anotacao_habilitacao.json").read_text())["editais"]
    args = [(g, *div[g.get("lote", "teste")][g["n"]][:2], dados, cache) for g in gs if g.get("lote", "teste") in ("teste", "reserva")]
    with ProcessPoolExecutor(12) as ex:
        rs = [r for r in ex.map(_um, args) if r]
    s = [sum(r[k] for r in rs) for k in range(6)]
    print(f"{len(rs)} editais, {s[4]} páginas: palavras lidas {s[0]}/{s[1]} = {s[0] / s[1]:.3f}")
    print(f"tipos de documento anotados e achados (sempre como 'revisar'): {s[2]}/{s[3]} = {s[2] / s[3]:.3f}")
    print(f"OCR: {s[5] / s[4]:.2f} s por página, 1 núcleo")


def _tempo(arg):
    p, n = arg
    t = time.time()
    docs = abrir(p, processos=n)
    lido = time.time()
    relatorio.markdown(relatorio.montar(docs, json.loads((p / "processo.json").read_text())))
    return lido - t, time.time() - lido, sum(d.paginas for d in docs)


def latencia(dados):
    ps = [(p, 1) for p in sorted(dados.iterdir()) if (p / "processo.json").exists()]
    with ProcessPoolExecutor(12) as ex:
        rs = list(ex.map(_tempo, ps))
    tot = sorted(a + b for a, b, _ in rs)
    pg = sum(r[2] for r in rs)
    print(f"{len(rs)} processos, {pg} páginas, 1 núcleo por processo, sem GPU e sem LLM")
    print(f"mediana {st.median(tot):.1f} s; p95 {tot[int(0.95 * len(tot))]:.1f} s; pior {tot[-1]:.1f} s; {1000 * sum(tot) / pg:.0f} ms por página")
    print(f"leitura do PDF {sum(r[0] for r in rs) / sum(tot):.0%} do tempo, regras e relatório {sum(r[1] for r in rs) / sum(tot):.0%}")


if __name__ == "__main__":
    if sys.argv[1] == "ocr":
        ocr(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        latencia(Path(sys.argv[2]))
