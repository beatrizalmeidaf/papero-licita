"""Um acesso só ao PNCP, com ritmo. O PNCP recusa (429) quem pede rápido demais: aqui todo pedido do
processo passa pela mesma fila, e a recusa faz todos esperarem, em vez de insistir."""

from __future__ import annotations

import threading
import time

import requests

NOME = "papero-licita"


class Indisponivel(requests.RequestException):
    """O PNCP não respondeu depois de várias tentativas."""


class Ritmo:
    def __init__(self, intervalo: float = 0.7):
        self.intervalo, self._vez, self._trava = intervalo, 0.0, threading.Lock()
        self.recusas = 0

    def esperar(self, fundo: bool) -> None:
        """Pedido de fundo (coleta) espera o triplo: quem está com a tela aberta passa na frente."""
        while True:
            with self._trava:
                agora = time.monotonic()
                if agora >= self._vez + (self.intervalo * 2 if fundo else 0):
                    self._vez = agora + self.intervalo
                    return
                falta = self._vez + (self.intervalo * 2 if fundo else 0) - agora
            time.sleep(min(falta, 5) + 0.01)

    def recuar(self, segundos: float) -> None:
        with self._trava:
            self.recusas += 1
            self._vez = max(self._vez, time.monotonic() + segundos)


# a consulta (dados em massa) recusa cedo; a API dos processos aguenta mais
RITMOS = {"/api/consulta/": Ritmo(1.0), "/api/search/": Ritmo(0.5), "": Ritmo(0.25)}
_local = threading.local()


def pegar(url: str, params: dict | None = None, *, tempo: float = 60, fundo: bool = False, tentativas: int = 4, pausa: float = 2, **k) -> requests.Response:
    """GET com ritmo. Devolve a resposta de 200, 204 ou 404; o resto vira `Indisponivel`."""
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = requests.Session()
        s.headers["User-Agent"] = NOME
    motivo = ""
    ritmo = next(r for p, r in RITMOS.items() if p in url)
    for n in range(tentativas):
        ritmo.esperar(fundo)
        try:
            r = s.get(url, params=params, timeout=tempo, **k)
        except requests.RequestException as e:
            motivo = type(e).__name__
            time.sleep(pausa * (n + 1))
            continue
        if r.status_code in (200, 204, 404):
            return r
        motivo = str(r.status_code)
        if r.status_code == 429:
            pede = r.headers.get("retry-after", "")
            ritmo.recuar(float(pede) if pede.isdigit() else 20.0 * (n + 1))
        elif r.status_code < 500:
            break
        else:
            time.sleep(3 * (n + 1))
    raise Indisponivel(f"o PNCP não respondeu ({motivo})")
