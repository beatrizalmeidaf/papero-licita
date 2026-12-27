"""Sorteia os editais do teste cego e a janela a anotar, antes de qualquer mudança de regra.

python sortear.py CACHE LOTE N   (grava em divisao.json; nada do texto é mostrado)

A janela são as 70 cláusulas seguidas com mais palavras de documento, escolhidas por uma lista
curta que não depende das regras do auditor.
"""

import json
import pickle
import random
import re
import sys
from pathlib import Path

from papero_licita.modelo import dobrar

DIV = Path(__file__).parent / "divisao.json"
# cego2 usou uma lista solta, com "registro", que caiu em atas de registro de preços; cego3
# conta só cláusulas que começam com nome de documento, no edital ou no termo de referência
PISTA = re.compile(r"certid|declarac|atestad|prova de|comprova|balanco|registro|contrato social|habilitac")
INICIO = re.compile(r"^\W*([\d.]+|[a-z]{1,4}[).])?\W*(copias? d\w |apresentacao d\w )?(certid|declarac|atestad|prova d|comprova|balanco|contrato social|ato constitutivo|registro (comercial|no|na|ou))")
LARGURA = {"cego2": 70}.get(sys.argv[2] if len(sys.argv) > 2 else "", 60)

if __name__ == "__main__":
    cache, lote, n = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    div = json.loads(DIV.read_text())
    usados = {p.split("_")[0] for k in div if k != lote for p, *_ in div[k]}
    lista = []
    for p in sorted(cache.glob("*.pkl")):
        if p.stem.split("_")[0] in usados:  # nenhum órgão se repete entre os lotes
            continue
        if lote != "cego2":
            melhor = (0, "", [])
            for d in pickle.load(open(p, "rb")):
                if d.tipo not in ("edital", "termo_referencia") or d.igual_a or len(d.inseguras) >= 4:
                    continue
                v = [bool(INICIO.search(dobrar(c.texto))) for c in d.clausulas]
                a = max(range(max(1, len(v) - LARGURA)), key=lambda i: sum(v[i : i + LARGURA]), default=0)
                melhor = max(melhor, (sum(v[a : a + LARGURA]), d.nome, [a, min(len(v), a + LARGURA) - 1]))
            if melhor[0] >= 6:
                lista.append((p.stem, *melhor[1:]))
            continue
        ds = [d for d in pickle.load(open(p, "rb")) if d.tipo == "edital" and d.paginas >= 12 and len(d.inseguras) < 4]
        ds = [(sum("habilita" in dobrar(c.texto) for c in d.clausulas), d.nome, d) for d in ds]
        if ds and max(ds, key=lambda x: x[0])[0] > 8:
            _, nome, d = max(ds, key=lambda x: x[0])
            v = [bool(PISTA.search(dobrar(c.texto))) for c in d.clausulas]
            a = max(range(max(1, len(v) - LARGURA)), key=lambda i: sum(v[i : i + LARGURA]))
            lista.append((p.stem, nome, [a, min(len(v), a + LARGURA) - 1]))
    random.Random(2027).shuffle(lista)
    div[lote] = lista[:n]
    DIV.write_text(json.dumps(div, ensure_ascii=False, indent=1))
    print(len(lista), "elegíveis;", len(div[lote]), "sorteados")
