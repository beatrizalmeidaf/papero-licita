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
    ("O prazo de vigência é de 1 (um) ano contado a partir da publicação do seu extrato.", "2026-06-17", "2027-06-17"),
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
    ("O prazo de vigência do contrato será de 60 (sessenta) dias, findando em 16 de agosto de 2026.", "2026-06-17", "2026-08-16"),
    ("O contrato tem vigência a partir da data de sua assinatura e finda-se em 31/12/2026.", "2026-06-17", "2026-12-31"),
    ("O contrato se inicia na data de sua assinatura; a vigência expira-se em 30/12/2026.", "2026-06-17", "2026-12-30"),
    ("A vigência deste contrato é até o dia 31/12/26.", "2026-06-17", "2026-12-31"),
    ("Data inicial: 20/06/2026 | Data final: 31/12/2026 | Publicação: 22/06/2026.", "2026-06-20", "2026-12-31"),
    ("O contrato vale até a entrega de todos os materiais.", "2026-06-17", None),
    ("O prazo de vigência da contratação é de 12 (doze) meses contados da emissão da ordem de serviço.", None, None),
    ("O prazo de vigência é de 12 (doze) meses, contados da publicação no Portal Nacional de Contratações Públicas.", "2026-06-17", "2027-06-17"),
    ("O prazo de vigência da contratação é de 90 (noventa) dias a mais do prazo previsto para a execução.", "2026-06-17", None),
])  # fmt: skip
def test_formas_de_dizer_a_vigencia(vigencia, inicio, fim):
    f = ficha(doc(CABECA, vigencia, "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026."))
    assert (f["inicio"], f["fim"]) == (inicio, fim)


def test_diario_oficial_junto_do_contrato_nao_troca_as_datas():
    """O arquivo costuma trazer a página do diário, com extratos de outros contratos."""
    f = ficha(doc(CABECA, "O objeto será entregue conforme o pedido.", "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026.",
                  "Extrato de contrato. Vigência: 02/03/2026 a 31/12/2026.", "Extrato de contrato. Vigência: 17/06/2026 a 17/06/2027."))  # fmt: skip
    assert (f["inicio"], f["fim"]) == ("2026-06-17", "2027-06-17")


def test_data_da_assinatura_em_campo():
    f = ficha(doc(CABECA, "Vigência: 12 (doze) meses. Data da assinatura: 03 de julho de 2026."))
    assert f["assinatura"] == "2026-07-03"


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


def test_carimbo_de_uma_assinatura_nao_e_a_data_do_fecho():
    um = "Lido e assinado pelas testemunhas. Documento assinado eletronicamente por {}, usuario externo, em {}, às 10:23, conforme horário oficial de Brasília."
    f = ficha(doc(CABECA, um.format("Fulana de Tal", "30/03/2026"), um.format("Beltrano de Tal", "27/03/2026")))
    assert f["assinatura"] == "2026-03-30" and any("a primeira é de 27/03/2026" in a for a in f["avisos"])


def test_ano_errado_no_fecho():
    fecho = "Lavrado em duas vias de igual teor. Pedra Clara - GO, 09 de março de 2025."
    f = ficha(doc(CABECA, "O prazo de vigência do contrato será de 09/03/2026 a 13/03/2026.", fecho))
    assert (f["assinatura"], f["inicio"], f["fim"]) == ("2026-03-09", "2026-03-09", "2026-03-13") and any("ano parece digitado errado" in a for a in f["avisos"])
    # doze meses a partir da data escrita é o caso comum: nada a corrigir
    f = ficha(doc(CABECA, "O prazo de vigência do contrato será de 09/03/2025 a 09/03/2026.", fecho))
    assert f["assinatura"] == "2025-03-09" and not any("digitado errado" in a for a in f["avisos"])


