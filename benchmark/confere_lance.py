"""A conta do preço mínimo existe duas vezes: em Python (lance.py) e em JavaScript, na tela. Este programa roda as duas
sobre os mesmos números, sorteados e de fronteira, e aponta qualquer diferença.

python benchmark/confere_lance.py http://127.0.0.1:8765/papero-licita [quantos]
"""

import os
import random
import sys

from playwright.sync_api import sync_playwright

from papero_licita import lance

JS = """L => L.map(([c, i, t, m, o, p, r]) => { const min = LANCE.minimo(c, i, t, m), x = p || min; return [min, x ? LANCE.sobra(x, c, i, t) : null, x ? LANCE.exequivel(x, o, r) : null] })"""


def main(url: str, quantos: str = "50000") -> None:
    s = random.Random(1)
    casos = [[round(10 ** s.uniform(1, 9), 2), s.choice([0, 5, 10, round(s.uniform(0, 60), 2)]), s.choice([0, 8.65, 14.25, round(s.uniform(0, 35), 2)]), s.choice([0, 5, 10, round(s.uniform(0, 40), 2)]), round(10 ** s.uniform(1, 9), 2), 0, s.choice(["obra", "servico"])] for _ in range(int(quantos))]
    for c in casos:
        if s.random() < 0.6:  # um lance perto do orçado, muitas vezes em cima da faixa da lei
            c[5] = round(c[4] * s.choice([0.5, 0.75, 0.85, 1, s.uniform(0.3, 1.1)]), 2)
    aqui = []
    for c, i, t, m, o, p, r in casos:
        minimo = lance.minimo(c, i, t, m)
        x = p or minimo
        aqui.append([minimo, lance.sobra(x, c, i, t) if x else None, lance.exequivel(x, o, r) if x else None])
    with sync_playwright() as p:
        pg = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None).new_page()
        pg.goto(url + "/")
        la = pg.evaluate(JS, casos)
    ruins = [(c, a, b) for c, a, b in zip(casos, aqui, la) if a != b]
    for r in ruins[:5]:
        print(*r, sep="\n  ")
    print(f"{len(casos)} contas, {len(ruins)} diferentes")
    sys.exit(bool(ruins))


if __name__ == "__main__":
    main(*sys.argv[1:])
