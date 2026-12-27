"""Interface no navegador, só neste computador. Os arquivos ficam numa pasta temporária, que é
apagada quando o programa fecha; nada é enviado para fora (o PNCP só é consultado quando a pessoa
pede, e o LLM só se foi configurado)."""

from __future__ import annotations

import io
import json
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import pncp
from .pacote import MAX_BYTES, listar
from .relatorio import markdown

PAGINA = Path(__file__).with_name("interface.html")
TEMPO_MAXIMO = 600  # segundos por auditoria


class Trabalhos:
    def __init__(self, raiz: Path, llm: str = "", modelo: str = ""):
        self.raiz, self.llm, self.modelo = raiz, llm, modelo
        self.estado: dict[str, dict] = {}
        self.vez = threading.Semaphore(2)  # no máximo duas auditorias ao mesmo tempo

    def novo(self) -> str:
        t = secrets.token_urlsafe(12)
        (self.raiz / t / "pacote").mkdir(parents=True)
        self.estado[t] = {"etapa": "recebendo"}
        return t

    def auditar(self, t: str, endereco: str = "") -> None:
        threading.Thread(target=self._auditar, args=(t, endereco), daemon=True).start()

    def _auditar(self, t: str, endereco: str) -> None:
        pasta, saida = self.raiz / t / "pacote", self.raiz / t / "relatorio.json"
        try:
            if endereco:
                self.estado[t] = {"etapa": "baixando do PNCP"}
                if not pncp.baixar(endereco, pasta):
                    raise ValueError("a contratação não tem arquivos publicados")
            self.estado[t] = {"etapa": "na fila"}
            with self.vez:
                self.estado[t] = {"etapa": "lendo os documentos"}
                cmd = [sys.executable, "-m", "papero_licita.cli", "auditar", str(pasta), "-o", str(saida)]  # fmt: skip
                if self.llm:
                    cmd += ["--llm", self.llm, "--modelo", self.modelo]
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=TEMPO_MAXIMO, check=False)
            if r.returncode:
                raise ValueError("a leitura falhou: " + (r.stderr.strip().splitlines() or ["sem detalhe"])[-1][:200])  # fmt: skip
            self.estado[t] = {"etapa": "pronto"}
        except subprocess.TimeoutExpired:
            self.estado[t] = {"erro": "o pacote levou mais de 10 minutos e foi interrompido"}
        except Exception as e:  # noqa: BLE001 - a pessoa precisa ver o motivo na tela
            self.estado[t] = {"erro": str(e)[:300] or type(e).__name__}


def _nome_seguro(nome: str) -> str:
    return re.sub(r"[^\w.\- ()]+", "_", Path(nome.replace("\\", "/")).name).lstrip(".")[-120:] or "arquivo"  # fmt: skip


