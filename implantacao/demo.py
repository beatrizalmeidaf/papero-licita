"""Monta a demonstração estática (GitHub Pages): as mesmas telas do site, com análises já feitas.

python implantacao/demo.py DESTINO PACOTE_DO_PNCP [PACOTE_DO_PNCP ...]
"""

import base64
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from papero_licita import raiox, reajuste
from papero_licita.contratos import Indice
from papero_licita.relatorio_pdf import pdf
from papero_licita.web.config import _planos
from papero_licita.web.fila import resumir, titulo
from recorte import por_cnpj, recortar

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
    return {"id": id_, "nome": titulo(rel), **resumir(rel), "resumo": resumir(rel), "docs": docs, "pncp": pncp, "marcado": next(ex.glob("marcado.*")).name}


# o que é inventado no painel de exemplo: certidões, decisões e a data de cada licitação
PAPEIS = [("fgts", "", 3), ("cndt", "", 20), ("fazenda_federal", "", 101), ("fazenda_estadual", "", 12), ("fazenda_municipal", "", 47), ("falencia", "", -6), ("cnpj", "", None), ("ato_constitutivo", "", None), ("atestado", "limpeza predial", None)]
DONA, CONTRATOS, PAPELADA = (f"{n}@exemplo.com.br" for n in ("mariana.costa", "rafael.nogueira", "luiza.andrade"))
EMPRESA = "Aroeira Norte Engenharia e Serviços Ltda."  # empresa, cidade e pessoas inventadas
TIMBRE = {"razao": EMPRESA, "cidade": "Serra Alva", "uf": "GO", "endereco": "Av. das Aroeiras, 1200, sala 4, Centro", "contato": "contratos@exemplo.com.br", "assina": "Mariana Costa", "cargo": "Diretora de Contratos", "logo": "data:image/png;base64," + base64.b64encode((AQUI / "logo_exemplo.png").read_bytes()).decode()}
MESA = [("vamos", DONA, 9), ("", "", 5), ("vamos", CONTRATOS, 16), ("talvez", DONA, 22), ("", "", 28), ("nao", "", 12), ("vamos", CONTRATOS, 37)]
# (o que comprova, quem emitiu, início e fim em dias, quantidades, registro no conselho)
ATESTADOS = [
    ("Serviços de limpeza, asseio e conservação predial, com fornecimento de mão de obra, materiais e equipamentos", "Prefeitura de Serra Alva", -1400, -305, [(12500, "m²"), (42, "postos")], False),
    ("Fornecimento de lâmpadas LED e material elétrico para prédios públicos", "Câmara Municipal de Serra Alva", -800, -440, [(3200, "unidades")], False),
    ("Execução de pavimentação asfáltica, terraplanagem e drenagem de vias urbanas", "Município de Pedra Clara", -1100, -500, [(18000, "m²")], True),
    ("Serviços de portaria e controle de acesso", "Hospital Regional de Serra Alva", -1090, -5, [(65, "postos")], False),
]
AVISO = "Os contratos estão publicados no PNCP, mas são de empresas diferentes, reunidos aqui. No radar e nos preços, os nomes dos fornecedores foram omitidos. A busca funciona com as suas palavras, sobre um recorte do PNCP do dia indicado. As certidões, os atestados, as pessoas, a cidade e as datas das licitações também são inventados."


