"""Licitações abertas, o que cada pessoa pode, histórico e integração."""
import csv
import io
import json
import time

import pytest
from test_empresa import painel, registro  # noqa: F401
from test_web import entrar, site  # noqa: F401

from papero_licita import abertas as A
from papero_licita.contratos import Indice
from papero_licita.web import correio, integra
from papero_licita.web.config import Plano


def aberta(n, objeto, uf="GO", valor=1000.0, fim="2099-01-10T09:00:00", **k):
    return {"numeroControlePNCP": f"00394460000141-1-{n:06}/2026", "orgaoEntidade": {"cnpj": k.pop("orgao", "00394460000141"), "razaoSocial": "ORGAO X"}, "unidadeOrgao": {"ufSigla": uf, "municipioNome": "Goiânia", "nomeUnidade": "U"},
            "modalidadeId": 6, "objetoCompra": objeto, "valorTotalEstimado": valor, "srp": False, "dataAberturaProposta": "2026-12-20T08:00:00", "dataEncerramentoProposta": fim, "dataPublicacaoPncp": "2026-12-20T10:00:00", "linkSistemaOrigem": "https://compras.exemplo/1", **k}  # fmt: skip


class Resposta:
    def __init__(self, x, s=200):
        self.x, self.status_code, self.content = x, s, b"x"

    def json(self):
        return self.x


