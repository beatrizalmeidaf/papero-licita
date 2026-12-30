"""Baixa do PNCP processos completos (todos os arquivos de cada contratação).

python coletar.py DESTINO --de 20261101 --ate 20261130 --n 60 [--modalidade 6]

Modalidades do PNCP: 1 leilão eletrônico, 2 diálogo competitivo, 3 concurso, 9 inexigibilidade,
10 manifestação de interesse, 11 pré-qualificação, 13 leilão presencial, 4 concorrência eletrônica, 5 concorrência presencial, 6 pregão eletrônico,
7 pregão presencial, 8 dispensa (só com aviso, em que há disputa), 12 credenciamento.
"""
import argparse, json, re, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

C = "https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao"
A = "https://pncp.gov.br/api/pncp/v1/orgaos/{}/compras/{}/{}/arquivos"
MAX = 40_000_000
INSTRUMENTO = {8: (2,), 2: (1, 2, 3, 4), 9: (1, 2, 3, 4), 10: (1, 2, 3, 4)}  # 1 edital, 2 aviso, 3 ato que autoriza a contratação direta

def get(url, **k):
    for i in range(3):
        try:
            r = requests.get(url, timeout=40, **k)
            if r.status_code == 200: return r
        except requests.RequestException: pass
        time.sleep(1 + 2 * i)

def pagina(de, ate, mod, pg):
    r = get(C, params=dict(dataInicial=de, dataFinal=ate, codigoModalidadeContratacao=mod, pagina=pg, tamanhoPagina=50))
    return r.json().get("data", []) if r else []

def baixar(c, dest):
    o = c["orgaoEntidade"]
    pid = re.sub(r"\W+", "_", c["numeroControlePNCP"])
    d = dest / pid
    if (d / "processo.json").exists(): return pid, "ja"
    r = get(A.format(o["cnpj"], c["anoCompra"], c["sequencialCompra"]))
    if not r: return pid, "sem lista"
    arqs = r.json(); d.mkdir(parents=True, exist_ok=True)
    for n, a in enumerate(arqs):
        f = get(a.get("url") or a.get("uri"), stream=True)
        if not f: a["erro"] = "download"; continue
        body, prazo = b"", time.time() + 120
        for ch in f.iter_content(1 << 18):
            body += ch
            if len(body) > MAX or time.time() > prazo: break
        if len(body) > MAX: a["erro"] = "grande"; continue
        if time.time() > prazo: a["erro"] = "lento"; continue
        cd = f.headers.get("content-disposition", "")
        m = re.search(r'filename="?([^";]+)', cd)
        nome = re.sub(r"[^\w.\- ]+", "_", m.group(1) if m else f"arquivo{n}")
        ext = {b"%PDF": ".pdf", b"PK\x03\x04": ".zip", b"Rar!": ".rar"}.get(body[:4], "")
        if "." not in nome[-6:]: nome += ext
        (d / f"{n:02}_{nome[-90:]}").write_bytes(body); a["arquivo"] = f"{n:02}_{nome[-90:]}"
    (d / "processo.json").write_text(json.dumps({"contratacao": c, "arquivos": arqs}, ensure_ascii=False, indent=1))
    return pid, len(arqs)

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("dest", type=Path); p.add_argument("--de", default="20261101"); p.add_argument("--ate", default="20261130"); p.add_argument("--n", type=int, default=60); p.add_argument("--modalidade", type=int, default=6)
    a = p.parse_args(); t0 = time.time()
    with ThreadPoolExecutor(6) as ex:
        cs = [c for l in ex.map(lambda pg: pagina(a.de, a.ate, a.modalidade, pg), range(1, 60, 7) if a.modalidade in (6, 8) else range(1, 11)) for c in l]
        por, sel = {}, []
        for c in cs:  # no máximo 1 por órgão, alternando as esferas
            o = c["orgaoEntidade"]
            if o["cnpj"] in por or c["tipoInstrumentoConvocatorioCodigo"] not in INSTRUMENTO.get(a.modalidade, (1,)): continue
            por[o["cnpj"]] = 1; sel.append(c)
        esf = {}
        for c in sel: esf.setdefault(c["orgaoEntidade"]["esferaId"], []).append(c)
        print({k: len(v) for k, v in esf.items()})
        fila = []
        while len(fila) < a.n and any(esf.values()):
            for v in esf.values():
                if v: fila.append(v.pop(0))
        for r in ex.map(lambda c: baixar(c, a.dest), fila[: a.n]): print(*r, flush=True)
    print("%.0fs" % (time.time() - t0))