def test_aditivo_no_mesmo_arquivo_nao_troca_o_valor():
    f = ficha(doc(CABECA, "O valor do presente contrato é de R$ 49.176,00 (quarenta e nove mil, cento e setenta e seis reais).",
                  "Fica reajustado o valor total do contrato, passando a ser R$ 51.452,03 (cinquenta e um mil, quatrocentos e cinquenta e dois reais e três centavos)."))  # fmt: skip
    assert f["valor"] == 49176.0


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


FECHO = "Lavrado em duas vias de igual teor. Pedra Clara - GO, 17 de junho de 2026."


@pytest.mark.parametrize("t, fim, conta", [
    ("A vigência do presente contrato será determinada: até 10104t2027, considerada da data de sua assinatura.", "2027-04-10", None),
    ("A vigência do presente contrato será determinada: até o final do exercício financeiro de 2026.", "2026-12-31", None),
    ("O prazo de vigência está vinculado aos créditos, ou seja, até o dia 31 de dezembro do exercício financeiro correspondente.", "2026-12-31", None),
    ("O prazo de vigência da contratação é de 02 de junciro de 2028 a 30 de abril de 2027.", "2027-04-30", None),
    ("O presente contrato terá vigência da data de sua assinatura até 03 (três) eses, contado da data de assinatura do mesmo.", "2026-09-17", ("meses", 3)),
    ("O prazo de vigência deste contrato é aquele fixado no termo de referência, contado a partir de sua publicação no Portal Nacional, com encerramento em 07 (sete) meses.", "2027-01-17", ("meses", 7)),
    ("O prazo de vig6ncia da contratação será de 48 (quarenta e oito) meses, contados da data de publicagdo deste termo.", "2030-06-17", ("meses", 48)),
    ("O prazo de vigência começará a fluir do dia útil seguinte ao do recebimento da autorização de fornecimento, com duração de 180 (cento e oitenta) dias corridos.", None, ("dias", 180)),
    ("2.1. OO p prraazzoo d dee v viiggêênncciiaa d deessttee C Coonnttrraattoo é é o o d doo t teerrmmoo,, c coomm i inníícciioo n naa a assssiinnaattuurraa e encerramento em 24 d dee Março de 2027.", "2027-03-24", None),
])  # fmt: skip
def test_prazo_escrito_de_outro_jeito(t, fim, conta):
    f = ficha(doc(CABECA, t, FECHO))
    assert f["fim"] == fim
    assert conta is None or f[conta[0]] == conta[1]


@pytest.mark.parametrize("t, aviso", [
    ("O prazo de vigência deste contrato é da data de sua assinatura até noventa dias após o recebimento definitivo do objeto.", "90 dias depois do recebimento definitivo"),
    ("O prazo de vigência do contrato será fixado em 60 (sessenta) dias após o término do prazo de execução.", "60 dias"),
    ("O prazo de vigência estende-se da data de sua assinatura até o cumprimento integral das obrigações, com recebimento definitivo no prazo de até 90 (noventa) dias.", "até a conclusão do objeto"),
    ("O prazo de vigência deste instrumento é o prazo que for previsto no termo de referência.", "manda ver no termo de referência"),
    ("O prazo de vigência da contratação estará limitado à disponibilidade dos créditos orçamentários.", "créditos orçamentários"),
    ("O presente contrato terá vigência da data de sua assinatura até dia 31/12/2025.", "erro do próprio contrato"),
])  # fmt: skip
def test_sem_data_de_fim_diz_o_motivo(t, aviso):
    f = ficha(doc(CABECA, t, FECHO))
    assert f["fim"] is None and any(aviso in a for a in f["avisos"]), f["avisos"]


def test_prazo_da_apolice_nao_e_do_contrato():
    f = ficha(doc(CABECA, "A apólice deverá ter validade durante a vigência do contrato e por 30 (trinta) dias após o término da vigência contratual.", FECHO))
    assert f["fim"] is None and not any("30 dias" in a for a in f["avisos"])


