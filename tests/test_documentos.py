"""Formas de escrever contrato, convenção e planilha que já enganaram o leitor. Textos inventados, formatos reais."""

import random
from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest

from papero_licita import balanco, reajuste
from papero_licita import repactuacao as R
from papero_licita.contrato_lido import ficha
from papero_licita.modelo import Clausula, Documento


def doc(*linhas):
    return [Documento("a.pdf", "contrato", [Clausula(str(n), "a.pdf", t, pagina=1) for n, t in enumerate(linhas)], 1)]


LINHA = ("Quadro-Resumo do Custo por Empregado Valor (R$) Valor (R$) A Módulo 1 - Composição da Remuneração R$ 2.000,00 R$ 2.100,00 B Módulo 2 - Encargos e Benefícios R$ 1.500,00 R$ 1.575,00 "
         "C Módulo 3 - Provisão para Rescisão R$ 100,00 R$ 105,00 D Módulo 4 - Custo de Reposição R$ 200,00 R$ 210,00 E Módulo 5 - Insumos Diversos R$ 200,00 R$ 200,00 "
         "Subtotal (A+B+C+D+E) R$ 4.000,00 R$ 4.190,00 F Módulo 6 - Custos Indiretos, Tributos e Lucro R$ 900,00 R$ 942,75 Valor total por empregado R$ 4.900,00 R$ 5.132,75")  # fmt: skip


@pytest.mark.parametrize("linhas, postos, parte", [
    ((LINHA,), 2, (3800 / 4000 + 3990 / 4190) * 50),
    (("A | MÓDULO 1 - Composição | R$ 2.000,00", "B | MÓDULO 2 - Encargos | R$ 1.500,00", "C | MÓDULO 3 - Rescisão | R$ 100,00", "D | MÓDULO 4 - Reposição | R$ -", "E | MÓDULO 5 - Insumos | R$ 400,00", "SUB TOTAL A + B + C + D + E | R$ 4.000,00"), 1, 90),
    (("Item | Categoria | Módulo 1 - Remuneração | Módulo 2 - Encargos | Módulo 3 - Rescisão | Módulo 4 - Reposição | Módulo 5 - Insumos | Módulo 6 - Custos Indiretos | Total", "1 | Porteiro | 2.000,00 | 1.500,00 | 100,00 | 0,00 | 400,00 | 1.000,00 | 5.000,00"), 1, 90),
    (("VALOR TOTAL MENSAL POR POSTO", "Remuneração | 2.000,00 1.000,00", "Encargos e Benefícios | 1.500,00 700,00", "Rescisão | 100,00 50,00", "Reposição do Profissional Ausente | 200,00 50,00", "Insumos Diversos | 200,00 -", "CITL | 500,00 100,00", "Soma | 4.500,00 1.900,00"), 2, 97.5),
])  # fmt: skip
def test_quadro_resumo_em_quatro_disposicoes(linhas, postos, parte):
    r = R.ler_planilha(doc(*linhas))
    assert (r["postos"], r["parte"]) == (postos, round(parte, 2))


def test_quadro_que_nao_soma_continua_recusado():
    assert R.ler_planilha(doc(LINHA.replace("4.000,00", "4.100,00").replace("4.190,00", "4.290,00")))["parte"] is None


def aumentos(t):
    return [a["percentual"] for a in R.ler_convencao(doc(t))["aumentos"]]


def test_faixa_salarial_nao_escapa():
    t = "REAJUSTE SALARIAL O reajuste estipulado para a faixa de salários até R$ 5.700,00 será de 5,25% (cinco vírgula vinte e cinco por cento). Para a faixa acima de R$ 5.701,00, o reajuste será de 5,05% ambos aplicados a partir de 1º de setembro de 2025."
    assert aumentos(t) == [5.25, 5.05]


