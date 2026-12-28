"""Convenção coletiva e planilha de custos: o que sai delas para a repactuação."""

import pytest
from test_empresa import painel, site  # noqa: F401

from papero_licita import repactuacao as R
from papero_licita.modelo import Clausula, Documento


def doc(*linhas):
    return [Documento("a.pdf", "contrato", [Clausula(str(n), "a.pdf", t, pagina=1) for n, t in enumerate(linhas)], 1)]


CABECA = ("NÚMERO DE REGISTRO NO MTE: PI000099/2026 DATA DE REGISTRO: 20/02/2026 NÚMERO DA SOLICITAÇÃO: MR006144/2026",
          "As partes fixam a vigência da presente Convenção Coletiva de Trabalho no período de 01º de janeiro de 2026 a 31 de dezembro de 2026")  # fmt: skip


def test_convencao_com_um_aumento():
    r = R.ler_convencao(doc(*CABECA, "CLÁUSULA TERCEIRA - Os salários serão reajustados em 6,79% (seis e setenta e nove por cento)."))
    assert (r["registro"], r["desde"], [a["percentual"] for a in r["aumentos"]], r["avisos"]) == ("PI000099/2026", "2026-01-01", [6.79], [])


def test_convencao_com_mais_de_um_aumento_deixa_escolher():
    r = R.ler_convencao(doc(*CABECA, "Os vigilantes terão reajuste do salário de 5,02% a partir de 01/04/2026.", "Os demais terão reajuste do salário de 5,06%."))
    assert [(a["percentual"], a["desde"]) for a in r["aumentos"]] == [(5.02, "2026-04-01"), (5.06, None)] and "escolha" in r["avisos"][0]


@pytest.mark.parametrize("t", ["O vale alimentação terá reajuste de 8% sobre o salário.", "Multa de 10% do salário por descumprimento do reajuste.", "Adicional noturno de 20% sobre o salário reajustado."])
def test_percentual_de_outra_coisa_nao_vira_aumento(t):
    r = R.ler_convencao(doc(*CABECA, t))
    assert r["aumentos"] == [] and "não localizado" in r["avisos"][0]


def test_percentual_somado_a_outro_indice_avisa():
    r = R.ler_convencao(doc(*CABECA, "Será concedido reajuste salarial pela variação do INPC acrescido de 2% de ganho real sobre o valor praticado em 01/01/2024, que será somado ao percentual de 7,33%."))
    assert r["aumentos"][0]["somar"] and any("digite o total" in a for a in r["avisos"])


def quadro(total, *ms):
    return doc(*(f"{'ABCDE'[n]} | Módulo {n + 1} - parte {n + 1} | {m}" for n, m in enumerate(ms)), f"Subtotal (A + B + C + D + E) | {total}")


def test_planilha_so_vale_quando_os_modulos_somam():
    r = R.ler_planilha(quadro("4.000,00", "2.000,00", "1.200,00", "200,00", "400,00", "200,00"))
    assert (r["parte"], r["postos"]) == (95.0, 1)
    r = R.ler_planilha(quadro("4.500,00", "2.000,00", "1.200,00", "200,00", "400,00", "200,00"))
    assert r["parte"] is None and "não somam" in r["avisos"][0]
    assert R.ler_planilha(doc("Total | 10,00"))["parte"] is None


def test_rota_le_e_apaga(painel):  # noqa: F811
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=12)
    pdf.multi_cell(0, 8, "NUMERO DE REGISTRO NO MTE: PI000099/2026\nCLAUSULA TERCEIRA - Os salarios dos empregados serao reajustados em 6,79%.")
    r = painel.post("/api/repactuacao/convencao", content=bytes(pdf.output())).json()
    assert r["registro"] == "PI000099/2026" and r["aumentos"][0]["percentual"] == 6.79
    assert painel.post("/api/repactuacao/convencao", content=b"PK oi").status_code == 415
    assert painel.post("/api/repactuacao/outra", content=b"%PDF").status_code == 404
    painel.cookies.clear()
    assert painel.post("/api/repactuacao/convencao", content=b"%PDF").status_code == 401