@pytest.mark.parametrize("t, valor", [
    (["Tomografia de abdome total | R$ 551,25", "O valor estimado da presente contratação é de R$ 120.000,00 (cento e vinte mil reais), para fins de empenho."], 120000.0),
    (["Fica estabelecido o pagamento total de R$ 80.000,00 (oitenta mil reais) após o serviço.", "O valor global mencionado engloba os custos: cachê | R$ 4.800,00"], 80000.0),
    (["Veículo 145cv | 1,00 unid | R$ 500.800,00", "Total Lote 1 | x1 | R$ 500.800,00"], 500800.0),
    (["Lavagem e pintura das paredes | Materiais: R$ 48.300,00 | R$ 69.000,00 | Mão de obra: R$ 20.700,00"], 69000.0),
    (["Caminhão de sucção | 3.299,6666 | 49.494,9990", "pelo valor de R$ 3.299,6666 por diária"], 49495.0),
    (["Total: R$ 4.500,00", "Importa o presente contrato no valor global de R$ 22.5oo,oo"], 22500.0),
])  # fmt: skip
def test_valor_confirmado_por_duas_pistas(t, valor):
    assert ficha(doc(CABECA, *t))["valor"] == valor


def test_valor_sem_confirmacao_fica_em_branco():
    # dois lotes diferentes, e material + mão de obra que não fecham com nada escrito
    assert ficha(doc(CABECA, "Total Lote 1 | R$ 5.000,00", "Total Lote 2 | R$ 7.000,00"))["valor"] is None
    assert ficha(doc(CABECA, "Materiais: R$ 48.300,00 | R$ 70.000,00 | Mão de obra: R$ 20.700,00"))["valor"] is None


def test_letra_dobrada_nao_mexe_em_numero():
    from papero_licita.contrato_lido import _desdobra

    assert _desdobra("O p prraazzoo d doo c coonnttrraattoo lote 1 1.500,00 e 11 22") == "O prazo do contrato lote 1 1.500,00 e 11 22"
    assert _desdobra("O valor passa a 1.100,00") == "O valor passa a 1.100,00"


@pytest.mark.parametrize("t, valor", [
    ("O valor total do contrato é estimado em R$ 192.000,000 (cento e noventa e dois mil reais).", 192000.0),
    ("A contratante pagará a contratada o valor de R$ 253.000,00 (duzentos e cinquenta e três mil reais). O valor total do contrato deverá ser pago da seguinte forma: 50% após a assinatura do contrato que corresponde a R$ 126.500,00 (cento e vinte e seis mil e quinhentos reais) e 50% depois.", 253000.0),
    ("A contratante pagará o valor mensal de R$ 11.200,00 (onze mil e duzentos reais), totalizando o valor de R$ 134.400,00 (cento e trinta e quatro mil e quatrocentos reais).", 134400.0),
    ("O serviço será realizado no valor global de R$ 415.433'76 (quatrocentos e quinze mil, quatrocentos e trinta e três reais e setenta e seis centavos).", 415433.76),
    ("O valor total da contratação é de R$ 96898.05.", 96898.05),
])  # fmt: skip
def test_valor_da_amostra_nova(t, valor):
    assert ficha(doc(CABECA, t))["valor"] == valor


def test_prazo_de_execucao_nao_vira_vigencia():
    f = ficha(doc(CABECA, "A vigência do presente contrato será a partir da assinatura, devendo a contratada obedecer ao prazo definido. O prazo de execução do contrato é de 240 (duzentos e quarenta) dias corridos.", FECHO))
    assert f["fim"] is None


def test_prazo_do_contrato_sem_a_palavra_vigencia():
    assert ficha(doc(CABECA, "5.1. O prazo do presente contrato será de 12 (doze) meses, podendo ser prorrogado.", FECHO))["fim"] == "2027-06-17"