@pytest.mark.parametrize("t", [
    "O valor do desconto previsto será de até 2% (dois por cento) do salário corrigido de dezembro/2025 e até 2% (dois por cento) do salário corrigido de janeiro/2026.",
    "A empresa procederá aos descontos a título de contribuição assistencial sobre os salários já reajustados, quando do pagamento dos salários, no percentual de 2% (dois por cento) no mês seguinte.",
    "Ajustam que o impacto econômico das correções sobre o reajuste salarial, com os benefícios, perfaz o percentual de 7,32%.",
])  # fmt: skip
def test_desconto_e_impacto_nao_sao_aumento(t):
    assert aumentos(t) == []


def test_percentual_de_parte_dos_empregados_e_avisado():
    r = R.ler_convencao(doc("Para os demais empregados administrativos, o percentual de reajuste salarial será de 5,4%."))
    assert r["aumentos"][0]["parte"] and any("só para parte" in a for a in r["avisos"])


CABECA = "CONTRATO ADMINISTRATIVO Nº 20/2026, QUE FAZEM ENTRE SI O MUNICÍPIO DE PEDRA CLARA E A EMPRESA ALFA LTDA. O MUNICÍPIO DE PEDRA CLARA, inscrito no CNPJ sob o nº 05.133.863/0001-50, doravante denominado CONTRATANTE,"


@pytest.mark.parametrize("vigencia, inicio, fim", [
    ("CLÁUSULA SEGUNDA - VIGÊNCIA E PRORROGAÇÃO 2.1. O prazo de vigência da contratação é de 5 (cinco) anos contados de 20/05/2026, prorrogável.", "2026-05-20", "2031-05-20"),
    ("O prazo de vigência da contratação é de 12 (doze) meses contados do dia 04/01/2027, prorrogável.", "2027-01-04", "2028-01-04"),
    ("O prazo de vigência contratual será de doze meses, contado da assinatura do contrato.", "2026-06-17", "2027-06-17"),
    ("O prazo de vigência é de 12 (doze) meses, que será contado a partir da data fixada na ordem de início de serviços.", None, None),
    ("O prazo de vigência é de 1 (um) ano contado a partir da publicação do seu extrato.", None, None),
])  # fmt: skip
def test_vigencia_do_contrato(vigencia, inicio, fim):
    f = ficha(doc(CABECA, vigencia, "nos termos da Lei nº 14.133/21. Pedra Clara - GO, 17 de junho de 2026."))
    assert (f["numero"], f["assinatura"], f["inicio"], f["fim"]) == ("20/2026", "2026-06-17", inicio, fim)


def test_numero_do_contrato_nao_e_cnpj():
    assert ficha(doc("TERMO DE CONTRATO que celebram o Município de Pedra Clara, CNPJ nº 05.133.863/0001-50, doravante CONTRATANTE, e a empresa Alfa."))["numero"] is None


@pytest.mark.parametrize("t, valor", [
    ("CLÁUSULA TERCEIRA - DO VALOR E PREÇOS: O valor total deste contrato, a base do preço proposto, é de R$ 907.000,00. Consta do processo o valor global estimado de R$ 1.000.650,15.", 907000.0),
    ("VALOR TOTAL GLOBAL: R$ 84.406,60. Medição 5: preço global contratado | 100% R$ 21.101,65.", 84406.6),
    ("Dá-se como valor global para o presente contrato o valor de R$ 680.000,00 (seiscentos e oitenta mil reais).", 680000.0),
])  # fmt: skip
def test_valor_contratado_e_nao_o_estimado(t, valor):
    assert ficha(doc(CABECA, t))["valor"] == valor


def test_objeto_nao_vem_de_outra_clausula():
    f = ficha(doc(CABECA, "CLÁUSULA PRIMEIRA - DO OBJETO", "1.1. Contratação de empresa para limpeza e conservação dos prédios municipais, conforme o edital.", "O objeto será recebido consoante as disposições do artigo 140 da Lei 14.133/21 e demais normas."))
    assert f["objeto"].startswith("Contratação de empresa para limpeza")


