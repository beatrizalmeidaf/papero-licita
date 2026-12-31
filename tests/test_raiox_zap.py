"""O CNPJ na página inicial, o sinal da licitação, o pedido de contato e os avisos no WhatsApp."""
import hashlib
import hmac
import json
import re
import time
from datetime import date, datetime
from decimal import Decimal

import pytest
from test_empresa import painel, registro  # noqa: F401
from test_web import entrar, site  # noqa: F401

from papero_licita import gestao as G
from papero_licita import cadastro
from papero_licita import raiox as X
from papero_licita import reajuste as R
from papero_licita.web import correio, empresa, zap
from papero_licita.web.config import Config

HOJE = date(2026, 12, 28)
UM = {f"{a}-{m:02}": Decimal(1) for a in (2024, 2025, 2026) for m in range(1, 13)}  # 1% todo mês
ANO = float(((Decimal("1.01") ** 12 - 1) * 100).quantize(Decimal("0.0001")))


def c(n=1, assinatura="2025-11-10", inicio="2025-11-10", fim="2027-11-10", valor=240000.0, **k):
    return {"controle": f"c{n}", "cnpj": "1" * 14, "orgao": "PREFEITURA X", "objeto": "Manutenção de elevadores", "tipo": "Contrato (termo inicial)", "assinatura": assinatura, "inicio": inicio, "fim": fim, "valor": valor, "receita": 0, **k}


def termo(assinado, texto="", **k):
    return {"tipoTermoContratoNome": "Termo Aditivo", "dataAssinatura": assinado, "objetoTermoContrato": texto, **k}


def test_estimativa_divide_pelos_meses_da_vigencia():
    r = X.resumir([c()], {"c1": []}, UM, HOJE)
    x = r["contratos"][0]
    assert x["fez_ano"] == "2026-11-10" and {k: x["estimativa"][k] for k in ("percentual", "mes", "atrasado")} == {"percentual": ANO, "mes": round(round(240000 * ANO / 100, 2) / 24, 2), "atrasado": round(round(240000 * ANO / 100, 2) / 24, 2)}
    assert r["fizeram_ano"] == 1 and r["por_mes"] == x["estimativa"]["mes"]


def test_dois_aniversarios_contam_como_no_oficio():
    """A estimativa e a conta que abre a partir dela têm de dar o mesmo número: os dois anos, até o último aniversário."""
    r = X.resumir([c(assinatura="2024-10-01", inicio="2024-10-01", fim="2027-10-01")], {"c1": []}, UM, HOJE)
    x = r["contratos"][0]
    assert x["fez_ano"] == "2026-10-01" and x["estimativa"]["percentual"] == R.conta(UM, date(2024, 10, 1), 1, HOJE)["percentual"] > 2 * ANO
    r = X.resumir([c(assinatura="2024-10-01", inicio="2024-10-01", fim="2027-10-01")], {"c1": [termo("2025-10-20", "Reajuste pelo IPCA")]}, UM, HOJE)
    assert r["contratos"][0]["estimativa"]["percentual"] == ANO


def test_sem_aditivo_lido_nao_afirma_nada():
    r = X.resumir([c()], {"c1": None}, UM, HOJE)
    assert r["fizeram_ano"] == 0 and r["por_mes"] == 0 and r["por_conferir"] == 1 and r["contratos"][0]["estimativa"] is None


def test_mao_de_obra_dedicada_nao_recebe_conta_por_indice():
    x = X.resumir([c(objeto="Serviços contínuos de limpeza e conservação predial")], {"c1": []}, UM, HOJE)
    assert x["fizeram_ano"] == 1 and x["por_mes"] == 0 and x["contratos"][0]["mao"]
    for o, sim in (("Vigilância armada", 1), ("Kit de vigilância sanitária", 0), ("Aquisição conforme Portaria nº 5", 0), ("Material de limpeza", 0), ("Manutenção de elevadores", 0), ("Portaria e recepção", 1)):
        assert X.mao_de_obra({"objeto": o}) == bool(sim), o


