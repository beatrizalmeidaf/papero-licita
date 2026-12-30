import json
import re
import time
from datetime import date, timedelta

import pytest

from papero_licita import cadastro, vendas
from papero_licita import gestao as G
from papero_licita.contratos import Indice, cnpj_valido, linha
from papero_licita.modelo import Clausula, Documento

HOJE = date(2026, 12, 28)
HOJE_REAL = date.today()


def contrato(fim="2027-02-10", inicio="2026-02-10", **k):
    return {"id": "c", "orgao": "PREFEITURA X", "tipo": "Contrato (termo inicial)", "inicio": inicio, "assinatura": inicio, "fim": fim, "valor": 1000.0, **k}


def termo(n, assinado, fim=None, vig=False, tipo="Termo Aditivo", texto=""):
    return {"sequencialTermoContrato": n, "numeroTermoContrato": str(n), "tipoTermoContratoNome": tipo, "dataAssinatura": assinado, "dataVigenciaFim": fim, "qualificacaoVigencia": vig, "objetoTermoContrato": texto}


# --- vigência: os casos vieram de termos reais do PNCP
def test_prorrogacao_estende_a_vigencia():
    v = G.vigencia(contrato("2026-08-20"), [termo(1, "2026-05-14", "2027-08-18", True)])
    assert v["fim"] == v["alerta"] == date(2027, 8, 18) and not v["conferir"] and "Aditivo 1" in v["fonte"]


def test_prorrogacao_sem_a_marca_do_pncp_vale_se_o_texto_diz():
    v = G.vigencia(contrato("2026-02-20"), [termo(1, "2026-02-19", "2027-02-20", False, texto="Fica prorrogado por 12 meses")])
    assert v["fim"] == date(2027, 2, 20)


def test_termo_com_data_maior_que_nao_prorroga_pede_conferencia():
    v = G.vigencia(contrato("2026-02-20"), [termo(1, "2026-02-19", "2027-02-20", False, texto="Seguro da frota")])
    assert v["fim"] == v["alerta"] == date(2026, 2, 20) and "não diz que prorroga" in v["conferir"][0]


def test_aditivo_posterior_encerra_a_duvida_do_anterior():
    # o órgão já tinha atualizado o contrato para 2028; o 1º aditivo ia até 2027 e o 2º prorroga até 2028
    ts = [termo(1, "2026-01-07", "2027-01-07", True), termo(2, "2026-12-14", "2028-01-07", True)]
    v = G.vigencia(contrato("2028-01-07", "2025-01-07"), ts)
    assert v["alerta"] == v["fim"] == date(2028, 1, 7) and not v["conferir"]


def test_termo_que_talvez_prorrogou_nao_vira_encerrado():
    c = contrato("2026-03-13", "2025-03-13")
    c["s"] = G.situacao(c, [termo(1, "2026-03-11", "2027-03-13", False, texto="Contratação de ferramenta")], {}, HOJE)
    assert c["s"]["estado"] == "incerto"
    assert "foi prorrogado" in G.agenda([c], [], [], HOJE)[0]["titulo"]
    assert G.situacao(contrato("2025-03-13", "2024-03-13"), [termo(1, "2025-03-11", "2026-03-13")], {}, HOJE)["estado"] == "encerrado"


def test_campo_da_data_e_texto_do_termo_discordam():
    t = "Vigência prorrogada por 12 meses, de 26/11/2026 a 25/11/2027"
    v = G.vigencia(contrato("2026-12-01", "2025-12-01"), [termo(1, "2026-11-24", "2027-12-25", True, texto=t)])
    assert v["alerta"] == date(2027, 11, 25) and "no texto" in v["conferir"][0]
    v = G.vigencia(contrato("2026-12-02", "2025-12-02"), [termo(1, "2026-11-24", "2027-12-02", True, texto="de 03/12/2026 até 02/12/2027")])
    assert not v["conferir"]


def test_aditivo_sem_data_na_vespera_do_fim():
    s = G.situacao(contrato("2026-11-19", "2025-11-19"), [termo(1, "2026-11-18", None, False, texto="Limpeza de poços")], {}, HOJE)
    assert s["estado"] == "incerto" and "pode ser prorrogação" in s["conferir"][0]
    s = G.situacao(contrato("2027-11-06", "2025-11-06"), [termo(1, "2026-11-08", None, False, texto="Repactuação")], {}, HOJE)
    assert not s["conferir"]


def test_apostilamento_com_data_menor_nao_encurta_mas_avisa_cedo():
    v = G.vigencia(contrato("2030-06-01"), [termo(1, "2026-01-01", "2026-06-01", True, "Termo de Apostilamento", "Alteração de dotação")])
    assert v["fim"] == date(2030, 6, 1) and v["alerta"] == date(2026, 6, 1) and v["conferir"]


def test_prorrogacao_sem_data_nova_pede_conferencia():
    v = G.vigencia(contrato("2026-06-26"), [termo(1, "2026-05-26", None, True)])
    assert v["fim"] == date(2026, 6, 26) and "não traz a nova data" in v["conferir"][0]


