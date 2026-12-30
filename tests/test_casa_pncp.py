"""O contrato enviado em PDF e o mesmo contrato no PNCP."""

import time

import pytest
from test_atestados_mercado import pdf
from test_empresa import painel, registro  # noqa: F401
from test_pedidos_balanco import edital
from test_web import entrar, site  # noqa: F401

from papero_licita.casa_pncp import _numero, achar
from papero_licita.contrato_lido import ficha
from papero_licita.contratos import Indice

ALFA, ORGAO, VIZINHO = "11222333000181", "99888777000100", "88777666000100"
FICHA = {"orgao": "MUNICIPIO DE PEDRA CLARA", "numero": "45/2026", "valor": 480000.0, "assinatura": "2026-02-10", "inicio": None, "fim": None, "cnpjs": [ORGAO, ALFA]}


def no_indice(n, orgao=ORGAO, nome="MUNICIPIO DE PEDRA CLARA", cidade="Pedra Clara", **k):
    return registro(n, **{"numeroControlePNCP": f"{orgao}-2-00000{n}/2026", "orgaoEntidade": {"cnpj": orgao, "razaoSocial": nome}, "unidadeOrgao": {"municipioNome": cidade, "ufSigla": "GO"}, "numeroContratoEmpenho": "45/2026", "valorGlobal": 480000.0, **k})


@pytest.fixture
def indice(tmp_path):
    return Indice(tmp_path / "c.db")


def test_numero_do_contrato():
    assert _numero("Contrato nº 007/2025") == _numero("7/2025") == _numero("00007/25") and _numero("sem número") is None


def test_acha_o_mesmo_contrato(indice):
    indice.guardar([no_indice(1), no_indice(2, numeroContratoEmpenho="46/2026", valorGlobal=9000.0, dataAssinatura="2026-08-10")])
    assert achar(FICHA, indice)["fim"] == "2027-02-10"
    assert achar({**FICHA, "cnpjs": [ORGAO]}, indice) is None  # sem o fornecedor no arquivo
    assert achar({**FICHA, "numero": "99/2026", "valor": 5.0}, indice) is None  # é outro contrato do mesmo par


def test_contratos_iguais_com_dois_orgaos(indice):
    indice.guardar([no_indice(1, VIZINHO, "MUNICIPIO DE SERRA AZUL", "Serra Azul")])
    assert achar(FICHA, indice) is None  # mesmo número, valor e dia, mas o órgão é outro
    indice.guardar([no_indice(2)])
    assert achar(FICHA, indice)["orgao_cnpj"] == ORGAO


def test_empate(indice):
    indice.guardar([no_indice(1), no_indice(2)])
    assert achar(FICHA, indice)  # publicado duas vezes, com os mesmos dados
    indice.guardar([no_indice(3, dataVigenciaFim="2028-02-10")])
    assert achar(FICHA, indice) is None  # não dá para saber qual é


def test_arquivo_completado_pelo_pncp(painel):  # noqa: F811
    corpo = pdf(f"CONTRATO N 45/2026 QUE ENTRE SI CELEBRAM O MUNICIPIO DE PEDRA CLARA, CNPJ 99.888.777/0001-00, E A EMPRESA ALFA LTDA, CNPJ 11.222.333/0001-81\n\nO valor total da contratação é de R$ 480.000,00.\n\nO prazo de vigência é de 12 meses, contados da ordem de serviço.")

    def le():
        i = painel.post(f"/api/empresas/{painel.emp}/contrato-arquivo", content=corpo, headers={"X-Nome": "contrato.pdf"}).json()["id"]
        for _ in range(300):
            x = painel.get(f"/api/leituras/{i}").json()
            if x["estado"] in ("pronta", "falhou"):
                return i, x
            time.sleep(0.1)

    i, x = le()
    assert x["estado"] == "pronta" and not x["ficha"]["fim"] and x["pncp"] is None
    v = painel.app_.state.vigia
    v.indice.guardar([no_indice(5)])
    p = painel.get(f"/api/leituras/{i}").json()["pncp"]
    assert p["fim"] == "2027-02-10" and p["valor"] == 480000 and p["link"].endswith(f"/{ORGAO}/2026/5") and p["na_lista"] is None
    v.g.guardar_contratos(painel.emp, v.indice.do_fornecedor(ALFA))
    assert painel.get(f"/api/leituras/{i}").json()["pncp"]["na_lista"]
    entrar(painel, "bia@outra.com.br")
    assert painel.get(f"/api/leituras/{i}").status_code == 404