def test_reajuste_publicado_ou_rescisao_tiram_da_conta():
    assert X.resumir([c()], {"c1": [termo("2026-11-20", "Reajuste pelo IPCA")]}, UM, HOJE)["fizeram_ano"] == 0
    assert X.resumir([c()], {"c1": [termo("2026-11-20", tipoTermoContratoNome="Termo de Rescisão")]}, UM, HOJE)["em_vigor"] == 0


def test_indice_que_falta_ou_caiu_nao_vira_numero():
    assert X.resumir([c(assinatura="2025-12-20")], {"c1": []}, {k: v for k, v in UM.items() if k != "2026-06"}, HOJE)["contratos"][0]["estimativa"] is None
    previa = X.resumir([c(assinatura="2025-12-20")], {"c1": []}, {k: v for k, v in UM.items() if k != "2026-12"}, HOJE)["contratos"][0]["estimativa"]
    assert previa["percentual"] == 11.5668  # onze meses de 1%: o último ainda não saiu
    assert X.resumir([c()], {"c1": []}, {k: Decimal(-1) for k in UM}, HOJE)["por_mes"] == 0


def test_vigor_ignora_empenho_receita_e_vencido():
    cs = [c(1), c(2, tipo="Empenho"), c(3, receita=1), c(4, fim="2026-12-01")]
    assert [x["controle"] for x in X.em_vigor(cs, HOJE)] == ["c1"]


def test_mesma_compra_publicada_varias_vezes_conta_uma():
    rep = {"cnpj": "1" * 14, "orgao_cnpj": "2", "compra": "x-1-1/2025"}
    r = X.em_vigor([c(1, **rep), c(2, **rep), c(3, **{**rep, "compra": "x-1-2/2025"}), c(4, **rep, assinatura="2025-11-11")], HOJE)
    assert [(x["controle"], x["vezes"]) for x in r] == [("c1", 2), ("c3", 1), ("c4", 1)]


# --- na página, sem conta
def test_raiox_sem_conta(painel, monkeypatch):  # noqa: F811
    painel.cookies.clear()
    monkeypatch.setattr(empresa, "hoje", lambda: HOJE)
    r = painel.get("/api/raiox/11222333000181")
    assert r.status_code == 200 and r.json()["em_vigor"] == 2 and "ALFA" not in r.text
    assert painel.get("/api/raiox/11222333000180").status_code == 400
    assert [painel.get("/api/raiox/11222333000181").status_code for _ in range(31)][-1] == 429


def test_contrato_achado_pelo_cnpj_abre_e_calcula_sem_conta(painel, monkeypatch):  # noqa: F811
    painel.cookies.clear()
    monkeypatch.setattr(empresa, "hoje", lambda: HOJE)
    monkeypatch.setattr(empresa.reajuste, "serie", lambda k, p: UM)
    k = painel.get("/api/raiox/11222333000181").json()["contratos"][0]["controle"]
    x = painel.get("/api/raiox/11222333000181/contrato", params={"controle": k}).json()
    assert x["aditivos"] == 0 and x["fornecedor"] == "ALFA LTDA"
    r = painel.get("/api/raiox/11222333000181/reajuste", params={"controle": k, "indice": "IPCA", "de": "2025-12-01", "valor": "1000"}).json()
    assert r["anos"] == 1 and r["novo"] == round(1000 + r["diferenca"], 2) > 1000
    r = painel.get("/api/raiox/11222333000181/reajuste", params={"controle": k, "indice": "IPCA", "de": "2025-10-01", "valor": "1200", "meses": "12"}).json()
    assert r["meses"] == 12 and r["desde"] >= "2026-10-01" and r["atrasado"] == round(r["mes"] * r["meses_atraso"], 2)
    assert painel.get("/api/raiox/11222333000181/reajuste", params={"controle": k, "indice": "IPCA", "meses": "0"}).status_code == 400
    assert painel.get("/api/raiox/11222333000181/reajuste", params={"controle": k}).json()["motivo"] == "indice"
    # contrato de outra empresa, ou CNPJ errado, não abre
    for n, q in (("11222333000181", "outro"), ("11444777000161", k), ("11222333000180", k)):
        assert painel.get(f"/api/raiox/{n}/reajuste", params={"controle": q}).status_code == 404
        assert painel.get(f"/api/raiox/{n}/contrato", params={"controle": q}).status_code == 404