def test_rescisao_encerra():
    s = G.situacao(contrato("2027-06-01"), [termo(1, "2026-12-16", None, False, "Termo de Rescisão")], {}, HOJE)
    assert s["estado"] == "rescindido" and s["reajuste"] is None


def test_termos_fora_de_ordem_e_data_informada_pela_pessoa():
    ts = [termo(2, "2026-03-04", "2027-03-07", True), termo(1, "2026-02-26", "2026-03-07", True)]
    assert G.vigencia(contrato("2026-03-07"), ts)["fim"] == date(2027, 3, 7)
    v = G.vigencia(contrato("2026-03-07"), ts, {"fim": "2028-01-31"})
    assert v["fim"] == date(2028, 1, 31) and v["fonte"] == "informado por você"


def test_termos_nao_consultados_e_datas_ruins_sao_ditos():
    assert G.vigencia(contrato(), None)["termos_lidos"] is False
    assert G.vigencia(contrato(None), [])["conferir"] and G.vigencia(contrato("2025-01-01"), [])["conferir"]


# --- reajuste
def test_reajuste_so_para_quem_passa_de_um_ano():
    assert G.situacao(contrato("2026-12-31"), [], {}, HOJE)["reajuste"] is None
    r = G.situacao(contrato("2028-02-10"), [], {}, HOJE)["reajuste"]
    assert r["data"] == date(2027, 2, 10) and r["base"] == "assinatura do contrato"
    r = G.situacao(contrato("2028-02-10"), [], {"reajuste": "2025-11-20"}, HOJE)["reajuste"]
    assert r["data"] == date(2026, 11, 20) and r["base"] == "informada por você"


def test_reajuste_ja_publicado_passa_para_o_proximo_ano():
    r = G.situacao(contrato("2029-01-10", "2025-01-10"), [termo(1, "2026-12-20", None, texto="Reajuste pelo IPCA")], {}, HOJE)["reajuste"]
    assert r["data"] == date(2028, 1, 10) and r["ultimo"] == date(2026, 12, 20)


def test_reajuste_esquecido_e_dito_com_cuidado():
    r = G.situacao(contrato("2027-06-10", "2025-06-10"), [], {}, HOJE)["reajuste"]
    assert r["passado"] == date(2026, 6, 10) and r["data"] is None  # o próximo cai no próprio fim
    assert G.situacao(contrato("2027-06-10", "2025-06-10"), [termo(1, "2026-07-01", None, texto="Apostila de reajuste, IPCA")], {}, HOJE)["reajuste"]["passado"] is None
    assert G.situacao(contrato("2027-02-10", "2026-02-10"), [], {}, HOJE)["reajuste"] is None  # um ano justo


def test_ano_bissexto():
    assert G.mais_anos(date(2024, 2, 29), 1) == date(2025, 2, 28)


# --- documentos
def papel(tipo, validade, **k):
    return {"id": tipo + str(validade), "tipo": tipo, "nome": "", "rotulo": tipo, "validade": validade, **k}


def test_cruzar_na_data_da_sessao():
    ps = [papel("fgts", "2027-01-05"), papel("cndt", "2026-12-01"), papel("fazenda_federal", "2027-06-01"), papel("atestado", None), papel("ato_constitutivo", None), papel("fazenda_municipal", None)]
    c = G.cruzar(["fgts", "cndt", "fazenda_federal", "fazenda_estadual", "atestado", "ato_constitutivo", "fazenda_municipal"], ps, date(2027, 1, 20), HOJE)
    assert {k: v["situacao"] for k, v in c.items()} == {"fgts": "vence_antes", "cndt": "vencido", "fazenda_federal": "ok", "fazenda_estadual": "falta", "atestado": "confira", "ato_constitutivo": "ok", "fazenda_municipal": "confira"}  # fmt: skip


def test_vale_no_dia_do_vencimento():
    assert G.cruzar(["fgts"], [papel("fgts", "2027-01-20")], date(2027, 1, 20), HOJE)["fgts"]["situacao"] == "ok"


# --- agenda
def montado(c, termos=(), ajustes=None):
    return {**c, "s": G.situacao(c, list(termos), ajustes or {}, HOJE)}


def test_agenda_ordena_e_nao_avisa_empenho():
    cs = [montado(contrato("2027-01-15", id="a")), montado(contrato("2027-03-30", "2026-04-10", id="b")), montado(contrato("2027-01-10", id="e", tipo="Empenho")), montado(contrato("2029-01-01", "2026-12-01", id="z"))]
    ag = G.agenda(cs, [papel("fgts", "2026-12-30")], [], HOJE)
    assert [(i["tipo"], i["nivel"]) for i in ag] == [("papel", "urgente"), ("contrato", "urgente"), ("contrato", "previsto")]
    assert "3 contratos em vigor" in ag[0]["texto"] and ag[1]["faixa"] == 30