def painel(saida: Path, exemplos: list[dict], dia: date, real: str) -> dict:
    """As respostas do painel, dadas pelo próprio servidor a uma conta de exemplo."""
    from fastapi.testclient import TestClient

    from papero_licita import abertas
    from papero_licita.contratos import CAMPOS
    from papero_licita.web import empresa
    from papero_licita.web.app import criar_app
    from papero_licita.web.config import Config

    saida.mkdir()
    reais = json.loads((AQUI / "painel_exemplo.json").read_text(encoding="utf-8"))["contratos"]
    empresa.hoje = lambda: dia
    empresa.Vigia.comecar = lambda self: None
    empresa.Vigia.conferir_radar = lambda self, *a: None
    d = lambda n: (dia + timedelta(days=n)).isoformat()
    with tempfile.TemporaryDirectory() as t:
        do_radar = json.loads((AQUI / "radar_exemplo.json").read_text(encoding="utf-8"))
        indice = Indice(Path(t) / "contratos.db")
        with indice.abre() as b:
            b.executemany(f"insert into contratos values({','.join('?' * len(CAMPOS))})", [[x["contrato"][k] for k in CAMPOS] for x in do_radar["contratos"]])
            for tabela, colunas in (("abertas", abertas.CAMPOS), ("abertas_itens", None), ("voltas", None)):
                with Indice(Path(real)).abre() as r:
                    ls = [tuple(x) for x in r.execute(f"select {', '.join(colunas) if colunas else '*'} from {tabela}")]
                if ls:
                    b.executemany(f"insert into {tabela} values({','.join('?' * len(ls[0]))})", ls)
            b.executemany("insert into termos values(?,?,?)", [(x["contrato"]["controle"], json.dumps(x["termos"]), time.time()) for x in do_radar["contratos"]])
        for k in reajuste.SERIES:
            reajuste.serie(k, Path(t))
        app = criar_app(Config(Path(t), local=True, contratos=str(indice.arquivo)))
        with TestClient(app, base_url="http://127.0.0.1", headers={"X-Papero": "1"}) as c:
            g, banco = app.state.gestao, app.state.vigia.banco
            conta = banco.usuario_local()["id"]
            e = g.nova_empresa(conta, "00000000000191", EMPRESA, 5)
            with banco.abre() as b:  # a conta de exemplo é da Mariana; Rafael e Luiza entraram na equipe
                b.execute("update usuarios set email=?, cuida=? where id=?", (DONA, json.dumps({"documentos": PAPELADA, "contratos": CONTRATOS}), conta))
                for x in (CONTRATOS, PAPELADA):
                    b.execute("insert into equipe(conta,email,criado) values(?,?,?)", (conta, x, time.time()))
                    b.execute("insert into usuarios(publico,email,criado,plano,conta_de) values(?,?,?,'local',?)", (x, x, time.time(), conta))
            banco.usuario_local = lambda: dict(_linhas(banco, f"select * from usuarios where id={conta}")[0])
            g.campos("empresas", e, oficio=json.dumps(TIMBRE, ensure_ascii=False))
            g.guardar_contratos(e, [{**x["base"], "cnpj": "00000000000191"} for x in reais])
            ids = {x["controle"]: x["id"] for x in map(dict, _linhas(banco, "select id, controle from carteira"))}
            for x in reais:
                a = banco.nova(conta, "Contrato")
                (Path(t) / "analises" / a).mkdir(parents=True, exist_ok=True)
                pasta = app.state.vigia.fila.pasta(a)
                pasta.mkdir(parents=True, exist_ok=True)
                rel = {"contrato": True, "regras": x["regras"], "documentos": []}
                (pasta / "relatorio.json").write_text(json.dumps(rel), encoding="utf-8")
                banco.iniciar(a, None, "contrato:" + x["base"]["controle"])
                banco.estado(a, "pronta")
                g.campos("carteira", ids[x["base"]["controle"]], termos=json.dumps(x["termos"]), termos_em=time.time(), leitura=a, dados=json.dumps(resumir(rel)))
            for tipo, nome, n in PAPEIS:
                g.novo_papel(e, tipo, nome, None if n is None else d(n))
            for o, org, a, z, qs, cat in ATESTADOS:
                corpo = {"objeto": o, "orgao": org, "inicio": d(a), "fim": d(z), "quantidades": [{"quanto": n, "unidade": u} for n, u in qs], "conselho": cat}
                c.post(f"/api/empresas/{e}/atestados", json=corpo).raise_for_status()
            nomes = {}
            for x, (dec, quem, n) in zip(exemplos, MESA):
                a = banco.nova(conta, x["nome"])
                banco.iniciar(a, None, x["pncp"])
                banco.estado(a, "pronta", nome=x["nome"], resumo={**x["resumo"], "sessao": d(n), "propostas": d(n), "data_do_edital": True})
                with banco.abre() as b:
                    b.execute("insert into mesa(analise,empresa,decisao,responsavel) values(?,?,?,?)", (a, e, dec, quem))
                nomes[a] = x["id"]
                app.state.vigia.fila.pasta(a).mkdir(parents=True, exist_ok=True)
                shutil.copy(saida.parent / x["id"] / "relatorio.json", app.state.vigia.fila.pasta(a) / "relatorio.json")
            mudou = next(x for x in exemplos if x["mudancas"])
            n = mudou["mudancas"]
            g.avisar(conta, "mudou:exemplo", "urgente", "Mudou: " + empresa.gestao.encurtar(mudou["nome"]), f"Saiu arquivo novo do edital. Arquivos relidos: {n} mudanças com efeito provável.", f"/a/{mudou['id']}")

            def guarda(nome: str, x) -> None:
                # o servidor só aceita CNPJ válido, e este é de um banco: na página sai um que não existe
                txt = json.dumps(x, ensure_ascii=False).replace("00000000000191", "00000000000100")
                for a, i in nomes.items():
                    txt = txt.replace(a, i)
                (saida / f"{nome}.json").write_text(txt, encoding="utf-8")

            ver = lambda u: c.get("/api/" + u).raise_for_status().json()
            guarda("empresas", ver("empresas"))
            g.campos("empresas", e, radar=json.dumps(do_radar["busca"], ensure_ascii=False))
            guarda("painel", ver(f"painel/{e}"))
            guarda("contratos", ver(f"empresas/{e}/contratos"))
            guarda("exemplo", do_cnpj(g, e, ver(f"painel/{e}"), dia))
            clientes = sorted({x["base"]["orgao_cnpj"] for x in reais if x["base"].get("orgao_cnpj")})
            guarda("abertas", {**ver(f"empresas/{e}/abertas"), "clientes": clientes})
            # plano anual e preços: lidos do PNCP uma vez e guardados, para a página não depender da rede
            mercado = json.loads((AQUI / "mercado_exemplo.json").read_text(encoding="utf-8"))
            r = ver(f"empresas/{e}/radar")
            guarda("radar", {**r, "clientes": clientes, "conferindo": False, "itens": [{**x, "plano": mercado["planos"].get(x["controle"])} for x in r["itens"]]})
            for n, x in enumerate(mercado["precos"].values()):
                guarda(f"precos-{n}" if n else "precos", x)
            guarda("atestados", ver(f"empresas/{e}/atestados"))
            for i in ids.values():
                if ver(f"contratos/{i}")["s"]["reajuste"]:
                    padrao = ver(f"contratos/{i}/reajuste")
                    guarda("r-" + i, padrao)
                    for x in padrao["indices"]:
                        guarda(f"r-{i}-{x}", {**ver(f"contratos/{i}/reajuste?indice={x}"), "de_onde": padrao["de_onde"]})
            for n, x in json.loads((AQUI / "repactuacao_exemplo.json").read_text(encoding="utf-8")).items():
                guarda(n, x)
            guarda("papeis", ver(f"empresas/{e}/papeis"))
            guarda("licitacoes", {**ver(f"empresas/{e}/licitacoes"), "equipe": [DONA, CONTRATOS, PAPELADA]})
            for i in ids.values():
                guarda("c-" + i, {**ver(f"contratos/{i}"), "leitura": "1"})
            for a, i in nomes.items():
                p = saida.parent / i / "analise.json"
                p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), **{k: v for k, v in ver(f"analises/{a}").items() if k in ("mesa", "cruzado", "sinal", "limite_pedido", "sessao", "atestados", "tem_atestados")}}, ensure_ascii=False), encoding="utf-8")
    usuario = {"email": DONA, "dono": DONA, "membro": False, "assinante": False, "plano": "empresa", "usadas": len(exemplos), "total": 400}
    return {"hoje": dia.isoformat(), "demo": {"aviso": AVISO, "usuario": usuario}, "contratos": list(ids.values())}