def imagem(dados: bytes, pagina: int, caixa: list[float] | None = None) -> bytes:
    """A página em PNG, com o trecho destacado quando a posição dele é conhecida."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageChops, ImageDraw

    pdf = pdfium.PdfDocument(dados)
    if not 1 <= pagina <= len(pdf):
        raise ValueError("página não existe")
    p = pdf[pagina - 1]
    escala = min(2.0, 2200 / max(p.get_size()))
    img = p.render(scale=escala).to_pil().convert("RGB")
    if caixa:
        x0, y0, x1, y1 = (v * escala for v in caixa)
        marca = Image.new("RGB", img.size, "white")
        ImageDraw.Draw(marca).rectangle((x0 - 4, y0 - 3, x1 + 4, y1 + 3), fill=(255, 236, 140))
        img = ImageChops.multiply(img, marca)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def criar(trabalhos: Trabalhos, porta: int) -> ThreadingHTTPServer:
    class Pedido(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _responde(self, codigo: int, corpo, tipo="application/json; charset=utf-8", **extra):
            if not isinstance(corpo, bytes):
                corpo = (corpo if isinstance(corpo, str) else json.dumps(corpo, ensure_ascii=False)).encode()  # fmt: skip
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            for k, v in extra.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(corpo)

        def _local(self) -> bool:
            """Outra página aberta no navegador não pode falar com este servidor."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            ok = host in ("127.0.0.1", "localhost")
            if self.command == "POST":
                ok = ok and self.headers.get("X-Papero") == "1"
            if not ok:
                self._responde(403, {"erro": "só acesso local"})
            return ok

        def do_GET(self):
            if not self._local():
                return
            u = urlparse(self.path)
            partes = [unquote(p) for p in u.path.split("/") if p]
            if not partes:
                return self._responde(
                    200, PAGINA.read_bytes(), "text/html; charset=utf-8",
                    Content_Security_Policy="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'self'",
                )  # fmt: skip
            if len(partes) != 2 or partes[1] not in trabalhos.estado:
                return self._responde(404, {"erro": "não existe"})
            que, t = partes
            rel = trabalhos.raiz / t / "relatorio.json"
            if que == "estado":
                return self._responde(200, trabalhos.estado[t])
            if que in ("relatorio", "markdown") and not rel.exists():
                return self._responde(404, {"erro": "ainda não está pronto"})
            if que == "relatorio":
                return self._responde(200, rel.read_bytes())
            if que == "markdown":
                return self._responde(
                    200, markdown(json.loads(rel.read_text(encoding="utf-8"))), "text/markdown; charset=utf-8",
                    Content_Disposition='attachment; filename="auditoria.md"',
                )  # fmt: skip
            if que in ("arquivo", "pagina"):
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                nome = q.get("nome", "")
                for n, dados in listar(trabalhos.raiz / t / "pacote")[0]:
                    if n == nome and b"%PDF" in dados[:1024]:
                        if que == "pagina":
                            try:
                                caixa = [float(v) for v in q["caixa"].split(",")] if q.get("caixa") else None  # fmt: skip
                                if caixa and len(caixa) != 4:
                                    raise ValueError("posição inválida")
                                png = imagem(dados, int(q.get("p", "1")), caixa)
                            except ValueError as e:
                                return self._responde(400, {"erro": str(e)})
                            return self._responde(200, png, "image/png")
                        return self._responde(200, dados, "application/pdf")
            return self._responde(404, {"erro": "não existe"})

        def do_POST(self):
            if not self._local():
                return
            partes = [unquote(p) for p in urlparse(self.path).path.split("/") if p]
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 <= n <= MAX_BYTES:
                self.close_connection = True
                return self._responde(413, {"erro": "arquivo acima do limite de 400 MB"})
            corpo = self.rfile.read(n)
            if partes == ["novo"]:
                return self._responde(200, {"id": trabalhos.novo()})
            if len(partes) == 2 and partes[1] in trabalhos.estado:
                que, t = partes
                if trabalhos.estado[t].get("etapa") != "recebendo":
                    return self._responde(409, {"erro": "essa auditoria já começou"})
                pasta = trabalhos.raiz / t / "pacote"
                if que == "enviar":
                    i = len(list(pasta.iterdir()))
                    nome = _nome_seguro(unquote(self.headers.get("X-Nome") or ""))
                    (pasta / f"{i:02}_{nome}").write_bytes(corpo)
                    return self._responde(200, {"ok": True})
                if que == "auditar":
                    try:
                        endereco = str(json.loads(corpo or b"{}").get("pncp") or "")
                        if endereco:
                            pncp.identificar(endereco)
                        elif not any(pasta.iterdir()):
                            raise ValueError("envie ao menos um arquivo")
                    except (ValueError, AttributeError) as e:
                        return self._responde(400, {"erro": str(e)})
                    trabalhos.estado[t] = {"etapa": "começando"}
                    trabalhos.auditar(t, endereco)
                    return self._responde(200, {"ok": True})
            return self._responde(404, {"erro": "não existe"})

    return ThreadingHTTPServer(("127.0.0.1", porta), Pedido)


def servir(porta: int = 8765, llm: str = "", modelo: str = "") -> None:
    with tempfile.TemporaryDirectory(prefix="papero-licita-") as raiz:
        srv = criar(Trabalhos(Path(raiz), llm, modelo), porta)
        url = f"http://127.0.0.1:{srv.server_port}"
        print(f"Papero Licita em {url}  (Ctrl+C para fechar e apagar os arquivos temporários)")
        webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