def test_agenda_usa_a_data_mais_cedo_e_conta_o_motivo():
    c = montado(contrato("2030-06-01"), [termo(1, "2026-01-01", "2027-01-20", True, "Termo de Apostilamento")])
    i = next(i for i in G.agenda([c], [], [], HOJE) if i["tipo"] == "contrato")
    assert i["data"] == "2027-01-20" and "pode acabar em 20/01/2027" in i["titulo"] and "A outra data é 01/06/2030" in i["texto"] and "data anterior" in i["texto"]


def test_agenda_sessao_e_certidao_que_vence_antes():
    x = {"id": "l", "nome": "Limpeza", "sessao": "2027-01-05", "decisao": "vamos", "tipos": ["fgts"], "cruzado": {"fgts": {"situacao": "vence_antes"}}}
    ag = G.agenda([], [papel("fgts", "2027-01-02")], [x], HOJE)
    assert "1 licitação que você vai disputar" in next(i for i in ag if i["tipo"] == "papel")["texto"].lower()
    assert "1 documento básico não está em dia" in next(i for i in ag if i["tipo"] == "sessao")["texto"]
    assert not G.agenda([], [], [{**x, "decisao": "nao"}], HOJE)


def test_garantia_que_vence_antes_do_contrato():
    c = montado({**contrato("2027-12-01", "2026-12-01"), "ajustes": {"garantia_ate": "2027-01-10"}})
    assert [i["tipo"] for i in G.agenda([c], [], [], HOJE)] == ["garantia"]
    assert not G.agenda([{**c, "ajustes": {"garantia_ate": "2027-12-01"}}], [], [], HOJE)


def test_certidao_renovada_nao_avisa_a_velha():
    assert not G.agenda([], [papel("fgts", "2026-12-01"), papel("fgts", "2027-03-01")], [], HOJE)


# --- certidões (textos com a forma das reais)
@pytest.mark.parametrize("texto, tipo, validade", [
    ("MINISTÉRIO DA FAZENDA CERTIDÃO NEGATIVA DE DÉBITOS RELATIVOS AOS TRIBUTOS FEDERAIS E À DÍVIDA ATIVA DA UNIÃO Emitida às 10:00:01 do dia 10/10/2026 <hora e data de Brasília>. Válida até 08/04/2027.", "fazenda_federal", "2027-04-08"),
    ("Certificado de Regularidade do FGTS - CRF Inscrição: 11.222.333/0001-81 Validade:01/12/2026 a 30/12/2026 Certificação Número: 2026", "fgts", "2026-12-30"),
    ("JUSTIÇA DO TRABALHO CERTIDÃO NEGATIVA DE DÉBITOS TRABALHISTAS Expedição: 21/07/2026, às 14:03:54 Validade: 17/01/2027 - 180 (cento e oitenta) dias", "cndt", "2027-01-17"),
    ("GOVERNO DO ESTADO DA BAHIA SECRETARIA DA FAZENDA Emissão: 21/07/2026 14:04 Certidão Negativa de Débitos Tributários, sendo válida por 60 dias, contados a partir da emissão", "fazenda_estadual", "2026-09-19"),
    ("PREFEITURA MUNICIPAL DE X Certidão negativa de débitos. Certidão válida até: 20/09/2026", "fazenda_municipal", "2026-09-20"),
])  # fmt: skip
def test_ler_certidao(texto, tipo, validade):
    r = G.ler_certidao(texto, HOJE)
    assert (r["tipo"], r["validade"]) == (tipo, validade)


def test_certidao_duvidosa_avisa():
    assert any("180" in a for a in G.ler_certidao("CERTIDÃO NEGATIVA DE DÉBITOS TRABALHISTAS Expedição: 21/07/2026 Validade: 17/01/2028", HOJE)["avisos"])
    assert any("futuro" in a for a in G.ler_certidao("CERTIDÃO DE FALÊNCIA emitida em 15/05/2028, válida por 60 dias", HOJE)["avisos"])
    assert any("positiva" in a for a in G.ler_certidao("PREFEITURA Certidão positiva de débitos. Válida até 01/02/2027", HOJE)["avisos"])
    assert not G.ler_certidao("CERTIDÃO POSITIVA COM EFEITOS DE NEGATIVA DE DÉBITOS RELATIVOS AOS TRIBUTOS FEDERAIS E À DÍVIDA ATIVA DA UNIÃO Válida até 01/02/2027", HOJE)["avisos"]


# --- contrato assinado
def doc(*ts, nome="contrato.pdf"):
    return Documento(nome, "outro", [Clausula(f"{nome}#{n}", nome, t, pagina=1) for n, t in enumerate(ts)], paginas=1)