def test_cadastro_publico_so_traz_a_empresa(painel, monkeypatch):  # noqa: F811
    d = {"razao_social": "ALFA LTDA", "municipio": "SAO JOSE DO RIO PRETO", "uf": "SP", "descricao_tipo_de_logradouro": "RUA", "logradouro": "DAS FLORES", "numero": "10", "bairro": "CENTRO", "cep": 1001000, "qsa": [{"nome_socio": "FULANO"}], "ddd_telefone_1": "1199", "email": "x@y"}
    assert cadastro.arrumar(d) == {"razao": "ALFA LTDA", "cidade": "Sao Jose do Rio Preto", "uf": "SP", "endereco": "Rua das Flores, 10, Centro, CEP 01001-000", "atividades": []}
    monkeypatch.setattr(cadastro, "buscar", lambda n: cadastro.arrumar(d))
    u = f"/api/empresas/{painel.emp}/cadastro"
    assert painel.get(u).json()["cidade"] == "Sao Jose do Rio Preto"
    png = "data:image/png;base64,iVBORw0KGgoAAAA="
    assert painel.put(u, json={"assina": "Ana", "cidade": "Goiânia", "logo": png}).status_code == 200
    assert painel.get(u).json()["assina"] == "Ana" and painel.get("/api/empresas").json() is not None
    for ruim in ("data:image/svg+xml;base64,PHN2Zz4=", "https://x.y/logo.png", png + "\"><script>"):
        assert painel.put(u, json={"logo": ruim}).status_code == 400


def test_cadastro_fora_do_ar_nao_derruba(monkeypatch):
    def cai(*a, **k):
        raise cadastro.requests.ConnectionError

    monkeypatch.setattr(cadastro.requests, "get", cai)
    assert cadastro.buscar("11222333000181") is None


def test_pedido_de_contato(site, monkeypatch):  # noqa: F811
    foi = []
    monkeypatch.setattr(correio, "_enviar", lambda cfg, email, m, resumo: foi.append((email, m, resumo)))
    d = {"nome": "Ana\nBcc: x@y.z", "contato": "(62) 99999-0000", "cnpj": "", "recado": "oi"}
    assert site.post("/api/interesse", json=d).status_code == 404 and not site.get("/api/eu").json()["fale"]
    site.cfg.contato = "vendas@licita.teste"
    assert site.post("/api/interesse", json=d).status_code == 200
    email, m, resumo = foi[0]
    assert email == "vendas@licita.teste" and m["Bcc"] is None and "99999" not in resumo
    assert site.post("/api/interesse", json={**d, "contato": "123"}).status_code == 400


# --- o sinal
def lic(**k):
    return {"estado": "pronta", "sessao": "2027-01-10", "limite_pedido": "2027-01-06", "tipos": ["fgts", "atestado"], "resumo": {"documentos": 9, "divergencias": 0, "pontos": []}, "cruzado": {"fgts": {"situacao": "ok", "direto": True}}, **k}


CONTA = {"tipo": "quantidade", "pede": 28500, "unidade": "m²", "tem": 18000, "situacao": "falta"}


def test_sinal_do_vermelho_ao_verde():
    s = G.sinal(lic(), [CONTA], 3, 2, HOJE)
    assert s["cor"] == "vermelho" and s["motivos"][0]["texto"].startswith("Faltam 10.500 m²") and s["motivos"][0]["grave"]
    assert G.sinal(lic(), [], 3, 2, HOJE)["cor"] == "verde"
    s = G.sinal(lic(cruzado={"fgts": {"situacao": "vence_antes", "direto": True}}), [], 3, 2, HOJE)
    assert s["cor"] == "amarelo" and "1 ponto a resolver antes de decidir" in s["titulo"]
    assert G.sinal(lic(cruzado={"fgts": {"situacao": "vence_antes", "direto": True}}, sessao="2026-12-30"), [], 3, 2, HOJE)["cor"] == "vermelho"
    assert G.sinal(lic(), None, 0, 0, HOJE)["cor"] == "cinza"
    assert G.sinal(lic(sessao="2026-12-01"), [CONTA], 3, 2, HOJE) is None


