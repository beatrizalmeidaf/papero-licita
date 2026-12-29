"""Períodos do reajuste, pedido no órgão, balanço contra o edital e contrato enviado em PDF."""
import time
from datetime import date, timedelta
from decimal import Decimal

import pytest
from test_atestados_mercado import pdf
from test_empresa import painel  # noqa: F401
from test_web import entrar, site  # noqa: F401

from papero_licita import atestados, balanco, gestao, reajuste
from papero_licita.contrato_lido import ficha
from papero_licita.modelo import Clausula, Documento

HOJE = date(2026, 12, 28)
MEIO = {f"{a}-{m:02}": Decimal("0.5") for a in range(2020, 2040) for m in range(1, 13)}
BAL = {"exercicio": 2025, "ativo_circulante": 300.0, "realizavel": 50.0, "ativo_total": 1000.0, "passivo_circulante": 200.0, "passivo_longo": 100.0, "patrimonio": 700.0, "capital": 400.0}


def edital(*ts, tipo="edital", nome="edital.pdf"):
    return Documento(nome, tipo, [Clausula(f"{nome}#{n}", nome, t, pagina=n + 1) for n, t in enumerate(ts)], paginas=len(ts))


# --- períodos
def test_dois_aniversarios_sao_dois_periodos():
    p = reajuste.periodos(MEIO, date(2024, 6, 10), 120_000, 60, date(2024, 6, 10), HOJE, date(2029, 6, 9))
    assert [x["aniversario"] for x in p] == ["2025-06-10", "2026-06-10"]
    a, b = p
    um, dois = 1.005**12 - 1, 1.005**24 - 1
    assert a["percentual"] == pytest.approx(100 * um, abs=1e-3) and b["percentual"] == pytest.approx(100 * um, abs=1e-3)
    assert b["acumulado"] == pytest.approx(100 * dois, abs=1e-3)
    assert a["mes"] == round(120_000 * um / 60, 2) and b["mes"] == round(120_000 * dois / 60, 2)
    assert (a["meses"], b["meses"]) == (12, 6) and a["atrasado"] == round(12 * a["mes"], 2) and a["ate"] == "2026-06-10" and b["ate"] is None


def test_prorrogacao_depois_do_aniversario_e_dita_e_a_anterior_nao():
    ts = [{"nome": "1º aditivo", "data": "2025-01-05", "ressalva": False}, {"nome": "2º aditivo", "data": "2026-02-01", "ressalva": True}]
    a, b = reajuste.periodos(MEIO, date(2024, 6, 10), 1000, 60, date(2024, 6, 10), HOJE, None, ts)
    assert a["prorrogou"]["nome"] == "2º aditivo" and a["prorrogou"]["ressalva"] and b["prorrogou"] is None


def test_vigencia_guarda_a_prorrogacao_e_a_ressalva():
    t = lambda x: {"tipoTermoContratoNome": "Termo Aditivo", "numeroTermoContrato": "1", "dataAssinatura": "2026-02-01", "dataVigenciaFim": "2027-02-10", "objetoTermoContrato": x}
    c = {"inicio": "2025-02-10", "fim": "2026-02-10"}
    assert gestao.vigencia(c, [t("Prorrogação do prazo de vigência")])["prorrogou"][0]["ressalva"] is False
    assert gestao.vigencia(c, [t("Prorrogação da vigência, ressalvado o direito ao reajuste")])["prorrogou"][0]["ressalva"] is True


# --- pedido no órgão
def test_valor_parado_para_quando_sai_o_aditivo():
    p = {"desde": "2026-06-10", "mes": 100.0, "antes": 50.0, "estado": "analise", "mudou_em": "2026-08-15"}
    assert gestao.parado(p, None, HOJE) == 650 and gestao.parado({**p, "estado": "publicado"}, None, HOJE) == 250
    assert gestao.parado(p, date(2026, 9, 9), HOJE) == 350