def test_contrato_so_afirma_o_que_e_unico():
    from papero_licita.contrato_lido import ler

    r = {x["assunto"]: x for x in ler([doc(
        "Os preços são fixos e irreajustáveis no prazo de um ano contado da data do orçamento estimado, em 24/08/2026.",
        "Após o interregno de um ano, os preços serão reajustados pelo índice IPCA, para as obrigações iniciadas depois.",
        "O pagamento será efetuado no prazo máximo de 30 (trinta) dias, contados do ateste da nota fiscal.",
        "Se o valor da garantia for utilizado em pagamento de obrigação, o contratado fará a reposição no prazo máximo de 10 (dez) dias úteis.",
        "A contratada prestará garantia de execução contratual de 5% (cinco por cento) do valor do contrato.")])}  # fmt: skip
    assert r["reajuste"]["dado"] == "IPCA" and r["reajuste"]["data_base"] == "2026-08-24"
    assert r["pagamento"]["dado"] == "30 dias" and r["garantia"]["dado"] == "5%"
    r = {x["assunto"]: x for x in ler([doc("13.1. Não será exigida garantia de execução contratual [ou: Será exigida garantia de execução no percentual de X%].")])}
    assert r["garantia"]["dado"] == ""
    r = {x["assunto"]: x for x in ler([doc("O reajuste será pelo IPCA conforme a lei vigente aplicável.", "O reajuste dos insumos será pelo INPC, na data prevista.")])}
    assert r["reajuste"]["dado"] == "" and r["reajuste"]["data_base"] == ""
    r = {x["assunto"]: x for x in ler([doc("Os preços são irreajustáveis no prazo de um ano contado da data do orçamento estimado, em 09 de setembro de 2024.")])}
    assert r["reajuste"]["data_base"] == "2024-09-09"


# --- índice
def registro(n=1, cnpj="11222333000181", **k):
    return {"numeroControlePNCP": f"0000000000019{n}-2-000001/2026", "niFornecedor": cnpj, "tipoPessoa": "PJ", "nomeRazaoSocialFornecedor": "ALFA LTDA", "orgaoEntidade": {"cnpj": "0", "razaoSocial": "MUNICIPIO X"},
            "tipoContrato": {"nome": "Contrato (termo inicial)"}, "dataVigenciaInicio": "2026-02-10", "dataVigenciaFim": "2027-02-10", "dataAssinatura": "2026-02-10", "valorGlobal": 1200.0, "objetoContrato": "Limpeza", **k}  # fmt: skip


def test_cnpj():
    assert cnpj_valido("11.222.333/0001-81") == "11222333000181"
    assert not cnpj_valido("11.222.333/0001-82") and not cnpj_valido("0" * 14) and not cnpj_valido("123")


def test_indice_junta_filiais_e_ignora_pessoa_fisica(tmp_path):
    i = Indice(tmp_path / "c.db")
    i.guardar([registro(1), registro(2, "11222333000262"), registro(3, "12345678901", tipoPessoa="PF"), registro(4, "99888777000100")])
    assert len(i.do_fornecedor("11222333000181")) == 2 and linha(registro(3, "12345678901", tipoPessoa="PF")) is None


def test_dia_incompleto_nao_conta(tmp_path, monkeypatch):
    from papero_licita import contratos

    class R:
        status_code = 200

        def json(self):
            return {"data": [registro(1)], "totalRegistros": 2, "totalPaginas": 1}

    monkeypatch.setattr(contratos, "pegar", lambda *a, **k: R())
    i = Indice(tmp_path / "c.db")
    assert i.ler_dia("2026-12-01") == (2, 1)
    assert not i.lido("contratos", "2026-12-01") and i.cobertura()["de"] is None


def test_termos_sem_resposta_nao_viram_lista_vazia(tmp_path, monkeypatch):
    from papero_licita import contratos, rede

    def falha(*a, **k):
        raise rede.Indisponivel("fora")

    monkeypatch.setattr(contratos, "pegar", falha)
    assert Indice(tmp_path / "c.db").termos("00000000000191-2-000001/2026")[0] is None


# --- site
pytest.importorskip("fastapi")
from test_web import analisar, edital, entrar, site  # noqa: F401


@pytest.fixture
def painel(site, monkeypatch, tmp_path):
    v = site.app_.state.vigia
    v.indice = v.g.indice = Indice(tmp_path / "contratos.db")
    v.indice.guardar([registro(1), registro(2, dataVigenciaFim="2027-01-10")])
    monkeypatch.setattr(v.indice, "termos", lambda c, validade=0: ([], time.time()))
    monkeypatch.setattr(v, "ler_contrato", lambda *a: None)
    monkeypatch.setattr(vendas, "_pede", lambda **k: {"items": [], "total": 0})  # sem rede
    monkeypatch.setattr(cadastro, "buscar", lambda n: None)
    entrar(site)
    r = site.post("/api/empresas", json={"cnpj": "11.222.333/0001-81"})
    assert r.status_code == 200 and r.json()["contratos"] == 2
    site.emp = r.json()["id"]
    for _ in range(200):
        if not v.progresso(site.emp):
            break
        time.sleep(0.02)
    return site