def test_lista_de_quem_assinou_vale_o_ultimo():
    f = ficha(doc(CABECA, "O prazo de vigência é de 12 (doze) meses, contados da assinatura.", "Este documento foi assinado por: Fulana de Tal | 19/06/2026 19:53:24 Beltrano Reis | 19/06/2026 20:11:46 Sicrana Dias | 23/06/2026 13:57:44"))
    assert str(f["assinatura"])[:10] == "2026-06-23"
    # a hora em que o arquivo foi impresso não é assinatura
    f = ficha(doc(CABECA, "Documento assinado eletronicamente por Fulana de Tal, em 19/06/2026, às 19:53. Impresso em 30/06/2026 08:00:01"))
    assert str(f["assinatura"])[:10] == "2026-06-19"


def test_campo_unico_da_assinatura_vence_a_data_da_publicacao():
    f = ficha(doc(CABECA, "Vigência: 12 (doze) meses. Data da assinatura: 01/06/2026. Signatários: Fulano (contratante) e Beltrana (contratada).", "Pedra Clara/GO, 17 de junho de 2026. Extrato do contrato nº 13/2026"))
    assert str(f["assinatura"])[:10] == "2026-06-01"


def test_prazo_contado_da_publicacao_avisa_que_e_estimado():
    """A publicação vem depois da assinatura: contar da assinatura nunca dá prazo maior que o real, e a tela diz isso."""
    f = ficha(doc(CABECA, "O prazo de vigência é de 12 (doze) meses, contados da publicação no Portal Nacional de Contratações Públicas.", FECHO))
    assert (f["inicio"], f["fim"]) == ("2026-06-17", "2027-06-17") and any("Troque o início pela data da publicação" in a for a in f["avisos"])


@pytest.mark.parametrize("fecho, data", [
    # o modelo da AGU acaba em "Lei nº 14.133/2021", sem ponto antes da cidade
    ("Os litígios que não puderem ser compostos pela conciliação, conforme art. 92, §1º, da Lei nº 14.133/2021 Pedra Clara - GO, 12 de agosto de 2026. Prefeitura Municipal de Pedra Clara", "2026-08-12"),
    ("Assinam na presença das testemunhas abaixo. Livramento de Nossa Senhora, 22 de maio de 2026. Contratante", "2026-05-22"),
    ("Lavrado em duas vias de igual teor. Pedra Clara - GO, segunda-feira, 12 de maio de 2025. Município de Pedra Clara", "2025-05-12"),
    ("Diário Oficial Eletrônico. Pedra Clara - GO, segunda-feira, 24 de novembro de 2025. Ano VII, edição 1171. Contratante", None),
    ("O fornecimento será feito no prazo estabelecido, assinado o contrato. 11.1.20 - efetuar a entrega.", None),
])  # fmt: skip
def test_fecho_do_contrato(fecho, data):
    assert ficha(doc(CABECA, fecho))["assinatura"] == data


def test_vigencia_ate_um_ano_depois_nao_troca_o_ano_da_assinatura():
    f = ficha(doc(CABECA, "Data de assinatura: 19/08/2025. Data de vigência: 19/08/2026 Pedra Clara - GO, 19 de agosto de 2025."))
    assert f["assinatura"] == "2025-08-19"


def test_aditivo_em_outro_arquivo_nao_troca_as_datas():
    c = doc(CABECA, *[f"CLÁUSULA {n}. As partes cumprem o combinado." for n in range(1, 7)], "O prazo de vigência é de 12 (doze) meses, contados da assinatura. A CONTRATANTE fiscaliza.", FECHO)
    a = doc("PRIMEIRO TERMO ADITIVO AO CONTRATO Nº 20/2026", "Fica prorrogada a vigência do contrato no período de 17/06/2027 a 17/06/2028.", "Pedra Clara - GO, 10 de junho de 2026. Contratante")
    f = ficha(c + a)
    assert (f["assinatura"], f["inicio"], f["fim"]) == ("2026-06-17", "2026-06-17", "2027-06-17")


def test_nota_de_empenho_usa_a_data_de_emissao():
    f = ficha(doc("NOTA DE EMPENHO 9232/2026", "Data de emissão: 12/06/2026 | tipo ordinário | valor: 2.833,00"))
    assert (f["assinatura"], f["valor"]) == ("2026-06-12", 2833.0) and any("nota de empenho" in a for a in f["avisos"])