def do_cnpj(g, e: str, pn: dict, dia: date) -> dict:
    """A mesma empresa do painel, no formato da consulta por CNPJ, com a estimativa pelo índice de cada contrato."""
    cs = [c for c in g.contratos(e, dia) if not c["fora"]]
    g.estimar(cs, dia)
    por = {c["controle"]: c for c in cs}
    unicos = raiox.em_vigor([{**c, "cnpj": "00000000000100"} for c in cs], dia)
    r = raiox.resumir(unicos, {k: c["termos"] or [] for k, c in por.items()}, None, dia)
    for x in r["contratos"]:
        x |= {"estimativa": por[x["controle"]].get("estimativa"), "lido": por[x["controle"]]["dados"].get("reajuste") or ""}
    r["contratos"].sort(key=lambda x: -((x["estimativa"] or {}).get("mes") or 0))
    r |= {"por_mes": pn["reajuste"]["mes"], "atrasado": pn["reajuste"]["atrasado"], "fizeram_ano": pn["reajuste"]["contratos"], "exemplo": "Os contratos são reais, de empresas diferentes, reunidos para mostrar como funciona."}
    campos = ("controle", "orgao", "objeto", "valor", "assinatura", "inicio", "fim")
    return {"resposta": r, "oficio": TIMBRE, "contratos": [{"c": {**{k: c[k] for k in campos}, "mao": c["mao"]}, "ts": c["termos"] or [], "lido": c["dados"].get("reajuste") or "",
            "dados": {**{k: c[k] for k in ("numero", "unidade", "objeto", "assinatura")}, "fornecedor": EMPRESA, "aditivos": len(c["termos"] or [])}} for c in cs]}  # fmt: skip