def test_painel_com_contratos_do_pncp(painel):
    p = painel.get(f"/api/painel/{painel.emp}").json()
    assert p["empresa"]["nome"] == "ALFA LTDA" and p["cobertura"]
    c = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"]
    assert len(c) == 2 and all(x["termos_em"] for x in c)
    assert painel.post("/api/empresas", json={"cnpj": "11.222.333/0001-80"}).status_code == 400


def test_outra_conta_nao_ve_nada(painel):
    c = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"][0]["id"]
    d = painel.post(f"/api/empresas/{painel.emp}/papeis", json={"tipo": "fgts", "validade": "2027-01-30"}).json()["id"]
    entrar(painel, "bia@outra.com.br")
    for m, u in (("get", f"painel/{painel.emp}"), ("get", f"empresas/{painel.emp}/contratos"), ("get", f"empresas/{painel.emp}/papeis"), ("get", f"empresas/{painel.emp}/licitacoes"), ("get", f"contratos/{c}"), ("delete", f"papeis/{d}"), ("delete", f"empresas/{painel.emp}")):
        assert getattr(painel, m)("/api/" + u).status_code == 404, u
    assert painel.put(f"/api/contratos/{c}", json={"fim": "2030-01-01"}).status_code == 404
    assert painel.post(f"/api/empresas/{painel.emp}/certidao", content=b"x").status_code == 404


def test_ajuste_e_contrato_manual(painel):
    c = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"][0]["id"]
    assert painel.put(f"/api/contratos/{c}", json={"fim": "2029-05-01", "responsavel": "Ana"}).status_code == 200
    x = painel.get(f"/api/contratos/{c}").json()
    assert x["s"]["fim"] == "2029-05-01" and x["ajustes"]["responsavel"] == "Ana"
    assert painel.put(f"/api/contratos/{c}", json={"fim": "31/02/2029"}).status_code == 400
    assert painel.post(f"/api/empresas/{painel.emp}/contratos", json={"orgao": "CÂMARA Y", "fim": "2027-03-01", "valor": "10"}).status_code == 200
    assert len(painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"]) == 3


def test_certidao_lida_nao_e_salva(painel):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=12)
    pdf.multi_cell(0, 8, "Certificado de Regularidade do FGTS - CRF\nInscricao: 99.888.777/0001-00\nValidade:01/12/2026 a 30/12/2026")
    r = painel.post(f"/api/empresas/{painel.emp}/certidao", content=bytes(pdf.output())).json()
    assert r[0]["tipo"] == "fgts" and r[0]["validade"] == "2026-12-30" and "não é o desta empresa" in r[0]["avisos"][0]
    assert painel.get(f"/api/empresas/{painel.emp}/papeis").json()["papeis"] == []
    assert painel.post(f"/api/empresas/{painel.emp}/papeis", json={"tipo": "fgts"}).status_code == 400


def test_resolver_some_da_agenda_do_calendario(painel):
    painel.post(f"/api/empresas/{painel.emp}/papeis", json={"tipo": "fgts", "validade": (date.today() + timedelta(3)).isoformat()})
    a = [i for i in painel.get(f"/api/painel/{painel.emp}").json()["agenda"] if i["tipo"] == "papel"][0]
    url = painel.post("/api/agenda").json()["url"].replace("https://licita.teste", "")
    painel.cookies.clear()
    t = painel.get(url).text
    assert t.startswith("BEGIN:VCALENDAR") and "FGTS" in t.replace("\r\n ", "") and all(len(x.encode()) <= 75 for x in t.split("\r\n"))
    assert painel.get("/agenda/errado.ics").status_code == 404
    entrar(painel)
    painel.post("/api/resolver", json={"chave": a["chave"]})
    assert "FGTS" not in painel.get(url).text.replace("\r\n ", "")


def test_equipe_so_entra_com_convite_aceito(painel, monkeypatch):
    from papero_licita.web import correio

    enviados = []
    monkeypatch.setattr(correio, "_enviar", lambda cfg, email, m, resumo: enviados.append((email, m)))
    painel.cfg.planos["teste"] = type(painel.cfg.planos["teste"])("Teste", 0, 2, 30, pessoas=2)
    assert painel.post("/api/equipe", json={"email": "leo@empresa.com.br"}).status_code == 200
    assert painel.post("/api/equipe", json={"email": "outra@empresa.com.br"}).status_code == 402
    assert enviados[0][0] == "leo@empresa.com.br"
    entrar(painel, "leo@empresa.com.br")
    assert painel.get(f"/api/painel/{painel.emp}").status_code == 404  # ainda não aceitou
    conta = painel.get("/api/equipe").json()["convites"][0]["conta"]
    assert painel.post("/api/equipe/aceitar", json={"conta": conta + 99}).status_code == 409
    assert painel.post("/api/equipe/aceitar", json={"conta": conta}).status_code == 200
    assert painel.get(f"/api/painel/{painel.emp}").status_code == 200
    assert painel.get("/api/eu").json()["usuario"]["email"] == "leo@empresa.com.br"
    assert painel.post("/api/equipe", json={"email": "x@y.com"}).status_code == 403
    assert painel.delete(f"/api/empresas/{painel.emp}").status_code == 403 and painel.delete("/api/conta").status_code == 409
    entrar(painel)
    painel.delete("/api/equipe/leo@empresa.com.br")
    entrar(painel, "leo@empresa.com.br")
    assert painel.get(f"/api/painel/{painel.emp}").status_code == 404


