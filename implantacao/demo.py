"""Monta a demonstração estática (GitHub Pages): as mesmas telas do site, com análises já feitas.

python implantacao/demo.py DESTINO PACOTE_DO_PNCP [PACOTE_DO_PNCP ...]
"""

import base64
import hashlib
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
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from papero_licita import orgao, reajuste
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
    # para "Conferir agora" saber se o órgão publicou ou tirou arquivo depois desta leitura
    arquivos = json.loads((pacote / "processo.json").read_text(encoding="utf-8")).get("arquivos", [])
    (ex / "arquivos.json").write_text(json.dumps([[a["sequencialDocumento"], a.get("titulo") or ""] for a in arquivos], ensure_ascii=False), encoding="utf-8")
    pncp = f"https://pncp.gov.br/app/editais/{proc['orgaoEntidade']['cnpj']}/{proc['anoCompra']}/{proc['sequencialCompra']}"
    return {"id": id_, "nome": titulo(rel), **resumir(rel), "resumo": resumir(rel), "docs": docs, "pncp": pncp, "marcado": next(ex.glob("marcado.*")).name}


# o que é inventado no painel de exemplo: certidões, decisões e a data de cada licitação
PAPEIS = [("fgts", "", 3), ("cndt", "", 20), ("fazenda_federal", "", 101), ("fazenda_estadual", "", 12), ("fazenda_municipal", "", 47), ("falencia", "", -6), ("cnpj", "", None), ("ato_constitutivo", "", None), ("atestado", "limpeza predial", None)]
DONA, CONTRATOS, PAPELADA = (f"{n}@exemplo.com.br" for n in ("mariana.costa", "rafael.nogueira", "luiza.andrade"))
CONTATO = "beatrizalmeidafelicio@gmail.com"  # o que a página mostra para quem quer contratar
CNPJ = "84716302000150"  # não consta na Receita
EMPRESA = "Aroeira Norte Serviços Prediais Ltda."  # empresa, cidade e pessoas inventadas
TIMBRE = {"razao": EMPRESA, "cidade": "Serra Alva", "uf": "GO", "endereco": "Av. das Aroeiras, 1200, sala 4, Centro", "contato": "contratos@exemplo.com.br", "assina": "Mariana Costa", "cargo": "Diretora de Contratos", "logo": "data:image/png;base64," + base64.b64encode((AQUI / "logo_exemplo.png").read_bytes()).decode()}
# as primeiras licitações da linha de comando, que são do ramo da empresa; as outras ficam só na página de exemplos
MESA = [("vamos", DONA, 9), ("", "", 5), ("vamos", CONTRATOS, 16), ("talvez", DONA, 22), ("nao", "", 12)]
# pedidos já feitos ao órgão: contrato no PNCP, etapa, processo e há quantos dias foi protocolado
PEDIDOS = [("14951451000119-2-000026/2025", "protocolado", "2026/00418-7", 9), ("41814509000155-2-000003/2025", "analise", "0418/2026", 37), ("00509968000148-2-004643/2025", "publicado", "6002314/2026-00", 41)]
BALANCO = {"exercicio": 2025, "ativo_circulante": 4_218_300.40, "realizavel": 312_000, "ativo_total": 7_905_640.15, "passivo_circulante": 2_604_118.90, "passivo_longo": 1_122_450, "patrimonio": 4_179_071.25, "capital": 2_000_000}
# (o que comprova, quem emitiu, início e fim em dias, quantidades, registro no conselho, CAT, responsável técnico)
ATESTADOS = [
    ("Serviços de limpeza, asseio e conservação predial, com fornecimento de mão de obra, materiais e equipamentos", "Prefeitura de Serra Alva", -1400, -305, [(12500, "m²"), (42, "postos")], False, "", ""),
    ("Serviços de dedetização, desratização e controle de pragas em prédios públicos", "Câmara Municipal de Serra Alva", -800, -440, [(9600, "m²")], False, "", ""),
    ("Manutenção predial preventiva e corretiva, com serviços elétricos, hidráulicos e civis", "Município de Pedra Clara", -1100, -500, [(18000, "m²")], True, "1020260001847", "Paulo Tavares, engenharia civil"),
    ("Serviços de portaria e controle de acesso", "Hospital Regional de Serra Alva", -1090, -5, [(65, "postos")], False, "", ""),
]
AVISO = "Os contratos estão publicados no PNCP, mas são de empresas diferentes, reunidos aqui. No radar, nos concorrentes e nos preços, os nomes dos fornecedores foram omitidos. A busca funciona com as suas palavras, sobre um recorte do PNCP do dia indicado. As certidões, os atestados, o balanço, os pedidos ao órgão, as notas a receber, os custos do lance, a parceira com sanção, as pessoas, a cidade e as datas das licitações também são inventados."


