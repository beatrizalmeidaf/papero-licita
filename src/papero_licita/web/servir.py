from __future__ import annotations

import tempfile
import threading
import webbrowser
from pathlib import Path

import uvicorn

from .app import criar_app
from .banco import Banco, email_valido
from .config import Config


def comando(n) -> int:
    if n.cmd == "interface":
        with tempfile.TemporaryDirectory(prefix="papero-licita-") as raiz:
            url = f"http://127.0.0.1:{n.porta}"
            cfg = Config(Path(raiz), local=True, url=url, llm=n.llm, modelo=n.modelo, max_pacote=400_000_000)  # fmt: skip
            print(f"Papero Licita em {url}  (Ctrl+C fecha e apaga os arquivos temporários)")
            threading.Timer(1, webbrowser.open, [url]).start()
            uvicorn.run(criar_app(cfg), host="127.0.0.1", port=n.porta, log_level="warning")
        return 0
    cfg = Config.do_ambiente()
    if n.cmd == "plano":
        email = email_valido(n.email) or ""
        ok = Banco(cfg.dados / "papero.db", cfg.segredo, cfg.planos).mudar_plano(n.plano, email=email)
        print("feito" if ok else "não achei essa conta")
        return 0 if ok else 1
    # um processo só: a fila e os limites de tentativa vivem na memória dele
    uvicorn.run(criar_app(cfg), host=n.endereco, port=n.porta, log_level="info", access_log=False,
                proxy_headers=True)  # fmt: skip
    return 0