def test_aditivo_e_avisado():
    assert any("aditivo" in a for a in ficha(doc("PRIMEIRO TERMO ADITIVO AO CONTRATO Nº 13/2026", CABECA))["avisos"])


def test_parcela_no_centavo_exato():
    """Contra frações exatas: em ponto flutuante, meio centavo caía para o lado errado."""
    sorte = random.Random(1)
    for _ in range(3000):
        c, m = sorte.randrange(1, 10**9), sorte.choice([1, 6, 12, 24, 60])
        x = Fraction(c, m)
        certo = int(x + Fraction(1, 2))
        assert reajuste.parcelas(c / 100, m, date(2026, 1, 1), date(2026, 3, 1), None)["mes"] == certo / 100


def test_reajuste_confere_com_apostilamento_publicado():
    """IPCA de 03/2024 a 02/2025, que um órgão federal escreveu como 5,058% num contrato de R$ 48.000,00."""
    m = dict(zip([f"2024-{k:02}" for k in range(3, 13)] + ["2025-01", "2025-02"], map(Decimal, "0.16 0.38 0.46 0.21 0.38 -0.02 0.44 0.56 0.39 0.52 0.16 1.31".split())))
    r = reajuste.conta(m, date(2024, 2, 1), 48000.0, date(2025, 2, 28))
    assert (round(r["percentual"], 3), r["novo"]) == (5.058, 50427.65)


def test_balanco_sem_passivo_nao_melhora_o_indice():
    i = balanco.indices({"ativo_circulante": 10.0, "ativo_total": 20.0, "passivo_circulante": 5.0})
    assert i == {"LG": None, "LC": 2.0, "SG": None, "EG": None}
    assert balanco.indices({"ativo_circulante": 10.0, "ativo_total": 20.0, "passivo_circulante": 5.0, "passivo_longo": 0.0})["LG"] == 2.0


def test_endividamento_arredonda_contra_a_empresa():
    assert [balanco.duas_casas("EG", x) for x in (0.50001, 0.5, 2.840018)] == [0.51, 0.5, 2.85] and balanco.duas_casas("LG", 0.99999) == 0.99


def test_prazo_da_apolice_nao_e_a_vigencia():
    r = ficha(doc("CLÁUSULA QUINTA. A apólice deverá ter vigência idêntica ao prazo do contrato, acrescido de 30 (trinta) dias para apuração.", "CLÁUSULA SEXTA. O prazo de vigência é de 12 (doze) meses, contados da assinatura.", "Goiânia/GO, 27 de fevereiro de 2026."))
    assert (r["meses"], r["fim"]) == (12, "2027-02-27")


def test_parecer_e_avisado():
    assert any("parecer" in a for a in ficha(doc("PARECER Nº 10/2026", "Trata-se de dispensa com valor total estimado de R$ 23.000.000,00."))["avisos"])


def test_milhar_trocado_pelo_ocr_so_vale_se_a_soma_fecha():
    r = R.ler_planilha(doc(LINHA.replace("R$ 1.500,00", "R$ 1,500,00")))
    assert (r["postos"], r["parte"]) == (2, round((3800 / 4000 + 3990 / 4190) * 50, 2))
    assert R.ler_planilha(doc(LINHA.replace("R$ 1.500,00", "R$ 1,900,00")))["postos"] == 1


def test_pdf_cortado_diz_o_que_fazer(tmp_path):
    from papero_licita.pacote import abrir
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.7\n1 0 obj\n<<" + b"x" * 500)
    assert "baixe o arquivo de novo" in abrir(tmp_path / "a.pdf")[0].erro