# notas inventadas: contrato no PNCP, número, emitida há, prazo, valor líquido e recebida há (None: em aberto)
NOTAS = [("62428073000136-2-000023/2025", "1187", 97, 30, 48_310.72, None), ("62428073000136-2-000023/2025", "1214", 66, 30, 48_310.72, None), ("08778268000160-2-001619/2025", "1230", 48, 30, 21_964.05, None),
         ("08778268000160-2-001619/2025", "1251", 18, 30, 21_964.05, None), ("00509968000148-2-004643/2025", "1209", 88, 30, 17_402.90, 21)]  # fmt: skip
PARCEIRA = {"cnpj": "22222222000100", "nome": "Parceira fictícia Ltda.", "propria": False, "sancoes": [{"cadastro": "CEIS", "categoria": "Impedimento de licitar e contratar", "orgao": "Prefeitura de Pedra Clara", "uf": "GO", "fim": "2027-08-14", "alcance": "No ente que aplicou", "mesmo": True, "cnpj": "22222222000100", "processo": "0418/2025"}]}  # CNPJ impossível: os dígitos não batem


def sem_nomes(real: str, busca: dict, clientes: set, dia: date, descontos: dict) -> dict:
    """Os concorrentes do ramo no índice de verdade, sem dizer quem são."""
    from papero_licita import concorrentes, radar
    from papero_licita.web.empresa import link_pncp

    busca, indice = radar.limpar(busca), Indice(Path(real))
    r = concorrentes.agrupar(concorrentes.procurar(indice, busca, dia), CNPJ, clientes, dia)
    nomes = {}
    for n, x in enumerate(r["empresas"], 1):
        nomes[x["nome"]] = f"Fornecedor {n}"
        raiz = x.pop("raiz")
        x.pop("compras")
        if n <= concorrentes.LER:
            x["desconto"] = descontos.get(hashlib.sha256(raiz.encode()).hexdigest()[:16])
        x.update(cnpj="", nome=f"Fornecedor {n}", acabando=[{**c, "pncp": link_pncp(c["controle"])} for c in x["acabando"]])
    for o in r["orgaos"]:
        for q in o["quem"]:
            q["nome"] = nomes.get(q["nome"], "Outro fornecedor")
    return {"busca": busca, "ufs": radar.UFS, "lendo": False, "lidas_de": concorrentes.LER, "cobertura": indice.cobertura(), **r}