def test_sinal_separa_o_que_impede_do_que_so_pede_leitura():
    s = G.sinal(lic(resumo={"documentos": 9, "divergencias": 1, "pontos": ["visita"]}), [CONTA, {**CONTA, "situacao": "sem_dado"}], 3, 2, HOJE)
    assert [m["nivel"] for m in s["motivos"]] == ["impede", "resolver", "resolver", "atento"]
    assert "não localizada nos atestados cadastrados" in s["motivos"][1]["texto"]


def test_sinal_avisa_quando_so_a_soma_alcanca():
    c = {**CONTA, "tem": 30000, "maior": 18000, "situacao": "alcanca"}
    assert "somatório não foi localizada" in G.sinal(lic(), [c], 3, 2, HOJE, cruz={"soma": None})["motivos"][0]["texto"]
    assert G.sinal(lic(), [c], 3, 2, HOJE, cruz={"soma": {"pode": True}})["motivos"][0]["texto"].endswith("confira se o serviço é o mesmo")
    s = G.sinal(lic(), [{**c, "maior": 29000}], 3, 2, HOJE, cruz={"soma": None})  # o número chega, mas a unidade não diz o serviço
    assert s["cor"] == "amarelo" and [m["nivel"] for m in s["motivos"]] == ["atento"]
    assert "em um único atestado" in G.sinal(lic(), [CONTA], 3, 2, HOJE, cruz={"soma": {"pode": False}})["motivos"][0]["texto"]
    assert "CAT" in G.sinal(lic(), [], 3, 2, HOJE, cruz={"sem_registro": True})["motivos"][0]["texto"]


def test_sinal_verde_exige_ter_o_que_comparar():
    assert G.sinal(lic(cruzado={}), None, 0, 2, HOJE)["cor"] == "amarelo"
    assert G.sinal(lic(), None, 3, 0, HOJE)["cor"] == "amarelo"  # pede atestado e não há nenhum
    assert G.sinal(lic(resumo={"documentos": 0}), [], 3, 2, HOJE)["cor"] == "amarelo"


def test_sinal_nunca_diz_que_esta_habilitada():
    for x in (lic(), lic(resumo={"documentos": 1, "divergencias": 2, "pontos": ["visita"]})):
        assert not re.search(r"\bapt[ao]|habilitada|atende", json.dumps(G.sinal(x, [CONTA], 3, 2, HOJE), ensure_ascii=False))


# --- WhatsApp
@pytest.fixture
def zapeado(painel, monkeypatch):  # noqa: F811
    cf = painel.cfg
    cf.zap_token, cf.zap_id, cf.zap_numero, cf.zap_segredo, cf.zap_verifica = "t", "1", "556230000000", "s3", "palavra"
    painel.mandou = []
    monkeypatch.setattr(zap, "_manda", lambda cfg, corpo: painel.mandou.append(corpo))
    return painel


def chega(s, texto, de="556299990000", segredo="s3"):
    corpo = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"from": de, "type": "text", "text": {"body": texto}}]}}]}]}).encode()
    return s.post("/api/zap/webhook", content=corpo, headers={"X-Papero": "", "X-Hub-Signature-256": "sha256=" + hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()}).status_code


def liga(s, de="556299990000"):
    url = s.post("/api/zap").json()["url"]
    assert url.startswith("https://wa.me/556230000000?text=")
    codigo = re.search(r"\d{8}$", url)[0]
    assert chega(s, "Quero receber. Código " + codigo, de) == 200
    return codigo