def test_data_da_disputa():
    from papero_licita.gestao import data_da_disputa as f

    r = lambda edital, pncp: f({"sessao": edital or pncp, "propostas": pncp, "data_do_edital": bool(edital)}, HOJE)
    assert r("2027-01-10", "2027-01-10") == ("2027-01-10", "Sessão em", None)
    assert r("", "2027-01-10") == ("2027-01-10", "Propostas até", None)
    assert r("2027-01-10", "2027-01-08") == ("2027-01-08", "Propostas até", "2027-01-10")  # as duas por vir: a mais cedo
    assert r("2026-12-10", "2027-02-15") == ("2027-02-15", "Propostas até", "2026-12-10")  # adiada no PNCP
    assert r("", "") == (None, "", None)


def test_so_a_data_mudou_e_a_analise_acompanha(painel, monkeypatch):
    estado = {"dados": {"objetoCompra": "Limpeza", "dataEncerramentoProposta": "2099-01-10T09:00:00"}, "arquivos": {"edital.pdf": edital()}}
    falso_pncp(monkeypatch, estado)
    painel.post("/api/lote", json={"texto": "11222333000181/2026/5", "empresa": painel.emp})
    x = esperar(painel)
    estado["dados"]["dataEncerramentoProposta"] = "2099-03-20T09:00:00"
    assert painel.post(f"/api/licitacoes/{x['id']}/conferir").json()["mudou"]
    assert "2099-03-20" in (esperar(painel)["sessao"], esperar(painel)["outra_data"])


def esperar(painel):
    for _ in range(300):
        x = painel.get(f"/api/empresas/{painel.emp}/licitacoes").json()["licitacoes"][0]
        if x["estado"] == "pronta":
            return x
        time.sleep(0.05)
    raise AssertionError(x)


def falso_pncp(monkeypatch, estado):
    """PNCP de mentira: `estado` guarda os dados da contratação e os arquivos."""
    from papero_licita import pncp

    monkeypatch.setattr(pncp, "consultar", lambda t: (estado["dados"], [{"sequencialDocumento": n, "titulo": k, "dataPublicacaoPncp": "2026-12-01"} for n, k in enumerate(estado["arquivos"], 1)]))

    def baixar(texto, destino, limite=0):
        destino.mkdir(parents=True, exist_ok=True)
        d, l = pncp.consultar(texto)
        for n, (k, b) in enumerate(estado["arquivos"].items()):
            (destino / f"{n:02}_{k}").write_bytes(b)
        (destino / "processo.json").write_text(json.dumps({"contratacao": d, "arquivos": l}))
        return len(l)

    monkeypatch.setattr(pncp, "baixar", baixar)


def test_lote_e_retificacao(painel, monkeypatch):
    from papero_licita.web import correio

    estado = {"dados": {"objetoCompra": "Limpeza", "situacaoCompraNome": "Divulgada", "dataEncerramentoProposta": "2099-01-10T09:00:00", "valorTotalEstimado": 10.0}, "arquivos": {"edital.pdf": edital()}}
    falso_pncp(monkeypatch, estado)
    texto = "veja https://pncp.gov.br/app/editais/11222333000181/2026/5 e de novo 11222333000181-1-000005/2026"
    r = painel.post("/api/lote", json={"texto": texto, "empresa": painel.emp}).json()
    assert (r["novas"], r["total"]) == (1, 1)
    for _ in range(300):
        x = painel.get(f"/api/empresas/{painel.emp}/licitacoes").json()["licitacoes"]
        if x[0]["estado"] == "pronta":
            break
        time.sleep(0.05)
    i = x[0]["id"]
    assert x[0]["cruzado"]["fgts"]["situacao"] == "falta" and x[0]["acompanha"]
    assert painel.post("/api/lote", json={"texto": texto}).json().items() >= {"novas": 0, "repetidas": 1, "sem_saldo": False, "total": 1}.items()
    assert painel.post(f"/api/licitacoes/{i}/conferir").json() == {"mudou": []}
    # retificação: muda a data e troca o arquivo
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=11)
    pdf.multi_cell(0, 8, "8. DA HABILITACAO\n8.1. O licitante devera apresentar certidao negativa de debitos trabalhistas (CNDT).")
    estado["dados"] = {**estado["dados"], "dataEncerramentoProposta": "2099-02-15T09:00:00"}
    estado["arquivos"] = {"edital_retificado.pdf": bytes(pdf.output())}
    m = painel.post(f"/api/licitacoes/{i}/conferir").json()["mudou"]
    assert "Fim das propostas: de 10/01/2099 às 09:00 para 15/02/2099 às 09:00" in m and any("retificado" in t for t in m)
    rel = painel.get(f"/api/analises/{i}/relatorio").json()
    assert any(e["tipo"] == "cndt" for e in rel["exigencias"]) and len(rel["documentos"]) == 2  # a versão velha ficou guardada
    assert painel.post(f"/api/licitacoes/{i}/conferir").json() == {"mudou": []}  # não avisa duas vezes
    n = painel.get(f"/api/painel/{painel.emp}").json()["novidades"]
    assert len(n) == 1 and "15/02/2099" in n[0]["texto"]
    enviados = []
    monkeypatch.setattr(correio, "_enviar", lambda cfg, email, m, resumo: enviados.append(m))
    painel.app_.state.vigia._emails()
    painel.app_.state.vigia._emails()
    assert len(enviados) == 1 and f"/a/{i}" in enviados[0].get_content()