def test_pedido_anda_pelas_etapas(painel, monkeypatch):  # noqa: F811
    c = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"][0]["id"]
    hoje_, u = date.today(), f"/api/contratos/{c}/pedido"
    desde = (hoje_ - timedelta(100)).isoformat()
    corpo = {"desde": desde, "estado": "protocolado", "mes": 200, "antes": 30, "protocolado": (hoje_ - timedelta(45)).isoformat()}
    r = painel.put(u, json=corpo).json()["pedido"]
    assert r["parado"] == 200 * 3 + 30 and r["processo"] == ""
    r = painel.put(u, json={"desde": desde, "estado": "protocolado", "processo": " 23106.1/2026 "}).json()["pedido"]
    assert r["processo"] == "23106.1/2026" and r["mes"] == 200 and r["protocolado"] == corpo["protocolado"]
    x = painel.get(f"/api/empresas/{painel.emp}/pedidos").json()
    assert x["funil"]["protocolado"] == {"n": 1, "mes": 200.0, "parado": 630.0} and x["pedidos"][0]["contrato"] == c
    cobra = [i for i in painel.get(f"/api/painel/{painel.emp}").json()["agenda"] if i["tipo"] == "cobrar"]
    assert len(cobra) == 1 and cobra[0]["link"] == f"/contratos/{c}#pedido"
    assert painel.put(u, json={"desde": desde, "estado": "publicado"}).status_code == 200
    assert not [i for i in painel.get(f"/api/painel/{painel.emp}").json()["agenda"] if i["tipo"] == "cobrar"]
    for ruim in ({"desde": desde, "estado": "xis"}, {"desde": "", "estado": "analise"}, {"desde": desde, "estado": "analise", "mes": -1}, {"desde": desde, "estado": "analise", "mes": "nan"}, {"desde": desde, "estado": "analise", "protocolado": (hoje_ + timedelta(3)).isoformat()}):
        assert painel.put(u, json=ruim).status_code == 400, ruim
    assert painel.put(u, json={"desde": desde, "estado": ""}).json() == {"pedido": None}
    entrar(painel, "bia@outra.com.br")
    assert painel.put(u, json=corpo).status_code == 404 and painel.get(f"/api/empresas/{painel.emp}/pedidos").status_code == 404


# --- balanço
def test_exige_indices_e_patrimonio_so_para_quem_tem_indice_baixo():
    x = balanco.exigido([edital("Os índices de Liquidez Geral (LG), Solvência Geral (SG) e Liquidez Corrente (LC) deverão ser superiores a 1.",
        "As empresas que apresentarem resultado igual ou inferior a 1 em qualquer dos índices deverão comprovar patrimônio líquido de 10% do valor estimado da contratação.")])  # fmt: skip
    assert {k: v["minimo"] for k, v in x["indices"].items()} == {"LG": 1.0, "SG": 1.0, "LC": 1.0} and not x["indices"]["LG"]["igual"]
    assert x["capital"][0]["pct"] == 10 and x["capital"][0]["se_indice"]
    # índices bons: o patrimônio baixo não impede
    r = balanco.cruzar(x, {**BAL, "patrimonio": 1.0}, 100_000)
    assert {c["sigla"]: c["situacao"] for c in r["contas"] if c["tipo"] == "indice"} == {"LG": "alcanca", "SG": "alcanca", "LC": "alcanca"}
    assert not [m for m in balanco.motivos(r, HOJE) if m[0] == "impede"]
    # índice de exatamente 1 não é "superior a 1"
    r = balanco.cruzar(x, {**BAL, "ativo_circulante": 200.0, "patrimonio": 1.0}, 100_000)
    assert next(c for c in r["contas"] if c.get("sigla") == "LC")["situacao"] == "falta"
    assert [m for m in balanco.motivos(r, HOJE) if m[0] == "impede"]


def test_patrimonio_minimo_sempre():
    x = balanco.exigido([edital("Comprovação de patrimônio líquido mínimo de 10% (dez por cento) do valor estimado da contratação.")])
    r = balanco.cruzar(x, BAL, 10_000)
    assert r["contas"][0]["pede"] == 1000 and r["contas"][0]["situacao"] == "falta"
    assert "1.000,00" in balanco.motivos(r, HOJE)[0][1] and balanco.motivos(r, HOJE)[0][0] == "impede"
    assert balanco.cruzar(x, BAL, 7_000)["contas"][0]["situacao"] == "alcanca"
    assert balanco.motivos(balanco.cruzar(x, None, 7_000), HOJE)[0][3] == "balanco"


def test_indices_do_balanco():
    i = balanco.indices(BAL)
    assert i["LG"] == pytest.approx(350 / 300) and i["LC"] == 1.5 and i["SG"] == pytest.approx(1000 / 300) and i["EG"] == pytest.approx(0.3)
    assert balanco.indices({"ativo_circulante": 10.0})["LC"] is None