def test_zap_liga_so_com_o_codigo_e_sai(zapeado):
    assert zapeado.get("/api/equipe").json()["zap"] == ""
    assert chega(zapeado, "código 12345678") == 200 and "venceu" in zapeado.mandou[-1]["text"]["body"]
    codigo = liga(zapeado)
    assert zapeado.get("/api/equipe").json()["zap"] == "0000"
    assert chega(zapeado, codigo, "556288887777") == 200 and zapeado.get("/api/equipe").json()["zap"] == "0000"  # vale uma vez
    chega(zapeado, "quero sair mais cedo hoje")
    assert zapeado.get("/api/equipe").json()["zap"] == "0000"
    chega(zapeado, "Sair.")
    assert zapeado.get("/api/equipe").json()["zap"] == ""


def test_webhook_do_zap_recusa_quem_nao_assina(zapeado):
    assert chega(zapeado, "sair", segredo="outro") == 403
    q = {"hub.mode": "subscribe", "hub.verify_token": "palavra", "hub.challenge": "42"}
    assert zapeado.get("/api/zap/webhook", params=q).text == "42"
    assert zapeado.get("/api/zap/webhook", params={**q, "hub.verify_token": "x"}).status_code == 403
    zapeado.cfg.zap_token = ""
    assert chega(zapeado, "sair") == 403 and zapeado.post("/api/zap").status_code == 404


def test_resumo_vai_na_segunda_uma_vez(zapeado, monkeypatch):
    liga(zapeado)
    v = zapeado.app_.state.vigia
    agora = [datetime(2027, 1, 4, 8, 5, tzinfo=empresa.BRASILIA)]  # segunda-feira

    class Relogio(datetime):
        @classmethod
        def now(cls, tz=None):
            return agora[0]

    monkeypatch.setattr(empresa, "datetime", Relogio)
    monkeypatch.setattr(empresa.time, "time", lambda: agora[0].timestamp())
    zapeado.mandou.clear()
    v._zaps()
    v._zaps()
    assert len(zapeado.mandou) == 1
    m = zapeado.mandou[0]["template"]
    corpo = [p["text"] for p in m["components"][0]["parameters"]]
    assert corpo[0] == "ALFA LTDA" and len(corpo) == 3 and not any("\n" in t or "  " in t for t in corpo)
    assert m["components"][1]["parameters"][0]["text"].startswith("contratos/")
    agora[0] = datetime(2027, 1, 5, 8, 5, tzinfo=empresa.BRASILIA)
    v._zaps()
    assert len(zapeado.mandou) == 1


def test_prazo_perto_vai_uma_vez_e_so_para_quem_cuida(zapeado, monkeypatch):
    liga(zapeado)
    v, eu = zapeado.app_.state.vigia, zapeado.get("/api/eu").json()["usuario"]["email"]

    class Relogio(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 5, 9, 0, tzinfo=empresa.BRASILIA)

    monkeypatch.setattr(empresa, "datetime", Relogio)
    i = lambda n, **k: {"tipo": "pedido", "chave": f"pedido:{n}", "dias": 2, "perto": True, "para": "", "empresa": "ALFA", "titulo": f"ALFA: Último dia para impugnar {n}", "link": "/a/1", **k}
    itens = [i(1), i(2, dias=1), i(3, para="outra@x.y"), i(4, perto=False), i(5, tipo="reajuste"), i(6, para=eu)]
    monkeypatch.setattr(zapeado.app_.state.gestao, "itens", lambda *a: itens)
    zapeado.mandou.clear()
    v._zaps_de_prazo()
    v._zaps_de_prazo()
    assert len(zapeado.mandou) == 1
    m = zapeado.mandou[0]["template"]
    assert m["name"] == "aviso_prazo" and [p["text"] for p in m["components"][0]["parameters"]] == ["ALFA", "Último dia para impugnar 2. É amanhã.", "mais 2 prazos"]
    itens.append(i(7))
    v._zaps_de_prazo()
    assert len(zapeado.mandou) == 2 and zapeado.mandou[1]["template"]["components"][1]["parameters"][0]["text"] == "a/1"


