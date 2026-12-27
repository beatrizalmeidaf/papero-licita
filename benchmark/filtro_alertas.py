"""Filtro de alertas por LLM.

python filtro_alertas.py entrada SAIDA.json CACHE=PASTA_PNCP ...     monta os pedidos para llm_local.py
python filtro_alertas.py medir ENTRADA.json RESPOSTAS.json ROTULOS.json
ROTULOS: {"nome do cache": {"procedem": [["cnpj8", "fato"], ...]}}
"""
import glob, json, pickle, sys
from pathlib import Path
from papero_licita import fatos
from papero_licita.modelo_llm import PEDIDO_ALERTA, aplicar_filtro, pergunta_alerta


def entrada(saida, *pares):
    ps = []
    for par in pares:
        cache, pasta = par.split("=")
        for f in sorted(glob.glob(cache + "/*.pkl")):
            pid = Path(f).stem
            with open(f, "rb") as h: docs = pickle.load(h)
            for a in fatos.contradicoes(docs, json.loads((Path(pasta) / pid / "processo.json").read_text())):
                ps.append({"lote": Path(cache).name, "n": len(ps), "pid": pid, "alerta": a, "clausulas": pergunta_alerta(a)})
    Path(saida).write_text(json.dumps({"sistema": PEDIDO_ALERTA, "pedidos": ps}, ensure_ascii=False, default=str))
    print(len(ps), "alertas")


def medir(ent, resp, rot, detalhe=""):
    ps = json.loads(Path(ent).read_text())["pedidos"]; R = json.loads(Path(resp).read_text())
    por = {r["n"]: r["itens"] for r in R["respostas"]}; rot = json.loads(Path(rot).read_text())
    falta = [p["n"] for p in ps if p["n"] not in por]
    if falta: raise SystemExit(f"respostas incompletas: faltam {len(falta)} de {len(ps)}")
    tot = {}
    for p in ps:
        if p["lote"] not in rot: continue
        a = p["alerta"]; real = [p["pid"][:8], a["fato"]] in rot[p["lote"]]["procedem"]
        ruido = aplicar_filtro(a, por.get(p["n"], []))
        for k in (p["lote"], "total"):
            t = tot.setdefault(k, [0, 0, 0, 0]); t[0] += real; t[1] += 1; t[2] += real and not ruido; t[3] += not ruido
        if detalhe and real == ruido:
            print("PERDEU" if real else "passou ruído", p["lote"], p["pid"][:8], a["fato"], [(v["valor"], v["recusado"]) for v in a["valores"]], a["pncp"])
    for k, (r, n, rk, nk) in tot.items():
        print(f"{k}: sem filtro {r}/{n} ({r/n:.0%}) | com filtro {rk}/{nk} ({rk/max(nk,1):.0%}); reais mantidos {rk}/{r}")


if __name__ == "__main__":
    {"entrada": entrada, "medir": medir}[sys.argv[1]](*sys.argv[2:])
