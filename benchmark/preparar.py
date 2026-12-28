"""Lê os processos baixados e guarda o resultado para o avaliar.py.

python preparar.py dados/pncp CACHE
"""

import pickle
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from papero_licita.pacote import abrir


def ler(par):
    origem, destino = par
    with open(destino / f"{origem.name}.pkl", "wb") as f:
        pickle.dump(abrir(origem, processos=1), f)
    shutil.copy(origem / "processo.json", destino / f"{origem.name}.json")  # o que o PNCP diz, para os alertas
    return origem.name


if __name__ == "__main__":
    origem, destino = Path(sys.argv[1]), Path(sys.argv[2])
    destino.mkdir(parents=True, exist_ok=True)
    pastas = [(p, destino) for p in sorted(origem.iterdir()) if (p / "processo.json").exists()]
    with ProcessPoolExecutor(12) as ex:
        for nome in ex.map(ler, pastas):
            print(nome)