@pytest.mark.parametrize("vigencia, inicio, fim", [
    ("2.1. O prazo de vigência da contratação será até 12 de setembro de 2026, contado da data de assinatura.", "2026-06-17", "2026-09-12"),
    ("O contrato terá vigência até 31 de dezembro 2026, podendo ser prorrogado até o limite legal.", "2026-06-17", "2026-12-31"),
    ("A vigência terá término previsto para o dia 30/12/2027, com início a partir de 31/12/2026.", "2026-12-31", "2027-12-30"),
    ("O contrato vigerá pelo prazo de 12 (doze) meses, podendo ser prorrogado.", "2026-06-17", "2027-06-17"),
    ("A vigência será de 12 (doze) meses, observado o art. 105 da Lei nº 14.133, de 1º de abril de 2021.", "2026-06-17", "2027-06-17"),
    ("O início dos serviços será em até 05 (cinco) dias após a assinatura. O prazo de vigência do contrato será de 6 (seis) meses.", "2026-06-17", "2026-12-17"),
    ("O prazo de vigência é de 6 (seis) meses, contados da assinatura. Validade da certidão: de 25/11/2025 a 27/08/2026. Prazo de 25/11/2025 a 27/08/2026.", "2026-06-17", "2026-12-17"),
    ("O prazo de vigência é de 12 (doze) meses, contados da publicação no Portal Nacional de Contratações Públicas.", None, None),
    ("O prazo de vigência da contratação é de 90 (noventa) dias a mais do prazo previsto para a execução.", None, None),
])  # fmt: skip
def test_formas_de_dizer_a_vigencia(vigencia, inicio, fim):
    f = ficha(doc(CABECA, vigencia, "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026."))
    assert (f["inicio"], f["fim"]) == (inicio, fim)


def test_prazo_sem_inicio_volta_para_a_tela_calcular():
    f = ficha(doc(CABECA, "O prazo de vigência é de 1 (um) ano, contado da publicação do extrato."))
    assert f["meses"] == 12 and any("preencha a data de início" in a for a in f["avisos"])


@pytest.mark.parametrize("t, valor, aviso", [
    ("O valor total da contratação é de R$ 35.066,35 (trinta e cinco mil, sessenta e seis reais e trinta e cinco centavos).", 35066.35, None),
    ("O valor total da contratação é de R$ 35.066,35 (trinta e cinco mil, seiscentos e seis reais).", 35066.35, "por extenso"),
    ("VALOR TOTAL | 34.518,30", 34518.3, None),
    ("O valor da garantia, 5% do valor total do contrato, pelo valor de R$ 23.476,98. O valor global do contrato é de R$ 469.539,76.", 469539.76, None),
    ("O valor mensal do contrato é de R$ 65.314,87 (sessenta e cinco mil, trezentos e quatorze reais e oitenta e sete centavos). VALOR TOTAL (12 MESES) (R$) | R$ 783.778,44", 783778.44, None),
    ("A contratação terá o valor total a ser adquirido de R$ 34.518,30. O valor total da presente adesão perfaz R$ 696.723,14.", 34518.3, None),
    ("A CONTRATANTE pagará à CONTRATADA R$ 6.200,00 por mês, perfazendo o valor anual de R$ 74.400,00 (setenta e quatro mil e quatrocentos reais).", 74400.0, None),
    ("O valor total da contratação se dará em caso de êxito, equivalente a R$ 0,20 (vinte centavos) para cada R$ 1,00.", None, None),
])  # fmt: skip
def test_valor_total_no_meio_de_outros(t, valor, aviso):
    f = ficha(doc(CABECA, t))
    assert f["valor"] == valor and (aviso is None) == (not any("por extenso:" in a for a in f["avisos"]))


def test_por_extenso():
    from papero_licita.contrato_lido import por_extenso

    assert por_extenso("um milhao, oitocentos e sete mil, seiscentos e oitenta reais e quarenta e seis centavos") == 1807680.46
    assert por_extenso("cem mil reais") == 100000 and por_extenso("sei mil reais") is None