def orgao_sem_nomes(x: dict) -> dict:
    """O raio-x do órgão sem dizer quem fornece, nem na lista nem dentro do objeto."""
    from papero_licita.modelo import dobrar

    cita = lambda c: any(len(p) > 4 and p in dobrar(c["objeto"] or "") for p in dobrar(c["nome"] or "").split()[:2])
    for n, f in enumerate(x["fornecedores"], 1):
        f["nome"] = f["nome"] if f["voce"] else f"Fornecedor {n}"
    x["acabando"] = [{**c, "nome": "nome omitido"} for c in x["acabando"] if not cita(c)]
    k = x["continuidade"]
    k["exemplos"] = [{**p, **{q: {**p[q], "nome": ""} for q in ("antes", "depois")}} for p in k["exemplos"] if not cita(p["antes"]) and not cita(p["depois"])]
    return x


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
    empresa.Vigia.achar_orcamento = lambda self, i: None  # chegaria no meio da montagem e mudaria a conta entre uma tela e outra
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
            e = g.nova_empresa(conta, CNPJ, EMPRESA, 5)
            with banco.abre() as b:  # a conta de exemplo é da Mariana; Rafael e Luiza entraram na equipe
                b.execute("update usuarios set email=?, cuida=? where id=?", (DONA, json.dumps({"documentos": PAPELADA, "contratos": CONTRATOS}), conta))
                for x in (CONTRATOS, PAPELADA):
                    b.execute("insert into equipe(conta,email,criado) values(?,?,?)", (conta, x, time.time()))
                    b.execute("insert into usuarios(publico,email,criado,plano,conta_de) values(?,?,?,'local',?)", (x, x, time.time(), conta))
            banco.usuario_local = lambda: dict(_linhas(banco, f"select * from usuarios where id={conta}")[0])
            g.campos("empresas", e, oficio=json.dumps(TIMBRE, ensure_ascii=False))
            g.guardar_contratos(e, [{**x["base"], "cnpj": CNPJ} for x in reais])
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
                g.campos("carteira", ids[x["base"]["controle"]], termos=json.dumps(x["termos"]), termos_em=time.time(), leitura=a, dados=json.dumps({**resumir(rel), "orcamento": {}}))
            for tipo, nome, n in PAPEIS:
                g.novo_papel(e, tipo, nome, None if n is None else d(n))
            for o, org, a, z, qs, registro, cat, tecnico in ATESTADOS:
                corpo = {"objeto": o, "orgao": org, "inicio": d(a), "fim": d(z), "quantidades": [{"quanto": n, "unidade": u} for n, u in qs], "conselho": registro, "cat": cat, "profissional": tecnico}
                c.post(f"/api/empresas/{e}/atestados", json=corpo).raise_for_status()
            c.put(f"/api/empresas/{e}/balanco", json=BALANCO).raise_for_status()
            for controle, etapa, processo, n in PEDIDOS:
                i, ficha = ids[controle], c.get(f"/api/contratos/{ids[controle]}").json()
                x = c.get(f"/api/contratos/{i}/reajuste?indice={ficha['dados'].get('reajuste') or 'IPCA'}").json()
                corpo = {"desde": x["desde"], "estado": etapa, "processo": processo, "protocolado": d(-n), "mes": x["mes"], "antes": round(x["atrasado_total"] - x["atrasado"], 2), "indice": x["indice"], "percentual": x["percentual"]}
                c.put(f"/api/contratos/{i}/pedido", json=corpo).raise_for_status()
            for controle, numero, emitida, prazo, valor, recebida in NOTAS:
                corpo = {"contrato": ids[controle], "numero": numero, "emissao": d(-emitida), "vencimento": d(prazo - emitida), "valor": valor, **({"pago_em": d(-recebida), "valor_pago": valor} if recebida else {})}
                c.post(f"/api/empresas/{e}/notas", json={"notas": [corpo]}).raise_for_status()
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
                txt = json.dumps(x, ensure_ascii=False)
                for a, i in nomes.items():
                    txt = txt.replace(a, i)
                (saida / f"{nome}.json").write_text(txt, encoding="utf-8")

            ver = lambda u: c.get("/api/" + u).raise_for_status().json()
            guarda("empresas", ver("empresas"))
            g.campos("empresas", e, radar=json.dumps(do_radar["busca"], ensure_ascii=False))
            guarda("painel", ver(f"painel/{e}"))
            guarda("contratos", ver(f"empresas/{e}/contratos"))
            clientes = sorted({x["base"]["orgao_cnpj"] for x in reais if x["base"].get("orgao_cnpj")})
            guarda("abertas", {**ver(f"empresas/{e}/abertas"), "clientes": clientes})
            # plano anual e preços: lidos do PNCP uma vez e guardados, para a página não depender da rede
            mercado = json.loads((AQUI / "mercado_exemplo.json").read_text(encoding="utf-8"))
            r = ver(f"empresas/{e}/radar")
            guarda("radar", {**r, "clientes": clientes, "conferindo": False, "itens": [{**x, "plano": mercado["planos"].get(x["controle"])} for x in r["itens"]]})
            for n, x in enumerate(mercado["precos"].values()):
                guarda(f"precos-{n}" if n else "precos", x)
            guarda("sancoes", {"dia": d(0), "quem": [{"cnpj": CNPJ, "nome": EMPRESA, "propria": True, "sancoes": []}, PARCEIRA]})
            guarda("concorrentes", sem_nomes(real, do_radar["busca"], set(clientes), dia, mercado["descontos"]))
            verdade, vigia = Indice(Path(real)), app.state.vigia
            for o in clientes:
                vigia.indice.por_no_cofre(vigia.chave_orgao(o), orgao.raio(verdade.do_orgao(o), dia))
                x = c.get(f"/api/orgaos/{o}?empresa={e}")
                if x.status_code == 200:
                    guarda("orgao-" + o, {**orgao_sem_nomes(x.json()), "cobertura": verdade.cobertura()})
            for x in ("atestados", "pedidos", "balanco", "recebimentos", "indicadores"):
                guarda(x, ver(f"empresas/{e}/{x}"))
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
            for i in {ids[x[0]] for x in NOTAS}:
                for x in ("", *ver(f"contratos/{i}/cobranca")["indices"], "nenhum"):
                    guarda(f"n-{i}" + (f"-{x}" if x else ""), ver(f"contratos/{i}/cobranca" + (f"?indice={x}" if x else "")))
            for i in ids.values():
                guarda("c-" + i, {**ver(f"contratos/{i}"), "leitura": "1"})
            for a, i in nomes.items():
                p = saida.parent / i / "analise.json"
                p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), **{k: v for k, v in ver(f"analises/{a}").items() if k in ("mesa", "cruzado", "sinal", "limite_pedido", "sessao", "atestados", "tem_atestados", "economica")}}, ensure_ascii=False), encoding="utf-8")
    usuario = {"email": DONA, "dono": DONA, "membro": False, "assinante": False, "plano": "empresa", "usadas": len(exemplos), "total": _planos()["empresa"].analises}
    orgaos = sorted(p.stem[6:] for p in saida.glob("orgao-*.json"))
    return {"hoje": dia.isoformat(), "orgaos": orgaos, "demo": {"aviso": AVISO, "usuario": usuario}, "contratos": list(ids.values())}


