"""A música do vídeo, sintetizada aqui: não usa gravação nem composição de ninguém, então não há licença a pagar.

Cem batidas por minuto. A bateria para na ponte entre os dois assuntos e volta na cena seguinte."""

import wave
from pathlib import Path

import numpy as np

TAXA, BATIDA = 48000, 0.6
nota = lambda m: 440 * 2 ** ((m - 69) / 12)
# quatro compassos em dó maior: lá menor, fá, dó e sol, com sétimas e nonas
ACORDES = [(45, (57, 60, 64, 67, 71)), (41, (57, 60, 64, 65, 67)), (48, (55, 60, 62, 64, 67)), (43, (55, 59, 62, 64, 69))]
DESENHO = (0, 2, 4, 1, 3, 2, 4, 3)


def grave(x: np.ndarray, corte: float, ordem: int = 2) -> np.ndarray:
    """Filtro passa-baixa pela transformada, suave."""
    f = np.fft.rfftfreq(len(x), 1 / TAXA)
    return np.fft.irfft(np.fft.rfft(x) / (1 + (f / corte) ** (2 * ordem)), len(x))


def trilha(dura: float, ponte: tuple[float, float], fim: float, teclas: list[float], clique: float) -> np.ndarray:
    n, sorte = int(dura * TAXA), np.random.default_rng(7)
    base, cordas, bateria = (np.zeros((2, n + TAXA * 4)) for _ in range(3))

    def poe(onde: np.ndarray, t: float, som: np.ndarray, lado: float = 0) -> None:
        i = int(t * TAXA)
        som = som[: onde.shape[1] - i]
        for c, g in enumerate((np.sqrt((1 - lado) / 2), np.sqrt((1 + lado) / 2))):
            onde[c, i : i + len(som)] += som * g

    def tempo(d: float) -> np.ndarray:
        return np.arange(int(d * TAXA)) / TAXA

    compasso = 4 * BATIDA
    for k in range(int(np.ceil(fim / compasso))):
        t0, (baixo, notas) = k * compasso, ACORDES[k % 4]
        t = tempo(compasso + 1.2)
        env = np.minimum(t / 0.5, 1) * np.minimum((compasso + 1.2 - t) / 1.2, 1)
        for j, m in enumerate(notas):  # almofada: duas vozes levemente desafinadas por nota
            for d in (-0.05, 0.05):
                som = sum(np.sin(2 * np.pi * nota(m + d) * h * t + j) / h**1.9 for h in (1, 2, 3, 4))
                poe(base, t0, som * env * 0.035, d * 12)
        na_ponte = ponte[0] - 0.01 <= t0 < ponte[1] - 0.01
        for b in range(8):  # dedilhado em colcheias
            u = t0 + b * BATIDA / 2
            if k == 0 and b < 4 or u >= fim:
                continue
            t, m = tempo(1.4), notas[DESENHO[b]] + 12
            f = nota(m)
            som = np.exp(-t * 4.2) * (np.sin(2 * np.pi * f * t + 1.1 * np.exp(-t * 9) * np.sin(2 * np.pi * 2 * f * t))) * np.minimum(t / 0.004, 1)
            poe(cordas, u, som * (0.12 if b % 2 == 0 else 0.085) * (0.6 if na_ponte else 1), (-1) ** b * 0.45)
        if k == 0 or na_ponte:
            continue
        for b, d in ((0, 1.5), (1.5, 0.5), (2.5, 1.2)):
            if t0 + b * BATIDA < fim:
                t = tempo(d * BATIDA)
                poe(base, t0 + b * BATIDA, np.tanh(1.6 * np.sin(2 * np.pi * nota(baixo - 12 + (12 if baixo < 44 else 0)) * t)) * np.minimum(t / 0.01, 1) * np.minimum((t[-1] - t) / 0.06, 1) * 0.15)
        for b in range(4):
            u = t0 + b * BATIDA
            if u >= fim:
                continue
            t = tempo(0.32)
            poe(bateria, u, np.sin(2 * np.pi * (48 * t + 5.5 * (1 - np.exp(-t * 28)))) * np.exp(-t * 11) * 0.42)
            if b % 2 and k > 1:  # estalo
                t = tempo(0.2)
                r = sorte.standard_normal(len(t))
                poe(bateria, u, (r - grave(r, 1400)) * np.exp(-t * 26) * 0.055)
            for s, g in ((0.5, 0.03), (0.25, 0.012), (0.75, 0.014)):
                t = tempo(0.07)
                r = sorte.standard_normal(len(t))
                poe(bateria, u + s * BATIDA, (r - grave(r, 7000)) * np.exp(-t * 70) * g, 0.25)
    # subida na ponte, para a volta da bateria
    t = tempo(ponte[1] - ponte[0])
    r = sorte.standard_normal(len(t))
    poe(cordas, ponte[0], (grave(r, 5000) - grave(r, 900)) * (t / t[-1]) ** 2.4 * 0.05)
    # acorde final, que fica soando
    t = tempo(dura - fim + 1)
    for j, m in enumerate((36, 48, 55, 60, 64, 67, 71, 74)):
        poe(cordas, fim + j * 0.035, np.sin(2 * np.pi * nota(m) * t) * np.exp(-t * 0.45) * np.minimum(t / 0.01, 1) * (0.17 if j < 2 else 0.1), (j % 3 - 1) * 0.4)
    # o resto abaixa um pouco a cada bumbo
    aperta = np.ones(base.shape[1])
    for u in np.arange(compasso, fim, BATIDA):
        if not ponte[0] - 0.01 <= u < ponte[1] - 0.01:
            i, t = int(u * TAXA), tempo(0.3)
            aperta[i : i + len(t)] *= 1 - 0.38 * np.exp(-t * 9)
    base = np.array([grave(c, 1800) for c in base]) * aperta
    # eco de sala
    t = tempo(1.8)
    molhado = []
    for c in base * 0.5 + cordas:
        r = grave(sorte.standard_normal(len(t)), 4500) * np.exp(-t * 3.4) * np.minimum(t / 0.01, 1)
        N = len(c) + len(r)
        molhado.append(np.fft.irfft(np.fft.rfft(c, N) * np.fft.rfft(r / np.sqrt(np.sum(r**2)), N), N)[: len(c)])
    mix = base + cordas + bateria + np.array(molhado) * 0.3
    for i, u in enumerate(teclas):  # o CNPJ sendo digitado
        t = tempo(0.035)
        poe(mix, u, grave(sorte.standard_normal(len(t)), 3800) * np.exp(-t * 130) * (0.09 + 0.02 * (i % 3)))
    t = tempo(0.06)
    poe(mix, clique, np.sin(2 * np.pi * 1250 * t) * np.exp(-t * 95) * 0.13)
    mix = mix[:, :n]
    t = np.arange(n) / TAXA
    mix *= np.minimum(t / 0.4, 1) * np.clip((dura - t) / 1.6, 0, 1)
    return np.tanh(mix / np.abs(mix).max() * 1.25) * 0.8


def gravar(arq: Path, som: np.ndarray) -> None:
    with wave.open(str(arq), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(TAXA)
        w.writeframes((som.T * 32767).astype("<i2").tobytes())