def test_balanco_na_api(painel):  # noqa: F811
    u = f"/api/empresas/{painel.emp}/balanco"
    assert painel.get(u).json()["balanco"] == {}
    assert painel.put(u, json={**BAL, "patrimonio": -5}).status_code == 200
    r = painel.get(u).json()
    assert r["indices"]["LC"] == 1.5 and r["balanco"]["patrimonio"] == -5 and r["avisos"]
    assert painel.put(u, json={**BAL, "capital": -5}).status_code == 400 and painel.put(u, json={**BAL, "capital": "nan"}).status_code == 400
    entrar(painel, "bia@outra.com.br")
    assert painel.get(u).status_code == 404 and painel.put(u, json=BAL).status_code == 404


# --- atestados
def test_pendencia_diz_o_servico():
    assert "drenagem" in atestados.servico("execução de 750 m de drenagem pluvial em vias urbanas", 750, "m")
    x = atestados.exigido([edital("Atestado de capacidade técnico-operacional em nome da empresa, comprovando a execução de no mínimo 750 m de drenagem pluvial.", "Capacitação técnico-profissional: Certidão de Acervo Técnico (CAT) do responsável técnico, por execução de serviço de características semelhantes.")])
    assert "drenagem" in x["quantidades"][0]["servico"] and x["profissional"]


# --- contrato fora do PNCP
def test_ficha_do_contrato():
    f = ficha([edital("CONTRATO Nº 45/2026 QUE ENTRE SI CELEBRAM O MUNICÍPIO DE PEDRA CLARA E A EMPRESA ALFA LTDA", "O valor total da contratação é de R$ 480.000,00 (quatrocentos e oitenta mil reais).", "O prazo de vigência da contratação é de 12 (doze) meses, contados da assinatura.", tipo="outro")])
    assert "45/2026" in f["numero"] and f["valor"] == 480000 and f["meses"] == 12 and "PEDRA CLARA" in f["orgao"].upper()


def test_contrato_enviado_em_pdf(painel):  # noqa: F811
    corpo = pdf("CONTRATO N 45/2026 QUE ENTRE SI CELEBRAM O MUNICIPIO DE PEDRA CLARA E A EMPRESA ALFA LTDA\n\nO valor total da contratação é de R$ 480.000,00.\n\nOs preços são fixos e irreajustáveis no prazo de um ano contado da data do orçamento estimado, em 24/08/2025.\n\nApós o interregno de um ano, os preços serão reajustados pelo índice IPCA.")
    r = painel.post(f"/api/empresas/{painel.emp}/contrato-arquivo", content=corpo, headers={"X-Nome": "contrato.pdf"})
    assert r.status_code == 200, r.text
    i = r.json()["id"]
    for _ in range(300):
        x = painel.get(f"/api/leituras/{i}").json()
        if x["estado"] in ("pronta", "falhou"):
            break
        time.sleep(0.1)
    assert x["estado"] == "pronta" and x["ficha"]["valor"] == 480000 and x["dados"]["data_base"] == "2025-08-24"
    fim = (date.today() + timedelta(200)).isoformat()
    n = painel.post(f"/api/empresas/{painel.emp}/contratos", json={"orgao": "Pedra Clara", "inicio": "2025-09-01", "fim": fim, "valor": "480000", "leitura": i}).json()["id"]
    c = painel.get(f"/api/contratos/{n}").json()
    assert c["enviado"] and c["dados"]["reajuste"] == "IPCA" and c["s"]["reajuste"]["base"] != "assinatura do contrato"
    entrar(painel, "bia@outra.com.br")
    assert painel.get(f"/api/leituras/{i}").status_code == 404


def test_data_da_disputa_informada_no_edital_avulso(painel):  # noqa: F811
    a = painel.post("/api/analises", json={"empresa": painel.emp}).json()["id"]
    v = painel.app_.state.vigia
    v.banco.iniciar(a, None, "")
    v.banco.estado(a, "pronta", nome="Edital avulso", resumo={})
    with v.banco.abre() as b:
        b.execute("insert or ignore into mesa(analise,empresa) values(?,?)", (a, painel.emp))
    d = (date.today() + timedelta(9)).isoformat()
    assert painel.put(f"/api/licitacoes/{a}", json={"sessao": d}).status_code == 200
    x = next(x for x in painel.get(f"/api/empresas/{painel.emp}/licitacoes").json()["licitacoes"] if x["id"] == a)
    assert x["sessao"] == d