def test_releitura_que_falha_mantem_a_anterior(painel, monkeypatch):
    estado = {"dados": {"objetoCompra": "Limpeza", "dataEncerramentoProposta": "2099-01-10T09:00:00"}, "arquivos": {"edital.pdf": edital()}}
    falso_pncp(monkeypatch, estado)
    painel.post("/api/lote", json={"texto": "11222333000181/2026/5", "empresa": painel.emp})
    for _ in range(300):
        x = painel.get(f"/api/empresas/{painel.emp}/licitacoes").json()["licitacoes"]
        if x[0]["estado"] == "pronta":
            break
        time.sleep(0.05)
    i = x[0]["id"]
    antes = painel.get(f"/api/analises/{i}/relatorio").json()
    estado["arquivos"] = {"novo.pdf": b"isto nao e um pdf"}
    assert painel.post(f"/api/licitacoes/{i}/conferir").json()["mudou"]
    assert painel.get(f"/api/analises/{i}/relatorio").json()["exigencias"] == antes["exigencias"]
    assert re.search("não foi possível reler|relidos", painel.get(f"/api/painel/{painel.emp}").json()["novidades"][0]["texto"], re.I)


def test_pncp_fora_do_ar_e_dito_e_tentado_de_novo(painel, monkeypatch):
    v = painel.app_.state.vigia
    monkeypatch.setattr(v.indice, "termos", lambda c, validade=0: (None, 0.0))
    with v.banco.abre() as b:
        b.execute("update carteira set termos=null, termos_em=0")
    v._sincronizar(painel.emp)
    p = painel.get(f"/api/painel/{painel.emp}").json()
    assert p["sem_conferir"] == 2 and time.time() - p["empresa"]["lida"] > 18 * 3600
    monkeypatch.setattr(v.indice, "termos", lambda c, validade=0: ([], time.time()))
    v._sincronizar(painel.emp)
    p = painel.get(f"/api/painel/{painel.emp}").json()
    assert p["sem_conferir"] == 0 and time.time() - p["empresa"]["lida"] < 60


def test_conferencia_que_acaba_durante_a_leitura_nao_deixa_a_tela_parada(painel, monkeypatch):
    v = painel.app_.state.vigia
    v._em_curso[painel.emp] = {"feitos": 1, "total": 2}
    g = v.g
    antes = g.contratos
    monkeypatch.setattr(g, "contratos", lambda e, dia=None: (v._em_curso.pop(e, None), antes(e, dia))[1])
    assert painel.get(f"/api/painel/{painel.emp}").json()["empresa"]["progresso"]


def test_radar_na_api(painel, monkeypatch):
    v = painel.app_.state.vigia
    v.indice.guardar([registro(50, niFornecedor="22333444000181", objetoContrato="Limpeza predial", dataVigenciaFim=(HOJE_REAL + timedelta(60)).isoformat(), dataVigenciaInicio=(HOJE_REAL - timedelta(300)).isoformat())])
    monkeypatch.setattr(v, "conferir_radar", lambda *a: None)
    u = f"/api/empresas/{painel.emp}/radar"
    r = painel.get(u).json()  # a busca já vem montada pelos contratos da empresa
    assert r["montada"] == "contratos" and r["busca"]["palavras"] and r["total"] == 1
    assert painel.put(u, json={"palavras": ["limpeza"], "ufs": []}).status_code == 200
    r = painel.get(u).json()
    assert r["total"] == 1 and not r["itens"][0]["conferido"] and not r["itens"][0]["segue"]
    assert painel.put(u, json={"seguir": r["itens"][0]["controle"], "sim": True}).status_code == 200
    assert painel.get(u).json()["itens"][0]["segue"] and painel.get(u).json()["busca"]["palavras"] == ["limpeza"]
    assert any(i["tipo"] == "radar" for i in painel.get(f"/api/painel/{painel.emp}").json()["agenda"])
    assert painel.put(u, json={"seguir": "nada", "sim": True}).status_code == 404
    entrar(painel, "bia@outra.com.br")
    assert painel.get(u).status_code == 404 and painel.put(u, json={"palavras": ["x"]}).status_code == 404