def test_sinal_diz_o_que_fazer_e_a_regra_de_soma():
    x = lic(cruzado={"fgts": {"situacao": "vencido", "direto": True}}, limite_pedido="2026-12-29", resumo={"documentos": 9, "divergencias": 1})
    s = G.sinal(x, [CONTA], 3, 2, HOJE, cruz={"soma": {"pode": False}})
    assert s["soma"] == "nao" and {m["acao"] for m in s["motivos"]} == {"atestado", "certidao", "esclarecer"}
    assert next(m for m in s["motivos"] if m["acao"] == "certidao")["docs"] == [{"tipo": "fgts", "nome": "fgts"}]
    assert G.sinal(x, [CONTA], 3, 2, HOJE)["soma"] == "sem" and G.sinal(lic(), [], 3, 2, HOJE)["soma"] is None
    # passado o prazo, não oferece mais o pedido
    assert not [m for m in G.sinal({**x, "limite_pedido": "2026-12-20"}, [], 3, 2, HOJE)["motivos"] if m["acao"] == "esclarecer"]


def test_dois_dias_antes_cai_na_sexta():
    sexta = date(2027, 1, 8)
    assert G.perto(date(2027, 1, 11), sexta) and G.perto(date(2027, 1, 12), sexta) and not G.perto(date(2027, 1, 13), sexta)
    assert not G.perto(date(2027, 1, 7), sexta)
    x = {"id": "a", "nome": "Pregão", "decisao": "vamos", "limite_pedido": "2027-01-11", "resumo": {}, "sessao": "2027-01-14", "tipos": []}
    p = next(i for i in G.agenda([], [], [x], sexta) if i["tipo"] == "pedido")
    assert p["perto"] and p["nivel"] == "urgente" and "impugnar" in p["titulo"] and p["faixa"] == 2
    assert not [i for i in G.agenda([], [], [{**x, "decisao": ""}], sexta) if i["tipo"] == "pedido"]


def test_reequilibrio_nao_conta_como_reajuste():
    q = termo("2026-09-03", "Reequilíbrio econômico-financeiro", qualificacaoReajuste=True)
    x = X.resumir([c()], {"c1": [q]}, UM, HOJE)["contratos"][0]
    assert x["fez_ano"] == "2026-11-10" and x["reequilibrio"] == "2026-09-03" and x["estimativa"] is None
    x = X.resumir([c()], {"c1": [termo("2026-11-20", "Reajuste e reequilíbrio pelo IPCA")]}, UM, HOJE)["contratos"][0]
    assert x["fez_ano"] is None and x["reequilibrio"] is None


def test_atrasado_conta_mes_inteiro_e_para_no_fim():
    p = lambda hoje, fim=None: R.parcelas(1200.0, 12, date(2026, 1, 31), hoje, fim)
    assert p(date(2026, 2, 27))["meses_atraso"] == 0 and p(date(2026, 2, 28))["meses_atraso"] == 1
    assert p(date(2026, 7, 31)) == {"mes": 100.0, "restam": None, "ate_fim": None, "fim": None, "desde": "2026-01-31", "meses_atraso": 6, "atrasado": 600.0}
    assert p(date(2027, 7, 31), date(2026, 4, 29))["meses_atraso"] == 3


def test_reajuste_so_alcanca_o_que_falta_executar():
    # 36 meses, ano feito no 24º: o ganho é o de doze meses, e não o do contrato inteiro
    meses = {f"{a}-{m:02}": Decimal("0.5") for a in range(2024, 2027) for m in range(1, 13)}
    r = R.conta(meses, date(2024, 9, 10), 3_600_000, HOJE, date(2027, 9, 9))
    p = R.parcelas(r["diferenca"], 36, date(2026, 9, 10), HOJE, date(2027, 9, 9))
    assert p["restam"] == 12 and p["ate_fim"] == round(p["mes"] * 12, 2) and abs(p["ate_fim"] - r["diferenca"] / 3) < 0.1
    assert p["meses_atraso"] == 3 and p["atrasado"] == round(p["mes"] * 3, 2)