# quando cada biblioteca é baixada pelo navegador: sempre, com Word/Excel/RTF/ZIP ou para o relatório
GRUPO = {"pypdfium2": "base", "defusedxml": "base", "pillow": "base"} | dict.fromkeys(("openpyxl", "et_xmlfile", "xlrd", "olefile", "striprtf"), "escritorio")
GRUPO |= dict.fromkeys(("fpdf2", "fonttools", "pypdf"), "relatorio")


def motor(saida: Path) -> None:
    """O leitor que roda no navegador: Pyodide e bibliotecas, conferidos por hash, mais o código do servidor."""
    origem = Path(os.environ.get("PAPERO_MOTOR") or sys.exit("diga em PAPERO_MOTOR onde estão os arquivos de motor.sha256"))
    saida.mkdir(exist_ok=True)
    grupos = {"base": [], "escritorio": [], "relatorio": []}
    for linha in (AQUI / "motor.sha256").read_text(encoding="utf-8").splitlines():
        soma, nome = linha.split()
        dados = (origem / nome).read_bytes()
        if hashlib.sha256(dados).hexdigest() != soma:
            raise SystemExit(f"{nome} não confere com motor.sha256")
        (saida / nome).write_bytes(dados)
        if nome.endswith(".whl"):
            grupos[GRUPO[nome.split("-")[0]]].append(nome)
    import papero_extract
    import papero_licita

    with zipfile.ZipFile(saida / "papero.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(AQUI / "motor.py", "motor.py")
        for m in (papero_extract, papero_licita):
            raiz = Path(m.__file__).parent
            for f in sorted(raiz.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and ("telas" not in f.parts or f.name == "logo-claro.svg"):
                    z.write(f, f.relative_to(raiz.parent).as_posix())
    grupos["base"].append("papero.zip")
    total = sum((saida / n).stat().st_size for n in (*grupos["base"], "pyodide.asm.wasm", "python_stdlib.zip"))
    (saida / "pacotes.json").write_text(json.dumps({**grupos, "total": total}), encoding="utf-8")
    shutil.copy(AQUI / "motor.js", saida / "motor.js")


def _linhas(banco, sql: str) -> list:
    with banco.abre() as b:
        return b.execute(sql).fetchall()


def main(destino: str, *pacotes: str) -> None:
    dominio = os.environ.get("PAPERO_DEMO_DOMINIO", "")  # com domínio próprio, o site fica na raiz
    saida = Path(destino)
    if saida.exists() and any(saida.iterdir()):
        raise SystemExit(f"{saida} não está vazia")
    ids = ["exemplo" + (f"-{n}" if n > 1 else "") for n in range(1, len(pacotes) + 1)]
    with ThreadPoolExecutor(3) as varios:
        exemplos = list(varios.map(lambda x: exemplo(Path(x[1]), x[0], saida / "dados" / x[0]), zip(ids, pacotes)))
    eu = {
        "local": False, "contato": os.environ.get("PAPERO_CONTATO", CONTATO), "responsavel": "", "raiox": True, "fale": False, "whatsapp": re.sub(r"\D", "", os.environ.get("PAPERO_WHATSAPP", "")), "exemplos": exemplos, "llm": False, "ocr": 400, "max_mb": 200, "portal": False, "usuario": None,
        "planos": {k: {"nome": p.nome, "preco": p.preco, "analises": p.analises, "dias": p.dias, "cnpjs": p.cnpjs, "pessoas": p.pessoas, "api": p.api, "aberto": False, "llm": False, "inclui": p.inclui} for k, p in _planos().items()},
    }  # fmt: skip
    real = os.environ.get("PAPERO_INDICE") or sys.exit("diga em PAPERO_INDICE onde está o índice do PNCP")
    recortar(real, saida / "dados" / "busca", date.today())
    print(por_cnpj(real, saida / "dados" / "cnpj", date.today()), "contratos na consulta por CNPJ")
    with tempfile.TemporaryDirectory() as t:
        indices = {n: {k: str(v) for k, v in reajuste.serie(n, Path(t)).items()} for n in reajuste.SERIES}
    (saida / "dados" / "cnpj" / "base.json").write_text(json.dumps({"indices": indices, "cobertura": Indice(Path(real)).cobertura()}), encoding="utf-8")
    extra = painel(saida / "dados" / "painel", exemplos, date.today(), real)
    contratos, orgaos = extra.pop("contratos"), extra.pop("orgaos")
    eu |= extra
    for e in exemplos:
        e.pop("resumo")
    (saida / "dados" / "eu.json").write_text(json.dumps(eu, ensure_ascii=False), encoding="utf-8")

    telas(saida, exemplos, contratos, orgaos, dominio)


def telas(saida: Path, exemplos: list[dict], contratos: list[str], orgaos: list[str], dominio: str = "") -> None:
    """As páginas e o leitor, por cima dos dados já prontos."""
    base = "" if dominio else "/papero-licita"
    js = (TELAS / "app.js").read_text(encoding="utf-8")
    js = js.replace("location.pathname", "caminho()")
    js = trocar(js, "moldura();const p=caminho(),u=EU.usuario;", "const p=caminho();EU.usuario=noPainel(p)?EU.demo.usuario:null;const u=EU.usuario;moldura();")
    js = trocar(js, "nv('/documentos','Documentos'),nv('/conta','Conta')]", "nv('/documentos','Documentos'),nv('/planos','Planos'),nv('/','Sair do exemplo')]")
    js = trocar(js, "nv('/planos','Planos'),nv('/entrar','Entrar')]", "nv('/planos','Planos'),nv('/hoje','Painel de exemplo')]")
    js = trocar(js, "function entrar(){", "function entrar(){return ir('/analisar')}function entrarSite(){")
    js = trocar(js, "    itens.length>0&&el('dl',{class:'fatos'}", "    faixaGratis(),itens.length>0&&el('dl',{class:'fatos'}")
    site = (TELAS / "site.js").read_text(encoding="utf-8").replace("location.pathname", "caminho()")
    site, n = re.subn(r",el\('a',\{href:'https://github\.com/[^']*'\},'Método e erros conhecidos'\)", "", site)
    if n != 1 or "github.com" in js + site:
        raise SystemExit("sobrou endereço do GitHub na demonstração")  # fmt: skip
    # aberta pelo painel, a licitação usa a data inventada dele
    js = trocar(js, "itens=[];document.title=A.nome", "itens=[],DP=EU.usuario&&A.id.startsWith('exemplo')&&A.sessao;if(DP){F.sessao=null;c.encerramento=DP}document.title=A.nome")
    site = trocar(site, "    el('section',{class:'bloco escuro',id:'numeros'}", """    el('figure',{class:'filme'},el('video',{controls:true,preload:'none',playsinline:true,width:1920,height:1080,poster:BASE+'/video.webp',src:BASE+'/video.mp4','aria-label':'Demonstração em vídeo, com música e sem narração'}),el('figcaption',{class:'fraco peq'},'Um minuto e quinze, com música.')),
    el('section',{class:'bloco escuro',id:'numeros'}""")
    site = trocar(site, "    bloco('seguranca',", "    doRamo(),vitrinePainel(),\n    bloco('seguranca',")
    site = trocar(site, "análises grátis, sem cartão.", "análises grátis, sem cadastro. O arquivo não sai do seu computador.")
    (saida / "site.js").write_text(site, encoding="utf-8")
    shutil.copy(TELAS / "inter.woff2", saida / "inter.woff2")
    js = trocar(js, "el('a',{class:'bt',href:'/entrar'},'Começar')", "el('a',{class:'bt',href:'/analisar'},'Começar')")
    js = trocar(js, ",lk('/entrar','Analise o seu de graça')", ",el('a',{href:EU.exemplos.find(e=>e.id===A.id).pncp,target:'_blank',rel:'noopener'},'Ver no PNCP'),lk('/analisar','Analisar o seu grátis')")  # fmt: skip
    (saida / "app.js").write_text(js, encoding="utf-8")
    emp = (TELAS / "empresa.js").read_text(encoding="utf-8").replace("location.pathname", "caminho()")
    # no exemplo o contrato não tem as páginas, então o botão leva ao PNCP
    emp = trocar(emp, "el('a',{class:'bt',href:'/a/'+c.leitura},'Ver nas páginas do contrato')", "el('a',{class:'bt',href:c.pncp,target:'_blank',rel:'noopener'},'Abrir o contrato no PNCP')")
    (saida / "empresa.js").write_text(emp, encoding="utf-8")
    for a in ("dinheiro.js", "indicadores.js"):
        (saida / a).write_text((TELAS / a).read_text(encoding="utf-8").replace("location.pathname", "caminho()"), encoding="utf-8")
    shutil.copy(AQUI / "demo.js", saida / "demo.js")
    shutil.copy(AQUI / "gratis.js", saida / "gratis.js")
    motor(saida / "motor")
    for f in TELAS.glob("*.svg"):
        shutil.copy(f, saida / f.name)
    css = (TELAS / "app.css").read_text(encoding="utf-8")
    css += ".filme{display:grid;gap:.6rem}.filme video{width:100%;height:auto;border:1px solid var(--linha);border-radius:12px;background:var(--sup)}\n"
    css += ".risco{position:absolute;background:#ffe65c;mix-blend-mode:multiply}\n"
    (saida / "app.css").write_text(css, encoding="utf-8")
    pag = (TELAS / "index.html").read_text(encoding="utf-8")
    dados = html.escape(json.dumps({e["id"]: {k: e[k] for k in ("docs", "pncp", "marcado")} for e in exemplos}, ensure_ascii=False))
    pag = trocar(pag, '<html lang="pt-BR">', f'<html lang="pt-BR" data-base="{base}" data-exemplos="{dados}">')  # fmt: skip
    for a in ("icone.svg", "app.css", "empresa.js", "dinheiro.js", "indicadores.js", "site.js", "app.js"):
        pag = trocar(pag, f'"/{a}"', f'"{base}/{a}"')
    pag = trocar(pag, f'<script src="{base}/empresa.js">', f'<script src="{base}/demo.js"></script>\n<script src="{base}/gratis.js"></script>\n<script src="{base}/empresa.js">')  # fmt: skip
    # o navegador guarda os arquivos por dez minutos: com a marca do conteúdo no endereço, a versão nova aparece na hora
    marca = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()[:10]
    site = (saida / "site.js").read_text(encoding="utf-8")
    for v in (AQUI.parent / "docs" / "video").glob("video.*"):
        site = trocar(site, f"/{v.name}'", f"/{v.name}?v={marca(v)}'")
    (saida / "site.js").write_text(site, encoding="utf-8")
    pag = re.sub(rf'"{base}/([\w-]+\.(?:js|css))"', lambda m: f'"{base}/{m[1]}?v={marca(saida / m[1])}"', pag)
    pag = trocar(pag, '<meta charset="utf-8">', '<meta charset="utf-8"><meta name="robots" content="noindex">')
    for r in ("index.html", "404.html", *(f"{p}/index.html" for p in ("analisar", "painel", "planos", "consulta", "exemplos", "comparativo", "resultados", "privacidade", "termos", "entrar", "hoje", "indicadores", "licitacoes", "radar", "abertas", "contratos", "documentos", "atestados", "balanco", "pedidos", "precos", "recebimentos", "concorrentes", "sancoes", *(f"contratos/{i}" for i in contratos), *(f"orgaos/{o}" for o in orgaos), *(f"a/{e['id']}" for e in exemplos)))):
        (saida / r).parent.mkdir(parents=True, exist_ok=True)
        (saida / r).write_text(pag, encoding="utf-8")
    for f in (AQUI.parent / "docs" / "video").glob("video.*"):
        shutil.copy(f, saida / f.name)
    if revisao := os.environ.get("PAPERO_REVISAO"):  # página do especialista, feita por benchmark/revisao.py
        (saida / "revisao").mkdir(exist_ok=True)
        shutil.copy(revisao, saida / "revisao" / "index.html")
    if alertas := os.environ.get("PAPERO_REVISAO_ALERTAS"):  # a dos alertas, feita por benchmark/revisao_alertas.py
        (saida / "revisao" / "alertas").mkdir(parents=True, exist_ok=True)
        shutil.copy(alertas, saida / "revisao" / "alertas" / "index.html")
    (saida / ".nojekyll").touch()
    if dominio:
        (saida / "CNAME").write_text(dominio + "\n", encoding="utf-8")
    print(sum(1 for _ in saida.rglob("*.webp")), "páginas,", sum(f.stat().st_size for f in saida.rglob("*") if f.is_file()) // 1000, "kB em", saida)


if __name__ == "__main__":
    main(*sys.argv[1:])
