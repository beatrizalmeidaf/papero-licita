"""Monta a demonstração estática (GitHub Pages): as mesmas telas do site, com análises já feitas.

python implantacao/demo.py DESTINO PACOTE_DO_PNCP [PACOTE_DO_PNCP ...]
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

from papero_licita.relatorio_pdf import pdf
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


def exemplo(pacote: Path, id_: str, ex: Path) -> dict:
    """Analisa um pacote, desenha as páginas citadas e devolve o que a lista de exemplos mostra."""
    from PIL import Image

    (ex / "folhas").mkdir(parents=True)
    py = [sys.executable, "-m"]
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        subprocess.run([*py, "papero_licita.cli", "auditar", str(pacote), "-o", str(tmp / "r.json"), "--ocr"], check=True)
        subprocess.run([*py, "papero_licita.web.folha", "separar", str(pacote), str(tmp / "pdf")], check=True)
        rel = json.loads((tmp / "r.json").read_text(encoding="utf-8"))
        indice = json.loads((tmp / "pdf" / "indice.json").read_text(encoding="utf-8"))
        subprocess.run([*py, "papero_licita.web.folha", "marcar", str(tmp / "pdf"), str(tmp / "r.json"), str(ex)], check=True)
        docs = sorted({f[0] for f in fontes(rel) if f[0] in indice})
        paginas = {d["nome"]: d["paginas"] for d in rel["documentos"]}

        def folha(f):
            d, p = f
            nome = f"{docs.index(d)}-{p}"
            subprocess.run([*py, "papero_licita.web.folha", "imagem", str(tmp / "pdf" / indice[d]), str(p), str(tmp / f"{nome}.png")], check=True)
            b = io.BytesIO()
            Image.open(tmp / f"{nome}.png").save(b, "WEBP", quality=30, method=6)
            (ex / "folhas" / f"{nome}.webp").write_bytes(b.getvalue())

        with ThreadPoolExecutor(8) as varios:
            list(varios.map(folha, [(d, p) for d in docs for p in range(1, paginas[d] + 1)]))
    proc = json.loads((pacote / "processo.json").read_text(encoding="utf-8"))["contratacao"]
    analise = {"id": id_, "nome": titulo(rel), "criado": 0, "estado": "pronta", "erro": "", "resumo": resumir(rel), "marcas": {}}  # fmt: skip
    for n, x in (("analise", analise), ("relatorio", rel)):
        (ex / f"{n}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    (ex / "relatorio.pdf").write_bytes(pdf(rel))
    pncp = f"https://pncp.gov.br/app/editais/{proc['orgaoEntidade']['cnpj']}/{proc['anoCompra']}/{proc['sequencialCompra']}"
    return {"id": id_, "nome": titulo(rel), **resumir(rel), "docs": docs, "pncp": pncp, "marcado": next(ex.glob("marcado.*")).name}


def main(destino: str, *pacotes: str, base: str = "/papero-licita") -> None:
    saida = Path(destino)
    if saida.exists() and any(saida.iterdir()):
        raise SystemExit(f"{saida} não está vazia")
    ids = ["exemplo" + (f"-{n}" if n > 1 else "") for n in range(1, len(pacotes) + 1)]
    with ThreadPoolExecutor(3) as varios:
        exemplos = list(varios.map(lambda x: exemplo(Path(x[1]), x[0], saida / "dados" / x[0]), zip(ids, pacotes)))
    eu = {
        "local": False, "contato": "", "responsavel": "", "exemplos": exemplos, "llm": True, "ocr": 400, "max_mb": 200, "portal": False, "usuario": None,
        "planos": {k: {"nome": p.nome, "preco": p.preco, "analises": p.analises, "dias": p.dias, "aberto": False, "llm": p.llm} for k, p in _planos().items()},
    }  # fmt: skip
    (saida / "dados" / "eu.json").write_text(json.dumps(eu, ensure_ascii=False), encoding="utf-8")

    js = (TELAS / "app.js").read_text(encoding="utf-8")
    js = js.replace("location.pathname", "caminho()")
    js = trocar(js, "function entrar(){", "function entrar(){return entrarDemo()}function entrarSite(){")
    js = trocar(js, "lk('/privacidade','Privacidade'),lk('/termos','Termos de uso')", "el('span',{},'Demonstração, sem cadastro e sem envio de arquivos'),el('a',{href:REPO},'Código no GitHub')")  # fmt: skip
    # sem cadastro nem envio, a chamada é ver os exemplos
    js = trocar(js, "el('a',{class:'bt p',href:'/entrar'},`Testar com ${t} editais grátis`),X.length>0&&el('a',{class:'bt',href:'/exemplos'},'Ver licitações analisadas')", "el('a',{class:'bt p',href:'/exemplos'},`Ver ${X.length} licitações analisadas`),el('a',{class:'bt',href:'/comparativo'},'Comparar com outras ferramentas')")  # fmt: skip
    js = trocar(js, "'Não pede cartão. Você entra com um código enviado por e-mail.'", "'Demonstração. O envio de arquivos ainda não está aberto.'")  # fmt: skip
    js = trocar(js, ",nv('/entrar','Entrar'),el('a',{class:'bt p so',href:'/entrar'},'Testar grátis')", "")
    js = trocar(js, "el('a',{class:'bt',href:'/entrar'},'Começar')", "el('span',{class:'bt parado'},'Em breve')")
    js = trocar(js, ",lk('/entrar','Analise o seu de graça')", ",el('a',{href:EU.exemplos.find(e=>e.id===A.id).pncp,target:'_blank',rel:'noopener'},'Ver no PNCP')")  # fmt: skip
    (saida / "app.js").write_text(js, encoding="utf-8")
    shutil.copy(AQUI / "demo.js", saida / "demo.js")
    for f in TELAS.glob("*.svg"):
        shutil.copy(f, saida / f.name)
    css = (TELAS / "app.css").read_text(encoding="utf-8")
    css += ".risco{position:absolute;background:#ffe65c;mix-blend-mode:multiply}\n"
    (saida / "app.css").write_text(css, encoding="utf-8")
    pag = (TELAS / "index.html").read_text(encoding="utf-8")
    dados = html.escape(json.dumps({e["id"]: {k: e[k] for k in ("docs", "pncp", "marcado")} for e in exemplos}, ensure_ascii=False))
    pag = trocar(pag, '<html lang="pt-BR">', f'<html lang="pt-BR" data-base="{base}" data-exemplos="{dados}">')  # fmt: skip
    for a in ("icone.svg", "app.css", "app.js"):
        pag = trocar(pag, f'"/{a}"', f'"{base}/{a}"')
    pag = trocar(pag, f'<script src="{base}/app.js">', f'<script src="{base}/demo.js"></script>\n<script src="{base}/app.js">')  # fmt: skip
    pag = trocar(pag, '<meta charset="utf-8">', '<meta charset="utf-8"><meta name="robots" content="noindex">')
    for r in ("index.html", "404.html", *(f"{p}/index.html" for p in ("planos", "exemplos", "comparativo", "entrar", *(f"a/{i}" for i in ids)))):
        (saida / r).parent.mkdir(parents=True, exist_ok=True)
        (saida / r).write_text(pag, encoding="utf-8")
    (saida / ".nojekyll").touch()
    print(sum(1 for _ in saida.rglob("*.webp")), "páginas,", sum(f.stat().st_size for f in saida.rglob("*") if f.is_file()) // 1000, "kB em", saida)


if __name__ == "__main__":
    main(*sys.argv[1:])