def test_painel_e_oficio_contam_o_mesmo_aniversario_no_fim_do_contrato():
    x = c(assinatura="2024-12-23", inicio="2024-12-23", fim="2026-12-31")
    s = G.situacao(x, [], {}, HOJE)
    e = X.estimar(x, s, UM, HOJE)
    r = R.conta(UM, date(2024, 12, 23), x["valor"], HOJE, s["fim"])
    assert r["anos"] == 1 and r["percentual"] == e["percentual"]


def test_data_e_valor_absurdos_do_pncp_nao_entram_na_conta():
    assert G.dia("9999-12-31") is None and G.dia("0202-01-01") is None and G.dia("2026-12-31") == date(2026, 12, 31)
    assert X.resumir([c(fim="9999-12-31")], {"c1": []}, UM, HOJE)["em_vigor"] == 0
    r = X.resumir([c(valor=3.9e12)], {"c1": []}, UM, HOJE)
    assert r["valor"] == 0 and r["por_mes"] == 0


def test_resumo_poe_o_reajuste_com_valor_na_frente():
    i = lambda **k: {"tipo": "papel", "nivel": "urgente", "dias": 1, "empresa": "ALFA", "titulo": "ALFA: FGTS vence", "texto": "x", "link": "/documentos", "mes": None, **k}
    r = empresa.resumo_da_semana([i(), i(tipo="reajuste", nivel="previsto", titulo="ALFA: contrato fez ano", mes=2481.0, link="/contratos/a"), i(nivel="previsto")])
    assert r[1].startswith("contrato fez ano. Seriam cerca de R$ 2.481,00") and r[2] == "mais 1 aviso" and r[3] == "/contratos/a"
    assert empresa.resumo_da_semana([]) is None


def test_zap_pela_metade_nao_liga(monkeypatch):
    monkeypatch.setenv("PAPERO_ZAP_TOKEN", "x")
    with pytest.raises(SystemExit):
        Config.do_ambiente()


def test_painel_mostra_quanto_o_reajuste_vale(painel, monkeypatch):  # noqa: F811
    g, cf = painel.app_.state.gestao, painel.cfg
    (cf.dados / "indice-IPCA.json").write_text(json.dumps({"quando": time.time(), "meses": {k: str(v) for k, v in UM.items()}}))
    monkeypatch.setattr(empresa, "hoje", lambda: HOJE)
    i = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"][0]["id"]
    with g.banco.abre() as b:
        b.execute("update carteira set base=?, termos='[]' where id=?", (json.dumps({**c(), "controle": "00394460000141-2-000001/2026"}), i))
    p = painel.get(f"/api/painel/{painel.emp}").json()
    assert p["reajuste"]["contratos"] >= 1 and p["reajuste"]["mes"] == round(round(240000 * ANO / 100, 2) / 24, 2)
    assert any("Pelo IPCA (confira o índice no contrato), seriam cerca de R$" in a["texto"] for a in p["agenda"])


def test_limpeza_de_predio_tem_mao_de_obra_e_de_fossa_nao():
    for o, sim in (("Prestação de serviços de limpeza em ambiente escolar", 1), ("Serviços contínuos de higienização e limpeza hospitalar", 1), ("Prestação de serviços de limpeza de fossa séptica", 0), ("Serviços de limpeza e desinfecção de caixas d'água", 0),
                   ("Serviços de limpeza urbana", 0), ("Aquisição de materiais de limpeza", 0), ("Serviços de limpeza e instalação de ar-condicionado", 0)):  # fmt: skip
        assert X.mao_de_obra({"objeto": o}) == bool(sim), o


def test_conta_parte_do_valor_ja_reajustado():
    antes = c(assinatura="2024-11-20", inicio="2024-11-20", fim="2028-11-20")
    v = lambda **k: X.resumir([antes], {"c1": [termo("2025-11-25", "Reajuste pelo IPCA", **k)]}, UM, HOJE)["contratos"][0]["estimativa"]
    velho, novo = v(), v(valorGlobal=round(antes["valor"] * 1.05, 2))
    assert velho["percentual"] == novo["percentual"] and abs(novo["mes"] / velho["mes"] - 1.05) < 0.001
    # só a diferença, ou a soma de vários anos, não é o valor do contrato
    assert v(valorGlobal=antes["valor"] * 0.05) == velho == v(valorGlobal=antes["valor"] * 2.1)