@pytest.mark.parametrize(
    ("texto", "fim"),
    [
        ("O contrato vigorará da assinatura até 30 de dezembro do corrente ano.", "2026-12-30"),
        ("A vigência do contrato será da assinatura até o final do corrente ano.", "2026-12-31"),
        ("O prazo de vigência é de 12 meses, contados da assinatura. Certificado de Regularidade do FGTS válido de 01/02/2026 a 02/03/2026.", "2027-02-10"),
        ("O prazo de vigência se iniciará com a assinatura do contrato e se encerrará no dia 15 de novembro de 2026.", "2026-11-15"),
        ("A vigência deste contrato não ultrapassa o último dia do exercício financeiro no qual ele foi celebrado.", "2026-12-31"),
        ("A vigência deste instrumento iniciará na data de sua assinatura, extinguindo-se em 19/11/2026.", "2026-11-19"),
        ("O contrato terá início no dia 10/02/2026, a vigência com vencimento no dia 15/06/2026.", "2026-06-15"),
        ("O contrato terá vigência de 15 dias, contados da sua assinatura.", "2026-02-25"),
        ("O prazo para a execução dos serviços será de 12 (doze) meses, contado da data de assinatura deste contrato.", "2027-02-10"),
        ("O contrato terá vigência por prazo indeterminado.", None),
        ("Caso a vigência ultrapasse 12 (doze) meses, os preços poderão ser reajustados.", None),
        ("O impedimento de licitar vigorará pelo prazo de 3 anos.", None),
    ],
)
def test_prazo_lido(texto, fim):
    f = ficha([edital("CONTRATO Nº 45/2026", texto, "Pedra Clara/GO, 10 de fevereiro de 2026.", tipo="outro")])
    assert f["assinatura"] == "2026-02-10" and f["fim"] == fim, f


def test_dois_prazos_no_mesmo_contrato():
    f = ficha([edital("CONTRATO Nº 45/2026", "O prazo de vigência é de 9 (nove) meses, contados da assinatura.", "DA VIGÊNCIA. O prazo de vigência do contrato será da assinatura até 30 de dezembro do corrente ano.", "Pedra Clara/GO, 29 de junho de 2026.", tipo="outro")])
    assert f["fim"] == "2027-03-29" and any("30/12/2026" in a for a in f["avisos"])


def test_cnpjs_do_arquivo():
    f = ficha([edital("CONTRATO Nº 45/2026", "CNPJ 99.888.777/0001-00 e CNPJ nº 11222333000181; telefone 11.222.333/0001-99", tipo="outro")])
    assert f["cnpjs"] == [ORGAO, ALFA]


def test_limite_da_lei_nao_e_o_valor():
    f = ficha([edital("CONTRATO Nº 45/2026", "O valor total estimado da contratação, baseado na estimativa anual, é de R$ 2.125.660,00 (dois milhões, cento e vinte e cinco mil, seiscentos e sessenta reais).", "Se o valor total da contratação for superior ao valor de R$ 10.000.000,00 (dez milhões de reais), haverá programa de integridade.", tipo="outro")])
    assert f["valor"] == 2125660


def test_clausula_e_tabela_com_totais_diferentes():
    def f(tabela):
        return ficha([edital("CONTRATO Nº 45/2026", f"Locação | mês | 12 | R$ 600,00 | R$ 7.200,00 | cópias | 2.000 | R$ 0,04 | R$ 80,00 | TOTAL R$ | R$ {tabela}", "O valor mensal da contratação é de R$ 600,00 (seiscentos reais), perfazendo o valor total de R$ 7.200,00 (sete mil e duzentos reais).", tipo="outro")])

    assert f("7.280,00")["valor"] == 7200 and any("7.280,00" in a for a in f("7.280,00")["avisos"])
    assert not any("em outro trecho" in a for a in f("7.200,00")["avisos"])


def test_valor_estimado_sem_extenso():
    f = ficha([edital("CONTRATO Nº 45/2026", "O valor estimado da contratação é de R$ 14.475,20.", tipo="outro")])
    assert f["valor"] == 14475.2 and any("estimado" in a for a in f["avisos"])


@pytest.mark.parametrize("prazo", ["6 (seis) meses", "180 (cento e oitenta) dias"])
def test_so_o_preco_do_mes(prazo):
    f = ficha([edital("CONTRATO Nº 45/2026", "O valor contratado, em conformidade com a proposta, será de R$ 1.000,00 (mil reais) por mês.", f"O prazo de vigência é de {prazo}, contados da assinatura.", "Pedra Clara/GO, 29 de junho de 2026.", tipo="outro")])
    assert f["valor"] == 6000 and any("R$ 1.000,00: multiplicamos por 6 meses" in a for a in f["avisos"])


def test_linha_de_total_da_tabela():
    f = ficha([edital("CONTRATO Nº 45/2026", "Locação | mensal | 12 | 630,00 | 7.560,00 | implantação | serviço | 1 | 680,40 | 680,40 | total global (12 meses + implantação e treinamento) | 8.240,40", tipo="outro")])
    assert f["valor"] == 8240.4 and any("confira" in a for a in f["avisos"])
    f = ficha([edital("CONTRATO Nº 45/2026", "Exame | valor total (R$) | 24,20 | 43,49 | 67,69 | 500 | angiorressonância | 268,75 | 0 | 268,75 | 150", tipo="outro")])
    assert f["valor"] is None
