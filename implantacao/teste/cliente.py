"""O caminho de um cliente no site em Docker: código por e-mail, análise, PDF e envio do relatório."""

import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request as U
from http.cookiejar import CookieJar

SITE, CORREIO = "https://localhost:18443", "http://127.0.0.1:8025"
aberto = ssl._create_unverified_context()  # o certificado de localhost é do próprio Caddy
web = U.build_opener(U.HTTPSHandler(context=aberto), U.HTTPCookieProcessor(CookieJar()))


def pede(metodo, rota, corpo=None, **cab):
    dados = corpo if isinstance(corpo, bytes) or corpo is None else json.dumps(corpo).encode()
    tipo = "application/octet-stream" if isinstance(corpo, bytes) else "application/json"
    r = web.open(U.Request(SITE + rota, dados, {"X-Papero": "1", "Content-Type": tipo, **cab}, method=metodo), timeout=60)
    b = r.read()
    return json.loads(b) if "json" in r.headers["Content-Type"] else b


def mensagens(n):
    for _ in range(40):
        ms = json.load(U.urlopen(CORREIO + "/api/v1/messages"))["messages"]
        if len(ms) >= n:
            return ms
        time.sleep(0.5)
    raise SystemExit("o e-mail não chegou")


def edital() -> bytes:
    """Um PDF mínimo, escrito à mão para o teste não depender de biblioteca."""
    linhas = ["8. DA HABILITACAO", "8.1. O licitante devera apresentar prova de regularidade relativa ao FGTS.",
              "8.2. O licitante devera apresentar Certidao Negativa de Debitos Trabalhistas (CNDT)."]  # fmt: skip
    texto = "BT /F1 11 Tf 60 760 Td 18 TL " + " ".join(f"({s.replace('(', chr(92) + '(').replace(')', chr(92) + ')')}) Tj T*" for s in linhas) + " ET"
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            f"<</Length {len(texto)}>>stream\n{texto}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]  # fmt: skip
    b, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(b))
        b += f"{i} 0 obj{o}endobj\n".encode()
    x = len(b)
    b += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{p:010} 00000 n \n".encode() for p in pos)
    return b + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF".encode()


def main():
    for _ in range(90):
        try:
            if pede("GET", "/saude")["ok"]:
                break
        except (urllib.error.URLError, OSError):
            time.sleep(1)
    else:
        raise SystemExit("o site não abriu")
    print("site aberto por HTTPS")
    pede("POST", "/api/codigo", {"email": "cliente@empresa.com.br"})
    codigo = re.match(r"\d{6}", mensagens(1)[0]["Subject"]).group()
    pede("POST", "/api/entrar", {"email": "cliente@empresa.com.br", "codigo": codigo})
    assert pede("GET", "/api/eu")["usuario"]["email"] == "cliente@empresa.com.br"
    print("entrou com o código recebido por e-mail")
    i = pede("POST", "/api/analises")["id"]
    pede("PUT", f"/api/analises/{i}/arquivos", edital(), **{"X-Nome": "edital.pdf"})
    pede("POST", f"/api/analises/{i}/iniciar", {})
    for _ in range(120):
        a = pede("GET", f"/api/analises/{i}")
        if a["estado"] in ("pronta", "falhou"):
            break
        time.sleep(0.5)
    assert a["estado"] == "pronta", a
    fontes = {e["tipo"]: e["fonte"] for e in pede("GET", f"/api/analises/{i}/relatorio")["exigencias"]}
    achados = set(fontes)
    assert {"fgts", "cndt"} <= achados, achados
    print("análise pronta:", ", ".join(sorted(achados)))
    assert pede("GET", f"/api/analises/{i}/relatorio.pdf")[:5] == b"%PDF-"
    f = fontes["fgts"]
    q = urllib.parse.urlencode({"nome": f["documento"], "p": f["pagina"], "caixa": ",".join(map(str, f["bbox"]))})
    assert pede("GET", f"/api/analises/{i}/folha?{q}")[:4] == b"\x89PNG"
    assert pede("POST", f"/api/analises/{i}/email")["email"] == "cliente@empresa.com.br"
    m = next(m for m in mensagens(2) if m["Subject"].startswith("Relatório"))
    assert m["Attachments"] == 1 and [t["Address"] for t in m["To"]] == ["cliente@empresa.com.br"]
    print("PDF baixado e recebido por e-mail")


if __name__ == "__main__":
    main()
