"""Sorteia o teste cego fora do pregão eletrônico: N editais de cada modalidade.

python sortear_modalidades.py DADOS CACHE N   (DADOS/m4, m5, m7, m8, m12; grava o lote "modalidades")

Mesma janela do sortear.py: as 60 cláusulas seguidas com mais nomes de documento. Aqui vale também
o aviso de contratação direta, e bastam 4 nomes, porque a dispensa pede menos.
"""

import json
import pickle
import random
import re
import sys
from pathlib import Path

from papero_licita.modelo import dobrar

DIV = Path(__file__).parent / "divisao.json"
INICIO = re.compile(r"^\W*([\d.]+|[a-z]{1,4}[).])?\W*(copias? d\w |apresentacao d\w )?(certid|declarac|atestad|prova d|comprova|balanco|contrato social|ato constitutivo|registro (comercial|no|na|ou))")

if __name__ == "__main__":
    dados, cache, n = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    div = json.loads(DIV.read_text())
    usados = {p.split("_")[0] for k in div if k != "modalidades" for p, *_ in div[k]}
    div["modalidades"] = []
    for m in ("m4", "m5", "m7", "m8", "m12"):
        lista = []
        for pasta in sorted((dados / m).iterdir()):
            p = cache / f"{pasta.name}.pkl"
            if not p.exists() or p.stem.split("_")[0] in usados:
                continue
            melhor = (0, "", [])
            for d in pickle.load(open(p, "rb")):
                if d.tipo not in ("edital", "termo_referencia", "aviso") or d.igual_a:
                    continue
                v = [bool(INICIO.search(dobrar(c.texto))) for c in d.clausulas]
                if not v:
                    continue
                a = max(range(max(1, len(v) - 60)), key=lambda i: sum(v[i : i + 60]))
                melhor = max(melhor, (sum(v[a : a + 60]), d.nome, [a, min(len(v), a + 60) - 1]))
            if melhor[0] >= 4:
                lista.append([p.stem, *melhor[1:], m])
        random.Random(2027).shuffle(lista)
        print(m, len(lista), "elegíveis")
        for x in lista[:n]:
            usados.add(x[0].split("_")[0])
        div["modalidades"] += lista[:n]
    DIV.write_text(json.dumps(div, ensure_ascii=False, indent=1))