def _linhas(banco, sql: str) -> list:
    with banco.abre() as b:
        return b.execute(sql).fetchall()


def main(destino: str, *pacotes: str) -> None:
    dominio = os.environ.get("PAPERO_DEMO_DOMINIO", "")  # com domínio próprio, o site fica na raiz
    base = "" if dominio else "/papero-licita"
    saida = Path(destino)
    if saida.exists() and any(saida.iterdir()):
        raise SystemExit(f"{saida} não está vazia")
    ids = ["exemplo" + (f"-{n}" if n > 1 else "") for n in range(1, len(pacotes) + 1)]
    with ThreadPoolExecutor(3) as varios:
        exemplos = list(varios.map(lambda x: exemplo(Path(x[1]), x[0], saida / "dados" / x[0]), zip(ids, pacotes)))
    eu = {
        "local": False, "contato": "", "responsavel": "", "raiox": True, "fale": False, "whatsapp": re.sub(r"\D", "", os.environ.get("PAPERO_WHATSAPP", "")), "exemplos": exemplos, "llm": True, "ocr": 400, "max_mb": 200, "portal": False, "usuario": None,
        "planos": {k: {"nome": p.nome, "preco": p.preco, "analises": p.analises, "dias": p.dias, "cnpjs": p.cnpjs, "pessoas": p.pessoas, "api": p.api, "aberto": False, "llm": p.llm} for k, p in _planos().items()},
    }  # fmt: skip
    real = os.environ.get("PAPERO_INDICE") or sys.exit("diga em PAPERO_INDICE onde está o índice do PNCP")
    recortar(real, saida / "dados" / "busca", date.today())
    print(por_cnpj(real, saida / "dados" / "cnpj", date.today()), "contratos na consulta por CNPJ")
    with tempfile.TemporaryDirectory() as t:
        indices = {n: {k: str(v) for k, v in reajuste.serie(n, Path(t)).items()} for n in reajuste.SERIES}
    (saida / "dados" / "cnpj" / "base.json").write_text(json.dumps({"indices": indices, "cobertura": Indice(Path(real)).cobertura()}), encoding="utf-8")
    extra = painel(saida / "dados" / "painel", exemplos, date.today(), real)
    contratos = extra.pop("contratos")
    eu |= extra
    for e in exemplos:
        e.pop("resumo")
    (saida / "dados" / "eu.json").write_text(json.dumps(eu, ensure_ascii=False), encoding="utf-8")

    js = (TELAS / "app.js").read_text(encoding="utf-8")
    js = js.replace("location.pathname", "caminho()")
    js = trocar(js, "moldura();const p=caminho(),u=EU.usuario;", "const p=caminho();EU.usuario=noPainel(p)?EU.demo.usuario:null;const u=EU.usuario;moldura();")
    js = trocar(js, "nv('/documentos','Documentos'),nv('/conta','Conta')]", "nv('/documentos','Documentos'),nv('/','Sair do exemplo')]")
    js = trocar(js, "ex,cp,pn", "nv('/hoje','Painel de exemplo'),cp,pn")  # os editais de exemplo são os mesmos de Licitações, no painel
    js = trocar(js, "function entrar(){", "function entrar(){return entrarDemo()}function entrarSite(){")
    js = trocar(js, "lk('/privacidade','Privacidade'),lk('/termos','Termos de uso')", "el('span',{},'Demonstração, sem cadastro e sem envio de arquivos'),el('a',{href:REPO},'Código no GitHub')")  # fmt: skip
    # aberta pelo painel, a licitação usa a data inventada dele
    js = trocar(js, "itens=[];document.title=A.nome", "itens=[],DP=EU.usuario&&A.sessao;if(DP){F.sessao=null;c.encerramento=DP}document.title=A.nome")
    js = trocar(js, "    el('section',{class:'faixa meia'},el('div',{class:'col'},el('h2',{},'Do CNPJ ao ofício", """    el('figure',{class:'filme'},el('video',{controls:true,preload:'none',playsinline:true,width:1920,height:1080,poster:BASE+'/video.webp',src:BASE+'/video.mp4','aria-label':'Demonstração em vídeo, com música e sem narração'}),el('figcaption',{class:'fraco peq'},'46 segundos, com música.')),
    el('section',{class:'faixa meia'},el('div',{class:'col'},el('h2',{},'Do CNPJ ao ofício""")
    # sem cadastro nem envio, a chamada é ver os exemplos
    js = trocar(js, "X.length>0&&lk('/exemplos','Ver editais de exemplo')", "el('button',{class:'lk',type:'button',onclick:usaExemplo},'Testar com uma empresa de exemplo')")  # fmt: skip
    js = trocar(js, ",nv('/entrar','Entrar'),el('a',{class:'bt p so',href:'/entrar'},'Testar grátis')", "")
    js = trocar(js, "el('a',{class:'bt',href:'/entrar'},'Começar')", "EU.whatsapp?el('a',{class:'bt',target:'_blank',rel:'noopener',href:oi()},'Falar no WhatsApp'):el('span',{class:'bt parado'},'Em breve')")
    js = trocar(js, ",lk('/entrar','Analise o seu de graça')", ",el('a',{href:EU.exemplos.find(e=>e.id===A.id).pncp,target:'_blank',rel:'noopener'},'Ver no PNCP')")  # fmt: skip
    (saida / "app.js").write_text(js, encoding="utf-8")
    emp = (TELAS / "empresa.js").read_text(encoding="utf-8").replace("location.pathname", "caminho()")
    emp = trocar(emp, "history.replaceState({},'',caminho())", "0")
    # no exemplo o contrato não tem as páginas, então o botão leva ao PNCP
    emp = trocar(emp, "el('a',{class:'bt',href:'/a/'+c.leitura},'Ver nas páginas do contrato')", "el('a',{class:'bt',href:c.pncp,target:'_blank',rel:'noopener'},'Abrir o contrato no PNCP')")
    (saida / "empresa.js").write_text(emp, encoding="utf-8")
    shutil.copy(AQUI / "demo.js", saida / "demo.js")
    for f in TELAS.glob("*.svg"):
        shutil.copy(f, saida / f.name)
    css = (TELAS / "app.css").read_text(encoding="utf-8")
    css += ".filme{display:grid;gap:.6rem}.filme video{width:100%;height:auto;border:1px solid var(--linha);border-radius:12px;background:var(--sup)}\n"
    css += ".risco{position:absolute;background:#ffe65c;mix-blend-mode:multiply}\n"
    (saida / "app.css").write_text(css, encoding="utf-8")
    pag = (TELAS / "index.html").read_text(encoding="utf-8")
    dados = html.escape(json.dumps({e["id"]: {k: e[k] for k in ("docs", "pncp", "marcado")} for e in exemplos}, ensure_ascii=False))
    pag = trocar(pag, '<html lang="pt-BR">', f'<html lang="pt-BR" data-base="{base}" data-exemplos="{dados}">')  # fmt: skip
    for a in ("icone.svg", "app.css", "empresa.js", "app.js"):
        pag = trocar(pag, f'"/{a}"', f'"{base}/{a}"')
    pag = trocar(pag, f'<script src="{base}/empresa.js">', f'<script src="{base}/demo.js"></script>\n<script src="{base}/empresa.js">')  # fmt: skip
    pag = trocar(pag, '<meta charset="utf-8">', '<meta charset="utf-8"><meta name="robots" content="noindex">')
    for r in ("index.html", "404.html", *(f"{p}/index.html" for p in ("planos", "exemplos", "comparativo", "entrar", "hoje", "licitacoes", "radar", "abertas", "contratos", "documentos", "atestados", "precos", *(f"contratos/{i}" for i in contratos), *(f"a/{i}" for i in ids)))):
        (saida / r).parent.mkdir(parents=True, exist_ok=True)
        (saida / r).write_text(pag, encoding="utf-8")
    for f in (AQUI.parent / "docs" / "video").glob("video.*"):
        shutil.copy(f, saida / f.name)
    if revisao := os.environ.get("PAPERO_REVISAO"):  # página do especialista, feita por benchmark/revisao.py
        (saida / "revisao").mkdir()
        shutil.copy(revisao, saida / "revisao" / "index.html")
    (saida / ".nojekyll").touch()
    if dominio:
        (saida / "CNAME").write_text(dominio + "\n", encoding="utf-8")
    print(sum(1 for _ in saida.rglob("*.webp")), "páginas,", sum(f.stat().st_size for f in saida.rglob("*") if f.is_file()) // 1000, "kB em", saida)


if __name__ == "__main__":
    main(*sys.argv[1:])