def falso(monkeypatch, listas, itens=None):
    """O PNCP de mentira: {modalidade: [registros]}, duas por página."""
    def pegar(url, params=None, **k):
        if url.endswith("/itens"):
            return Resposta([{"descricao": d} for d in (itens or {}).get(int(url.split("/")[-2]), [])])
        ls = listas.get(params["codigoModalidadeContratacao"], [])
        p = params["pagina"]
        return Resposta({"data": ls[(p - 1) * 2 : p * 2], "totalRegistros": len(ls), "totalPaginas": (len(ls) + 1) // 2})

    monkeypatch.setattr(A, "pegar", pegar)


def busca(*palavras, menos=(), ufs=(), minimo=0):
    return {"palavras": list(palavras), "menos": list(menos), "ufs": list(ufs), "minimo": minimo}


def quais(ls):
    return sorted(int(x["controle"][17:23]) for x in ls)


# --- a coleta e a busca
def test_volta_completa_tira_quem_sumiu_so_na_segunda_ausencia(tmp_path, monkeypatch):
    i = Indice(tmp_path / "c.db")
    um, dois, tres = (aberta(n, "Serviço de limpeza predial") for n in (1, 2, 3))
    falso(monkeypatch, {6: [um, dois, tres]})
    assert A.coletar(i, avisa=lambda t: None) == 0
    assert quais(A.procurar(i, busca("limpeza"))) == [1, 2, 3]
    falso(monkeypatch, {6: [um, dois]})
    A.coletar(i, avisa=lambda t: None)
    assert quais(A.procurar(i, busca("limpeza"))) == [1, 2, 3]  # pode ter escapado na troca de página
    A.coletar(i, avisa=lambda t: None)
    assert quais(A.procurar(i, busca("limpeza"))) == [1, 2]


def test_volta_que_falha_nao_apaga_nem_se_diz_completa(tmp_path, monkeypatch):
    i = Indice(tmp_path / "c.db")
    falso(monkeypatch, {6: [aberta(1, "Limpeza")]})
    A.coletar(i, avisa=lambda t: None)
    monkeypatch.setattr(A, "pegar", lambda *a, **k: (_ for _ in ()).throw(A.requests.RequestException("caiu")))
    assert A.coletar(i, avisa=lambda t: None) == len(A.MODALIDADES)
    assert quais(A.procurar(i, busca("limpeza"))) == [1]
    novo = Indice(tmp_path / "d.db")
    assert A.cobertura(novo)["atualizado"] is None and len(A.cobertura(novo)["faltam"]) == len(A.MODALIDADES)


def test_busca_no_objeto_e_num_item_so(tmp_path, monkeypatch):
    i = Indice(tmp_path / "c.db")
    falso(monkeypatch, {6: [aberta(1, "Gêneros alimentícios"), aberta(2, "Material de escritório"), aberta(3, "Limpeza predial", uf="SP", valor=None), aberta(4, "Café em pó", valor=10), aberta(5, "Café", fim="2020-01-01T09:00:00")]},
          {1: ["Arroz tipo 1", "Café em pó torrado"], 2: ["Caneta azul para café", "Papel em pó"]})
    A.coletar(i, avisa=lambda t: None)
    assert quais(A.procurar(i, busca("café pó"))) == [4]
    assert A.ler_itens(i, avisa=lambda t: None) == 4  # a vencida não gasta pedido
    r = {int(x["controle"][17:23]): x for x in A.procurar(i, busca("café pó"))}
    assert sorted(r) == [1, 4]  # as duas palavras em itens diferentes não valem
    assert r[1]["onde"] == "item" and r[1]["itens"] == ["Café em pó torrado"]
    assert quais(A.procurar(i, busca("café", minimo=500))) == [1, 2]
    assert quais(A.procurar(i, busca("café", menos=["caneta"]))) == [1, 4]
    assert quais(A.procurar(i, busca("limpeza", minimo=500, ufs=["SP"]))) == [3]  # sem valor publicado continua


def test_palavra_que_os_editais_nao_usam():
    from papero_licita.assunto import trocas
    ts = ["Serviço de transporte escolar", "Transportes de carga", "TRANSPORTE de pessoas", "Manutenção predial", "manutenção de frota", "transplante de mudas"]
    assert trocas(ts, ["transportadora"]) == {"transportadora": [("transporte", 3)]}
    assert trocas(ts, ["transporte", "carga", "xyz"]) == {}
    assert trocas(ts, ["manutentor frota"]) == {"manutentor": [("manutenção", 2)]}
    assert trocas(ts, ["dedetizadora"]) == {"dedetizadora": []}


def test_link_do_portal_so_se_for_endereco():
    assert A.linha(aberta(1, "x", linkSistemaOrigem="javascript:alert(1)"), 1)[13] == ""
    assert A.linha(aberta(1, "x", numeroControlePNCP="lixo"), 1) is None
    assert A.link("00394460000141-1-000007/2026") == "https://pncp.gov.br/app/editais/00394460000141/2026/7"


# --- na API
@pytest.fixture
def cheio(painel, monkeypatch):  # noqa: F811
    painel.falso = lambda *a: falso(monkeypatch, *a)
    painel.falso({6: [aberta(1, "Serviço de limpeza predial"), aberta(2, "Gêneros alimentícios")]})
    v = painel.app_.state.vigia
    A.coletar(v.indice, avisa=lambda t: None)
    painel.v = v
    return painel


def test_abertas_na_api_e_aviso_so_do_que_chega_depois(cheio):
    u = f"/api/empresas/{cheio.emp}/abertas"
    assert cheio.get(u).json()["sugestoes"] and cheio.get(f"/api/painel/{cheio.emp}").json()["abertas"] is None
    cheio.put(f"/api/empresas/{cheio.emp}/radar", json={"palavras": ["limpeza"]})
    x = cheio.get(u).json()["itens"]
    assert quais(x) == [1] and x[0]["pncp"].endswith("/2026/1") and x[0]["modalidade"] == "Pregão eletrônico"
    novas = lambda: [n for n in cheio.get(f"/api/painel/{cheio.emp}").json()["novidades"] if n["link"] == "/abertas"]
    cheio.v.avisar_abertas()
    assert novas() == []
    cheio.falso({6: [aberta(1, "Serviço de limpeza predial"), aberta(3, "Limpeza de fossa")]})
    A.coletar(cheio.v.indice, avisa=lambda t: None)
    cheio.v.avisar_abertas()
    cheio.v.avisar_abertas()
    assert len(novas()) == 1 and "Limpeza de fossa" in novas()[0]["texto"]
    assert cheio.put(u, json={"controle": x[0]["controle"], "nao": True}).status_code == 200
    assert [i["nao"] for i in cheio.get(u).json()["itens"]] == [True, False]
    assert cheio.get(f"/api/painel/{cheio.emp}").json()["abertas"] == 1
    assert cheio.put(u, json={"controle": "x"}).status_code == 400


# --- quem pode o quê
def equipe(c, monkeypatch, email, **acesso):
    monkeypatch.setattr(correio, "_enviar", lambda *a: None)
    c.cfg.planos["teste"] = Plano("Teste", 0, 50, 30, cnpjs=5, pessoas=9, api=True)
    entrar(c)
    r = c.post("/api/equipe", json={"email": email, **acesso})
    assert r.status_code == 200, r.text
    entrar(c, email)
    assert c.post("/api/equipe/aceitar", json={"conta": c.get("/api/equipe").json()["convites"][0]["conta"]}).status_code == 200


def rotas(app, metodos):
    pilha = list(app.routes)
    for r in pilha:
        for m in getattr(r, "methods", None) or ():
            if m in metodos and r.path.startswith("/api/") and not r.path.startswith("/api/v1/"):
                yield m, r.path


ABERTAS_A_TODOS = {"/api/interesse", "/api/zap/webhook", "/api/codigo", "/api/entrar", "/api/pagamento", "/api/sair", "/api/conta"}
SO_DELE = {"/api/zap", "/api/avisos", "/api/avisos/lidos", "/api/agenda", "/api/analises/{i}/email", "/api/equipe/aceitar"}


def test_quem_so_ve_nao_muda_nada_em_rota_nenhuma(cheio, monkeypatch):
    equipe(cheio, monkeypatch, "ve@empresa.com.br", papel="ve")
    assert cheio.get(f"/api/painel/{cheio.emp}").status_code == 200
    n = 0
    for m, p in rotas(cheio.app_, {"POST", "PUT", "DELETE", "PATCH"}):
        if p in ABERTAS_A_TODOS | SO_DELE:
            continue
        r = cheio.request(m, p.replace("{empresa}", cheio.emp).replace("{i}", "x").replace("{email}", "leo@empresa.com.br"), json={})
        assert r.status_code == 403, (m, p, r.status_code)
        n += 1
    assert n >= 25
    assert cheio.put("/api/avisos", json={"ligado": False}).status_code == 200
    assert cheio.get("/api/historico").status_code == 403 and cheio.get("/api/integracao").status_code == 403 and cheio.get("/api/historico.csv").status_code == 403
    assert cheio.delete("/api/conta").status_code in (403, 409)


def test_quem_ve_uma_empresa_nao_chega_na_outra(cheio, monkeypatch):
    cheio.cfg.planos["teste"] = Plano("Teste", 0, 50, 30, cnpjs=5, pessoas=9)
    cheio.v.indice.guardar([registro(9, "11444777000161")])
    outra = cheio.post("/api/empresas", json={"cnpj": "11444777000161"}).json()["id"]
    time.sleep(0.3)
    c = cheio.get(f"/api/empresas/{cheio.emp}/contratos").json()["contratos"][0]["id"]
    papel = cheio.post(f"/api/empresas/{cheio.emp}/papeis", json={"tipo": "fgts", "validade": "2099-01-30"}).json()["id"]
    banco, g = cheio.app_.state.banco, cheio.app_.state.gestao
    with banco.abre() as b:
        dono = b.execute("select id from usuarios where email='ana@empresa.com.br'").fetchone()["id"]
    com, sem = banco.nova(dono, "Da primeira"), banco.nova(dono, "De nenhuma")
    with banco.abre() as b:
        b.execute("update analises set estado='pronta', endereco='https://pncp.gov.br/app/editais/00394460000141/2026/1'")
        b.execute("insert into mesa(analise,empresa) values(?,?)", (com, cheio.emp))
    g.avisar(dono, "mudou:1", "urgente", "Segredo da primeira", "", "/", empresa=cheio.emp)
    equipe(cheio, monkeypatch, "leo@empresa.com.br", papel="edita", empresas=[outra])
    assert [e["id"] for e in cheio.get("/api/empresas").json()] == [outra]
    troca = {"{empresa}": cheio.emp, "{token}": "x"}
    n = 0
    for m, p in rotas(cheio.app_, {"GET", "POST", "PUT", "DELETE"}):
        if "{empresa}" in p:
            assert cheio.request(m, p.replace("{empresa}", troca["{empresa}"]), json={}).status_code in (404, 403), (m, p)
            n += 1
        for i in (com, sem, c, papel):
            if "{i}" in p and "chaves" not in p:
                assert cheio.request(m, p.replace("{i}", i), json={}, params={"nome": "x", "p": 1}).status_code == 404, (m, p)
    assert n >= 18
    assert cheio.get("/api/analises").json() == []
    assert cheio.get(f"/api/empresas/{outra}/licitacoes").json()["licitacoes"] == []
    assert cheio.get(f"/api/painel/{outra}").json()["novidades"] == []
    assert cheio.get("/api/historico", params={"link": f"/contratos/{c}"}).json()["itens"] == []
    assert cheio.post("/api/empresas", json={"cnpj": "11.222.333/0001-81"}).status_code == 403
    assert cheio.post("/api/analises").status_code == 400
    assert cheio.post("/api/lote", json={"texto": "00394460000141/2026/1"}).status_code == 404
    agenda = cheio.post("/api/agenda").json()["url"].split("teste")[1]
    assert "FGTS" not in cheio.get(agenda).text
    entrar(cheio)
    dele = cheio.post("/api/agenda").json()["url"].split("teste")[1]
    assert "BEGIN:VCALENDAR" in cheio.get(dele).text
    # tirada da equipe, a pessoa perde também a agenda
    cheio.delete("/api/equipe/leo@empresa.com.br")
    assert "SUMMARY" not in cheio.get(agenda).text


def test_quem_administra_nao_vira_dono(cheio, monkeypatch):
    equipe(cheio, monkeypatch, "adm@empresa.com.br", papel="admin")
    assert cheio.get("/api/historico").status_code == 200 and cheio.get("/api/integracao").status_code == 200
    assert cheio.post("/api/equipe", json={"email": "x@empresa.com.br", "papel": "admin"}).status_code == 403
    assert cheio.post("/api/equipe", json={"email": "x@empresa.com.br", "papel": "ve"}).status_code == 200
    assert cheio.put("/api/equipe/adm@empresa.com.br", json={"papel": "edita"}).status_code == 409
    assert cheio.put("/api/equipe/x@empresa.com.br", json={"papel": "admin"}).status_code == 403
    assert cheio.put("/api/equipe/x@empresa.com.br", json={"papel": "edita"}).status_code == 200
    assert cheio.put("/api/equipe/x@empresa.com.br", json={"papel": "rei"}).status_code == 400
    assert cheio.delete("/api/conta").status_code == 409


# --- histórico
def test_historico_diz_quem_mudou_e_de_quanto_para_quanto(cheio, monkeypatch):
    c = cheio.get(f"/api/empresas/{cheio.emp}/contratos").json()["contratos"][0]["id"]
    equipe(cheio, monkeypatch, "leo@empresa.com.br")
    cheio.put(f"/api/contratos/{c}", json={"fim": "2029-05-01", "responsavel": "Ana"})
    cheio.put(f"/api/contratos/{c}", json={"fim": "2029-05-01", "responsavel": "Ana"})  # nada mudou: não anota
    cheio.put(f"/api/contratos/{c}", json={"fim": "2030-05-01"})
    ls = cheio.get("/api/historico", params={"link": f"/contratos/{c}"}).json()["itens"]
    assert len(ls) == 2 and ls[0]["quem"] == "leo@empresa.com.br" and "01/05/2029 → 01/05/2030" in ls[0]["fez"]
    entrar(cheio)
    tudo = cheio.get("/api/historico").json()["itens"]
    assert [x["fez"] for x in tudo][2:4] == ["entrou na equipe", "convidou leo@empresa.com.br (edita, todas as empresas)"]
    linhas = list(csv.DictReader(io.StringIO(cheio.get("/api/historico.csv").text.lstrip("\ufeff"))))
    assert len(linhas) == len(tudo) and linhas[0]["quem"] == "leo@empresa.com.br"


SEM_HISTORICO = {"/api/repactuacao/{tipo}", "/api/empresas/{empresa}/atualizar", "/api/licitacoes/{i}/conferir", "/api/empresas/{empresa}/certidao", "/api/empresas/{empresa}/atestado", "/api/empresas/{empresa}/contrato-arquivo", "/api/analises", "/api/analises/{i}/arquivos"}


def test_toda_rota_que_muda_dado_anota():
    """Rota nova que muda dado precisa anotar, ou entrar na lista das que não mudam."""
    import inspect

    from papero_licita.web import app, empresa
    fonte = inspect.getsource(empresa.ligar) + inspect.getsource(app.criar_app)
    faltam = []
    for bloco in fonte.split("    @app.")[1:]:
        if bloco.startswith(("post(", "put(", "delete(")):
            rota = bloco.split('"')[1]
            if rota not in ABERTAS_A_TODOS | SO_DELE | SEM_HISTORICO and not rota.startswith("/api/v1") and "fez(u" not in bloco and "anotar(" not in bloco:
                faltam.append(rota)
    assert faltam == []


# --- quem cuida de cada prazo
def test_prazo_vai_para_quem_cuida_dele(cheio, monkeypatch):
    equipe(cheio, monkeypatch, "leo@empresa.com.br")
    entrar(cheio)
    dono = cheio.get("/api/eu").json()["usuario"]["email"]
    cheio.post(f"/api/empresas/{cheio.emp}/papeis", json={"tipo": "fgts", "validade": "2020-01-30"})
    papel = lambda: next(i for i in cheio.get(f"/api/painel/{cheio.emp}").json()["agenda"] if i["tipo"] == "papel")
    assert papel()["responsavel"] == ""
    assert cheio.put("/api/cuida", json={"documentos": "leo@empresa.com.br"}).status_code == 200
    assert papel()["responsavel"] == "leo@empresa.com.br"
    u = f"/api/empresas/{cheio.emp}/atribuir"
    assert cheio.put(u, json={"item": papel()["item"], "email": dono}).json() == {"responsavel": dono}
    assert cheio.put(u, json={"item": papel()["item"], "email": ""}).json() == {"responsavel": "leo@empresa.com.br"}
    assert cheio.put(u, json={"item": papel()["item"], "email": "fora@x.com"}).status_code == 400
    assert cheio.put(u, json={"item": "papel:nao-existe", "email": dono}).status_code == 404
    assert cheio.put("/api/cuida", json={"documentos": "fora@x.com"}).status_code == 400

    # o e-mail da certidão vai só para Leo; se Leo desliga os e-mails, volta a ir para quem sobrou
    v, foi = cheio.app_.state.vigia, []
    monkeypatch.setattr(correio, "enviar_avisos", lambda cfg, email, ls: foi.append((email, [a["chave"] for a in ls])))
    monkeypatch.setattr("papero_licita.web.empresa.datetime", type("D", (), {"now": staticmethod(lambda tz=None: __import__("datetime").datetime(2026, 12, 28, 9, tzinfo=tz)), "fromtimestamp": staticmethod(__import__("datetime").datetime.fromtimestamp)}))

    def manda(chave):
        foi.clear()
        with v.banco.abre() as b:
            b.execute("update avisos set enviado=1")
            b.execute("update usuarios set resumo_em=0")
            conta = b.execute("select id from usuarios where email=?", (dono,)).fetchone()["id"]
        v.g.avisar(conta, chave, "urgente", "FGTS venceu", "", "/documentos", empresa=cheio.emp, para="leo@empresa.com.br")
        v._emails()
        return [e for e, _ in foi]

    assert manda("p1") == ["leo@empresa.com.br"]
    with v.banco.abre() as b:
        b.execute("update usuarios set avisos=0 where email='leo@empresa.com.br'")
    assert manda("p2") == [dono]


# --- integração
def test_chave_le_e_so_manda_se_puder(cheio, monkeypatch):
    cheio.cfg.planos["teste"] = Plano("Teste", 0, 50, 30, api=True)
    monkeypatch.setattr(cheio.app_.state.fila, "por", lambda i: None)
    le = cheio.post("/api/integracao/chaves", json={"nome": "Power BI"}).json()["chave"]
    manda = cheio.post("/api/integracao/chaves", json={"nome": "ERP", "escreve": True}).json()["chave"]
    assert le not in cheio.get("/api/integracao").text
    with cheio.app_.state.banco.abre() as b:
        assert le not in json.dumps([list(r) for r in b.execute("select * from chaves")])
    cheio.put(f"/api/empresas/{cheio.emp}/radar", json={"palavras": ["limpeza"]})
    assert cheio.get("/api/v1/empresas").status_code == 401  # o cookie não vale aqui
    cheio.cookies.clear()
    com = lambda k: {"Authorization": "Bearer " + k, "X-Papero": ""}
    assert cheio.get("/api/v1/empresas", headers=com(le)).json()["itens"][0]["id"] == cheio.emp
    base = f"/api/v1/empresas/{cheio.emp}/"
    for r in ("contratos", "licitacoes", "abertas", "prazos", "documentos"):
        j, p = cheio.get(base + r, headers=com(le)), cheio.get(base + r + "?formato=csv", headers=com(le))
        assert j.status_code == p.status_code == 200
        assert len(list(csv.reader(io.StringIO(p.text)))) == j.json()["total"] + 1, r
    c = cheio.get(base + "contratos", headers=com(le)).json()["itens"][0]
    assert c["situacao"] and c["fim"] and c["aditivos_conferidos"] is True and c["pncp"].startswith("https://pncp")
    corpo = {"empresa": cheio.emp, "enderecos": ["https://pncp.gov.br/app/editais/00394460000141/2026/1"]}
    assert cheio.post("/api/v1/licitacoes", json=corpo, headers=com(le)).status_code == 403
    assert cheio.post("/api/v1/licitacoes", json=corpo, headers=com(manda)).json()["novas"] == 1
    assert cheio.get("/api/empresas", headers=com(le)).status_code == 401  # a chave não abre o resto do site
    entrar(cheio)
    assert cheio.get("/api/historico").json()["itens"][0]["quem"] == "chave ERP"
    i = cheio.get("/api/integracao").json()["chaves"][0]["id"]
    entrar(cheio, "bia@outra.com.br")
    assert cheio.delete(f"/api/integracao/chaves/{i}").status_code == 404
    entrar(cheio)
    assert cheio.delete(f"/api/integracao/chaves/{i}").status_code == 200
    assert cheio.get("/api/v1/empresas", headers=com(le)).status_code == 401
    cheio.cfg.planos["teste"] = Plano("Teste", 0, 50, 30, api=False)
    assert cheio.get("/api/v1/empresas", headers=com(manda)).status_code == 402
    assert cheio.post("/api/integracao/chaves", json={"nome": "x"}).status_code == 402


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.8", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1", "fd00::1", "::ffff:127.0.0.1", "2002:7f00:1::"])
def test_webhook_nao_alcanca_a_rede_de_dentro(monkeypatch, ip):
    monkeypatch.setattr(integra.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 443)), (0, 0, 0, "", (ip, 443))])
    with pytest.raises(integra.EnvioFalhou):
        integra.ip_publico("bonito.exemplo.com")