def test_busca_montada_nao_passa_por_cima_da_pessoa(painel, monkeypatch):
    v = painel.app_.state.vigia
    monkeypatch.setattr(v, "conferir_radar", lambda *a: None)
    u = f"/api/empresas/{painel.emp}/radar"
    assert painel.get(u).json()["montada"] == "contratos"
    painel.put(u, json={"palavras": ["portaria"], "ufs": ["GO"]})
    r = painel.get(u).json()
    assert r["busca"]["palavras"] == ["portaria"] and not r["montada"]
    assert painel.post(u + "/montar").json()["palavras"] != ["portaria"]
    assert painel.get(u).json()["montada"] == "contratos"


def test_busca_de_quem_nao_tem_contrato_vem_da_receita(painel, monkeypatch):
    v = painel.app_.state.vigia
    monkeypatch.setattr(v, "conferir_radar", lambda *a: None)
    pedidos = []
    monkeypatch.setattr(cadastro, "buscar", lambda n: pedidos.append(n) or {"uf": "GO", "atividades": ["Limpeza em prédios e em domicílios"]})
    v.indice.guardar([registro(60 + i, niFornecedor="22333444000181", objetoContrato="Serviço de limpeza predial", dataVigenciaFim=(HOJE_REAL + timedelta(60)).isoformat()) for i in range(5)])
    painel.delete(f"/api/empresas/{painel.emp}")
    e = painel.post("/api/empresas", json={"cnpj": "44.555.666/0001-81"})
    r = painel.get(f"/api/empresas/{e.json()['id']}/radar").json()
    assert r["montada"] == "receita" and r["busca"]["ufs"] == ["GO"] and r["busca"]["palavras"]
    painel.get(f"/api/empresas/{e.json()['id']}/radar")
    assert len(pedidos) == 1


def test_data_do_orcamento_vem_do_edital(painel, monkeypatch):
    from papero_licita import orcamento

    p = ["Os preços são fixos e irreajustáveis no prazo de um ano contado da data do\r\norçamento estimado, em 05/01/2026.", "Data-base da categoria: 01/05/2025. Orçamento sigiloso: não. Data e hora: 02/02/2026."]
    le = lambda *t, ate=date(2026, 2, 10): orcamento.na_pagina([("edital.pdf", 7 + i, x) for i, x in enumerate(t)], ate)
    r = le(*p)
    assert r["data"] == "2026-01-05" and r["pagina"] == 7 and "orçamento estimado" in r["trecho"]
    assert le(*p, ate=date(2026, 1, 1)) is None  # depois da assinatura: erro de digitação
    assert le(*p, "Reajuste contado da data do orçamento estimado, em 05/11/2025.") is None  # duas datas: a pessoa confere
    assert le(*p, "Reajuste contado da data do orçamento estimado, em 20 de janeiro de 2026.")["data"] == "2026-01-20"  # mesmo mês, mesmo índice

    v, pedidos = painel.app_.state.vigia, []
    monkeypatch.setattr(orcamento, "procurar", lambda compra, ate: pedidos.append(compra) or r)
    c = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"][0]
    v.indice.guardar([registro(k, numeroControlePncpCompra="00000000000191-1-000009/2026") for k in (1, 2)])
    u = f"/api/contratos/{c['id']}/reajuste"
    assert painel.get(u).json()["de_onde"] in ("assinatura do contrato", "data do orçamento, lida no edital")
    for _ in range(100):
        if not v._no_edital:
            break
        time.sleep(0.02)
    x = painel.get(u).json()
    assert x["de"] == "2026-01-05" and x["de_onde"] == "data do orçamento, lida no edital" and x["orcamento"]["pagina"] == 7 and not x["procurando"]
    assert pedidos == ["00000000000191-1-000009/2026"]
    painel.put(f"/api/contratos/{c['id']}", json={"reajuste": "2026-02-01"})
    assert painel.get(u).json()["de"] == "2026-02-01"


def test_reajuste_na_api(painel, monkeypatch):
    from decimal import Decimal

    from papero_licita import reajuste

    monkeypatch.setattr(reajuste, "serie", lambda i, g: {f"{a}-{m:02}": Decimal("0.5") for a in range(2020, 2040) for m in range(1, 13)})
    c = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"][0]["id"]
    u = f"/api/contratos/{c}/reajuste"
    assert painel.get(u).json()["motivo"] == "indice"
    r = painel.get(u, params={"indice": "IPCA", "de": (HOJE_REAL - timedelta(400)).isoformat(), "valor": "1000"}).json()
    assert r["anos"] == 1 and round(r["percentual"], 2) == 6.17 and r["novo"] == 1061.68
    assert painel.get(u, params={"indice": "XYZ"}).status_code == 400 and painel.get(u, params={"indice": "IPCA", "valor": "nan"}).status_code == 400
    entrar(painel, "bia@outra.com.br")
    assert painel.get(u).status_code == 404
