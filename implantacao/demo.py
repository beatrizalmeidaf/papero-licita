"""Monta a demonstração estática (GitHub Pages): as mesmas telas do site, com uma análise já feita.

python implantacao/demo.py PACOTE_DO_PNCP DESTINO [/papero-licita]
"""

import html
import io
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from papero_licita.relatorio import markdown
from papero_licita.web.config import _planos
from papero_licita.web.fila import resumir, titulo

AQUI = Path(__file__).resolve().parent
TELAS = AQUI.parent / "src" / "papero_licita" / "web" / "telas"


def trocar(texto: str, de: str, para: str, vezes: int = 1) -> str:
    if texto.count(de) != vezes:
        raise SystemExit(f"a tela mudou: esperava {vezes}x {de!r}, achei {texto.count(de)}")
    return texto.replace(de, para)


def fontes(x):
    if isinstance(x, dict):
        if x.get("documento") and x.get("pagina"):
            yield x["documento"], x["pagina"]
        for v in x.values():
            yield from fontes(v)
    elif isinstance(x, list):
        for v in x:
            yield from fontes(v)


def main(pacote: str, destino: str, base: str = "/papero-licita") -> None:
    from PIL import Image

    saida = Path(destino)
    if saida.exists() and any(saida.iterdir()):
        raise SystemExit(f"{saida} não está vazia")
    ex = saida / "exemplo"
    (ex / "folhas").mkdir(parents=True)
    py = [sys.executable, "-m"]
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        subprocess.run([*py, "papero_licita.cli", "auditar", pacote, "-o", str(tmp / "r.json")], check=True)
        subprocess.run([*py, "papero_licita.web.folha", "separar", pacote, str(tmp / "pdf")], check=True)
        rel = json.loads((tmp / "r.json").read_text(encoding="utf-8"))
        indice = json.loads((tmp / "pdf" / "indice.json").read_text(encoding="utf-8"))
        docs = sorted({f[0] for f in fontes(rel) if f[0] in indice})
        paginas = {d["nome"]: d["paginas"] for d in rel["documentos"]}
        pedidos = [(d, p) for d in docs for p in range(1, paginas[d] + 1)]

        def folha(f):
            d, p = f
            nome = f"{docs.index(d)}-{p}"
            subprocess.run([*py, "papero_licita.web.folha", "imagem", str(tmp / "pdf" / indice[d]), str(p), str(tmp / f"{nome}.png")], check=True)
            b = io.BytesIO()
            Image.open(tmp / f"{nome}.png").save(b, "WEBP", quality=30, method=6)
            (ex / "folhas" / f"{nome}.webp").write_bytes(b.getvalue())

        with ThreadPoolExecutor(8) as ex_:
            list(ex_.map(folha, pedidos))
    proc = json.loads((Path(pacote) / "processo.json").read_text(encoding="utf-8"))["contratacao"]
    cnpj, ano, seq = proc["orgaoEntidade"]["cnpj"], proc["anoCompra"], proc["sequencialCompra"]
    eu = {
        "local": False, "contato": "", "responsavel": "", "exemplo": True, "llm": True, "max_mb": 200, "portal": False, "usuario": None,
        "planos": {k: {"nome": p.nome, "preco": None if p.preco else 0, "analises": p.analises, "dias": p.dias, "aberto": False, "llm": p.llm} for k, p in _planos().items()},
    }  # fmt: skip
    analise = {"id": "exemplo", "nome": titulo(rel), "criado": 0, "estado": "pronta", "erro": "", "resumo": resumir(rel), "marcas": {}}  # fmt: skip
    for n, x in (("eu", eu), ("analise", analise), ("relatorio", rel)):
        (ex / f"{n}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    (ex / "relatorio.md").write_text(markdown(rel), encoding="utf-8")

    js = (TELAS / "app.js").read_text(encoding="utf-8")
    js = js.replace("location.pathname", "caminho()")
    js = trocar(js, "function entrar(){", "function entrar(){return entrarDemo()}function entrarSite(){")
    js = trocar(js, "lk('/privacidade','Privacidade'),lk('/termos','Termos de uso')", "el('span',{},'Demonstração, sem cadastro e sem envio de arquivos'),el('a',{href:REPO},'Código no GitHub')")  # fmt: skip
    # sem cadastro nem envio, a chamada é ver o exemplo
    js = trocar(js, "el('a',{class:'bt p',href:'/entrar'},`Testar com ${t} editais grátis`),EU.exemplo&&el('a',{class:'bt',href:'/a/exemplo'},'Ver um exemplo pronto')", "el('a',{class:'bt p',href:'/a/exemplo'},'Ver um edital analisado')")  # fmt: skip
    js = trocar(js, "'Não pede cartão. Você entra com um código enviado por e-mail.'", "'Demonstração. O envio de arquivos ainda não está aberto.'")  # fmt: skip
    js = trocar(js, "lk('/entrar','Entrar'),el('a',{class:'bt p so',href:'/entrar'},'Testar grátis')", "lk('/a/exemplo','Exemplo')")  # fmt: skip
    js = trocar(js, "el('a',{class:'bt p',href:'/entrar'},'Começar')", "el('span',{class:'fraco peq'},'Em breve')")
    js = trocar(js, ",lk('/entrar','Analise o seu de graça')", ",el('a',{href:PNCP,target:'_blank',rel:'noopener'},'Ver no PNCP')")  # fmt: skip
    (saida / "app.js").write_text(js, encoding="utf-8")
    shutil.copy(AQUI / "demo.js", saida / "demo.js")
    for f in TELAS.glob("*.svg"):
        shutil.copy(f, saida / f.name)
    css = (TELAS / "app.css").read_text(encoding="utf-8")
    css += ".pagina{position:relative}.risco{position:absolute;background:#ffe65c;mix-blend-mode:multiply}\n"
    (saida / "app.css").write_text(css, encoding="utf-8")
    pag = (TELAS / "index.html").read_text(encoding="utf-8")
    dados = html.escape(json.dumps(docs, ensure_ascii=False))
    pag = trocar(pag, '<html lang="pt-BR">', f'<html lang="pt-BR" data-base="{base}" data-pncp="https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}" data-docs="{dados}">')  # fmt: skip
    for a in ("icone.svg", "app.css", "app.js"):
        pag = trocar(pag, f'"/{a}"', f'"{base}/{a}"')
    pag = trocar(pag, f'<script src="{base}/app.js">', f'<script src="{base}/demo.js"></script>\n<script src="{base}/app.js">')  # fmt: skip
    pag = trocar(pag, '<meta charset="utf-8">', '<meta charset="utf-8"><meta name="robots" content="noindex">')
    for r in ("index.html", "404.html", "a/exemplo/index.html", "planos/index.html", "entrar/index.html"):
        (saida / r).parent.mkdir(parents=True, exist_ok=True)
        (saida / r).write_text(pag, encoding="utf-8")
    (saida / ".nojekyll").touch()
    print(len(pedidos), "páginas,", sum(f.stat().st_size for f in saida.rglob("*") if f.is_file()) // 1000, "kB em", saida)


if __name__ == "__main__":
    main(*sys.argv[1:])