def _contrato(fim, valor=120000.0):
    return {"inicio": "2024-07-11", "assinatura": "2024-07-04", "fim": fim, "valor": valor, "tipo": "Contrato", "objeto": "manutenção de elevadores"}


def _prorroga(de, ate, valor=None, assinado=None):
    return {"dataAssinatura": assinado or de, "dataVigenciaInicio": de, "dataVigenciaFim": ate, "valorGlobal": valor, "qualificacaoVigencia": True, "tipoTermoContratoNome": "Termo Aditivo", "objetoTermoContrato": "prorrogação da vigência"}


def test_valor_do_contrato_prorrogado_e_o_do_primeiro_periodo():
    """O órgão troca o fim da vigência a cada prorrogação e deixa o valor de um ano: dividir por 36 daria um terço do devido."""
    ts = [_prorroga("2025-07-11", "2026-07-10", 124000), _prorroga("2026-07-11", "2027-07-10", 130000)]
    assert G.meses_do_valor(_contrato("2025-07-10"), []) == (12, False)
    assert G.meses_do_valor(_contrato("2027-07-10"), ts) == (12, False)
    assert G.meses_do_valor(_contrato("2025-07-10"), ts) == (12, False)  # o contrato ainda traz o fim antigo
    # dois anos por mais dois, com o valor dobrado no termo: o preço por mês é o mesmo
    assert G.meses_do_valor(_contrato("2027-07-10"), [_prorroga("2025-07-11", "2027-07-10", 250000)]) == (12, False)
    # o termo repete o valor do prazo todo: 60 meses são 60 meses
    assert G.meses_do_valor(_contrato("2029-07-10"), [_prorroga("2025-07-11", "2029-07-10", 121000)]) == (60, False)
    # sem valor no termo não dá para saber: não infla a conta e avisa
    assert G.meses_do_valor(_contrato("2026-07-10"), [_prorroga("2025-07-11", "2026-07-10")]) == (24, True)


def test_estimativa_usa_o_periodo_que_o_valor_cobre():
    c = {**_contrato("2027-07-10"), "controle": "x"}
    ts = [_prorroga("2025-07-11", "2026-07-10", 120000), _prorroga("2026-07-11", "2027-07-10", 120000)]
    e = X.estimar(c, G.situacao(c, ts, {}, HOJE), UM, HOJE)
    assert abs(e["mes"] - 120000 * e["percentual"] / 100 / 12) < 0.01


def test_estimativa_e_o_ultimo_periodo_do_contrato():
    """O painel mostra só o último período da página do contrato, e a conta só começa quando o contrato começa."""
    c = {"controle": "x", "valor": 360000, "assinatura": "2024-09-09", "inicio": "2025-10-01", "fim": "2028-09-30", "objeto": "locação de impressoras"}
    s = G.situacao(c, [], {}, HOJE)
    e, ps = X.estimar(c, s, UM, HOJE), R.periodos(UM, s["reajuste"]["de"], 360000, 36, date(2025, 10, 1), HOJE, s["fim"])
    assert len(ps) == 2 and ps[0]["desde"] == "2025-10-01" and ps[0]["meses"] == 11 and ps[1]["desde"] == "2026-09-09"
    assert ps[0]["atrasado"] > 0 and e["atrasado"] == ps[1]["atrasado"]


def test_limite_de_aditivo_no_meio_centavo():
    from papero_licita import aditivo

    t = {"tipoTermoContratoNome": "Termo Aditivo", "dataAssinatura": "2026-01-10", "qualificacaoAcrescimoSupressao": True, "objetoTermoContrato": "acréscimo"}
    passou = lambda v: aditivo.limite({"valor": 9700478.94, "objeto": "apoio"}, [{**t, "valorAcrescido": v}])["acrescimo"]["passou"]
    assert not passou(2425119.73) and not passou(2425119.74) and passou(2425119.75)
