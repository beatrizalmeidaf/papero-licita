"""python ocr_latencia.py ocr CACHE DADOS [DADOS ...] | latencia DADOS

ocr: as páginas anotadas viram imagem (200 dpi, 0,4° de inclinação, ruído, JPEG 60) e passam
pelo OCR; compara os tipos "exigido" com a anotação, ao lado do mesmo trecho em texto digital.
latencia: segundos por processo, do arquivo ao relatório, num núcleo só.
"""

import io
import json
import os
import pickle
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from papero_licita import habilitacao, pacote, relatorio
from papero_licita.modelo import Documento
from papero_licita.pacote import abrir

AQUI = Path(__file__).parent


def _um(arg):
    import numpy as np
    import pypdfium2 as pdfium
    from PIL import Image

    g, pid, nome, origem, cache = arg
    d = next((x for x in pickle.load(open(cache / f"{pid}.pkl", "rb")) if x.nome == nome), None)
    dados = dict(pacote.listar(origem)[0]).get(nome, b"")
    if d is None or b"%PDF" not in dados[:1024]:
        return None
    a, b = g["janela"]
    pags = sorted({c.pagina for c in d.clausulas[a : b + 1]})
    src = pdfium.PdfDocument(dados)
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
    o = pacote._pdf("ocr.pdf", f.getvalue())
    pacote._por_ocr(o, pacote._ocr(f.getvalue(), pacote.sem_texto(o)))
    t = time.time() - t
    o.tipo = "edital"
    fora = {"outro_documento", "sicaf"}
    ouro = {t for ts in g["exige"].values() for t in ts} - fora
    conta = []
    for doc in (Documento(nome, "edital", [c for c in d.clausulas if c.pagina in pags]), o):
        ex = {e.tipo for e in habilitacao.analisar([doc]).exigencias if e.situacao == "exigido"} - fora
        conta += [len(ex & ouro), len(ex)]
    return *conta, len(ouro), len(pags), t


def ocr(cache, pastas):
    div = json.loads((AQUI / "divisao.json").read_text())
    gs = json.loads((AQUI / "anotacao_habilitacao.json").read_text())["editais"]
    args = []
    for g in gs:
        if g.get("lote", "teste") in ("cego2", "cego3", "cego4", "modalidades"):
            pid, nome = div[g["lote"]][g["n"]][:2]
            origem = next((p / pid for p in pastas if (p / pid).exists()), None)
            if origem and (cache / f"{pid}.pkl").exists():
                args.append((g, pid, nome, origem, cache))
    with ProcessPoolExecutor(24) as ex:
        rs = [r for r in ex.map(_um, args) if r]
    s = [sum(r[k] for r in rs) for k in range(7)]
    print(f"{len(rs)} editais, {s[5]} páginas; tipos de documento por edital, só 'exigido'")
    for nome, h, n in (("texto digital", s[0], s[1]), ("imagem com OCR", s[2], s[3])):
        print(f"{nome}: achados {h}/{s[4]} = {h / s[4]:.3f}; certos {h}/{n} = {h / n:.3f}")
    print(f"OCR: {s[6] / s[5]:.2f} s por página, 1 núcleo")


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
        ocr(Path(sys.argv[2]), [Path(p) for p in sys.argv[3:]])
    else:
        latencia(Path(sys.argv[2]))