def test_webhook_url():
    assert integra.url_valida("https://hooks.exemplo.com/a?b=1")
    for u in ("http://exemplo.com", "https://exemplo.com:8443/", "https://a@exemplo.com", "https://localhost/", "ftp://x.com", "https://x.com/\r\nHost: y", "https://"):
        assert integra.url_valida(u) is None, u


def test_webhook_entrega_em_ordem_assina_e_repete_do_erro(cheio, monkeypatch):
    cheio.cfg.planos["teste"] = Plano("Teste", 0, 50, 30, api=True)
    foi, ruim = [], []

    def enviar(url, segredo, dados):
        if ruim:
            raise integra.EnvioFalhou("respondeu 500")
        foi.append(dados["titulo"])

    monkeypatch.setattr(integra, "enviar", enviar)
    assert cheio.put("/api/integracao/webhook", json={"url": "http://x.com"}).status_code == 400
    ruim.append(1)
    assert cheio.put("/api/integracao/webhook", json={"url": "https://x.com/a"}).status_code == 422
    assert cheio.get("/api/integracao").json()["gancho"] is None
    ruim.clear()
    s = cheio.put("/api/integracao/webhook", json={"url": "https://x.com/a"}).json()["segredo"]
    assert s.startswith("whs_") and s not in cheio.get("/api/integracao").text
    g, I = cheio.app_.state.gestao, cheio.v.integra
    with cheio.app_.state.banco.abre() as b:
        conta = b.execute("select conta from empresas").fetchone()[0]
    g.avisar(conta, "mudou:a", "urgente", "um", "", "/a/1")
    g.avisar(conta, "termo:b", "atento", "dois", "", "/a/2")
    ruim.append(1)
    I.entregar("https://site")
    assert cheio.get("/api/integracao").json()["gancho"]["erro"] == "respondeu 500"
    ruim.clear()
    I.entregar("https://site")
    I.entregar("https://site")
    assert foi == ["Teste do Papero Licita", "um", "dois"] and cheio.get("/api/integracao").json()["gancho"]["erro"] == ""
    corpo = b'{"a":1}'
    from papero_licita.web.app import assinatura_confere
    assert assinatura_confere("seg", integra.assinar("seg", corpo, int(time.time())), corpo) and not assinatura_confere("outro", integra.assinar("seg", corpo, int(time.time())), corpo)


def test_planilha_nao_vira_formula():
    assert integra.planilha([{"a": "=1+1", "b": -5.2, "c": ["x", "y"], "d": None}], ["a", "b", "c", "d"]).splitlines()[1] == "'=1+1,-5.2,x; y,"


def test_troca_palavra_rara():
    from papero_licita.assunto import trocas

    muitos = ["Serviço de transporte escolar"] * 12
    assert trocas(muitos, ["transportadora"]) == {"transportadora": [("transporte", 12)]}
    assert trocas([*muitos, "Contratação de transportadora"], ["transportadora"]) == {"transportadora": [("transporte", 12)]}
    assert trocas([*muitos, *["Serviço de transporte escolar"] * 30, "Serviços de transpor"], ["transportadora"]) == {"transportadora": [("transporte", 42)]}
    # palavra em uso comum não ganha sugestão, nem aviso de que ninguém a usa
    assert trocas([*muitos, *["Contratação de transportadora"] * 2], ["transportadora"]) == {}