def test_assinatura_eletronica_e_data_escrita():
    fecho = "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026."
    carimbo = "Documento assinado eletronicamente por Fulana de Tal, Reitora, em 19/06/2026, às 05:21, conforme horário oficial de Brasília."
    f = ficha(doc(CABECA, fecho, carimbo))
    assert f["assinatura"] == "2026-06-17" and any("19/06/2026" in a for a in f["avisos"])
    assert ficha(doc(CABECA, carimbo))["assinatura"] == "2026-06-19"
    d = doc(CABECA)
    d[0].assinaturas = ["2026-06-18", "2026-06-22"]
    assert ficha(d)["assinatura"] == "2026-06-22"
    # a data do orçamento e a do empenho não são a da assinatura
    assert ficha(doc(CABECA, "Os preços são irreajustáveis por um ano contado da data do orçamento estimado, em 04/08/2025. Nota de empenho emitida em 20 de agosto de 2025."))["assinatura"] is None


def test_assinatura_digital_embutida_no_pdf():
    from papero_licita.pacote import assinaturas

    sig = lambda m: b"7 0 obj\n<</Type/Sig/Contents<00>/ByteRange[0 1 2 3]/M(D:" + m + b")>>\nendobj\n"
    assert assinaturas(b"%PDF-1.7\n" + sig(b"20260701013000Z") + sig(b"20260702090000-03'00'")) == ["2026-06-30", "2026-07-02"]
    assert assinaturas(b"%PDF-1.7\n1 0 obj\n<</Type/Annot/M(D:20260101000000Z)>>\nendobj") == []


def test_validade_do_produto_nao_e_vigencia():
    f = ficha(doc(CABECA, "Produto conforme as normas vigentes - RDC nº 429, de 8 de outubro de 2020. Validade: 12 meses.", "O recurso será analisado conforme a lei vigente no prazo de 90 (noventa) dias.",
                  "O contrato terá vigência até 31 de dezembro 2026.", "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026."))  # fmt: skip
    assert f["fim"] == "2026-12-31"


@pytest.mark.parametrize("t, valor", [
    ("O valor da contratação é de R$ 2.700,00 (dois mil e setecentos reais) por parcela. A importância correspondente ao valor global é de R$ 32.400,00 (trinta e dois mil e quatrocentos reais).", 32400.0),
    ("O valor total da contratação é de R$ 196,600,00.", 196600.0),
    ("O valor total deste contrato é de R$131.580, pago em doze vezes.", 131580.0),
])  # fmt: skip
def test_parcela_e_pontuacao_trocada(t, valor):
    assert ficha(doc(CABECA, t))["valor"] == valor


def test_parcela_nao_vira_segundo_total():
    f = ficha(doc(CABECA, "O valor total da contratação é de R$ 2.700,00 (dois mil e setecentos reais) por mês.", "O valor total da contratação é de R$ 32.400,00 (trinta e dois mil e quatrocentos reais)."))
    assert f["valor"] == 32400.0 and not any("mais de um valor" in a for a in f["avisos"])
    f = ficha(doc(CABECA, "O valor total da contratação é de R$ 25.000,00 (vinte e cinco mil reais).", "O valor total da contratação é de R$ 32.400,00 (trinta e dois mil e quatrocentos reais)."))
    assert any("mais de um valor" in a for a in f["avisos"])


def test_prazo_condicional_nao_e_vigencia():
    f = ficha(doc(CABECA, "O prazo de vigência do contrato será o equivalente ao prazo de entrega de 120 (cento e vinte) dias, contados a partir da data definida na ordem de fornecimento.",
                  "O contratado deverá comprovar programa de integridade se o prazo de vigência for igual ou superior a 180 (cento e oitenta) dias.", "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026."))  # fmt: skip
    assert f["dias"] == 120 and f["fim"] is None and any("ordem de fornecimento" in a for a in f["avisos"])


def test_vigencia_dois_pontos_data():
    f = ficha(doc(CABECA, "Vigência: 31 de dezembro de 2026.", "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026."))
    assert f["fim"] == "2026-12-31"