@pytest.mark.parametrize("t, valor", [
    ("O valor total do presente contrato é de R$ 6250,00 (seis mil, duzentos e cinquenta reais).", 6250.0),
    ("O valor total deste contrato é de R$ 1.289,00 (um mil, duzentos e oitenta e nove reais) mensais, perfazendo o valor total anual de 15.468,00 (quinze mil, quatrocentos e sessenta e oito reais).", 15468.0),
    ("O custo estimado total da contratação é de R$ 967.095,24 (novecentos e sessenta e sete mil, noventa e cinco reais e vinte e quatro centavos). O valor total da contratação é de R$ 4.250,00 (quatro mil, duzentos e cinquenta reais).", 4250.0),
    ("Item | hora | 600 | 200,00 | 120.000,00 Item | hora | 500 | 245,00 | 122.500,00 Total | geral: | 242.500,00", 242500.0),
])  # fmt: skip
def test_valor_do_contrato_em_outras_formas(t, valor):
    assert ficha(doc(CABECA, t))["valor"] == valor


def test_prazo_com_letra_no_lugar_do_numero():
    assert ficha(doc(CABECA, "O prazo de vigência da contratação é de i2 (doze) meses contados da assinatura.", FECHO))["fim"] == "2027-06-17"


@pytest.mark.parametrize("t, valor, avisa", [
    # dois lotes no quadro: o contrato é a soma, e a tela diz isso
    ("Valor total do lote 1: R$ 10.000,00 (dez mil reais). Valor total do lote 2: R$ 5.500,00 (cinco mil e quinhentos reais).", 15500.0, "soma dos 2 lotes"),
    ("Valor total para 12 (doze) meses: R$ 20.000,00. Valor total para 30 (trinta) meses: R$ 50.000,00. Valor total do contrato: R$ 20.000,00 (vinte mil reais)", 50000.0, "usamos o de 30 meses"),
    # centavos ilegíveis na digitalização: o extenso diz quais são
    ("O valor total da contratação é de R$ 336.367,so (trezentos e trinta e seis mil, trezentos e sessenta e sete reais e cinquenta centavos).", 336367.5, ""),
    ("O valor total do contrato é de R$ 60.000,00 (sessenta mil reais). Valor total global: R$ 81.133,33", 60000.0, "mais de um valor total"),
    ("Item | cadeira | 10 | R$ 250,00 Total: R$ 2.500,00", 2500.0, "uma vez só"),
])  # fmt: skip
def test_valor_com_duvida_diz_qual(t, valor, avisa):
    f = ficha(doc(CABECA, t))
    assert f["valor"] == valor
    assert any(avisa in a for a in f["duvidas"].get("valor", [])) if avisa else "valor" not in f["duvidas"]


def test_extenso_com_letra_trocada_confirma_mas_nao_nega():
    um, outro = (ficha(doc(CABECA, f"Total: R$ {v} (quarcnta rnil, sctcccntos c dozc rcais c scsscnta c quatro ccntavos)")) for v in ("40.712,64", "40.721,64"))
    assert "valor" not in um["duvidas"] and not any("por extenso: confira qual vale" in a for a in outro["avisos"])


def test_certidao_e_entrega_nao_sao_vigencia():
    f = ficha(doc(CABECA, "Comprovar a regularidade durante a vigência. Certidão válida até 11/10/2026. O prazo, vigência e prorrogação: o prazo de entrega do objeto será até o dia 03 de dezembro de 2026.", FECHO))
    assert f["fim"] is None


def test_fim_contado_da_assinatura_pede_conferencia_e_a_assinatura_nao():
    f = ficha(doc(CABECA, "O prazo de vigência é de 12 (doze) meses.", FECHO))
    assert f["fim"] == "2027-06-17" and "fim" in f["duvidas"] and "assinatura" not in f["duvidas"] and "assinatura" in f["notas"]
