"""Data da sessão e valor estimado escritos fora da frase de costume (achados no teste em massa)."""

import pytest

from papero_licita.modelo import Clausula, Documento
from papero_licita.relatorio import fatos_principais


def ler(*textos, tipo="edital"):
    fs = fatos_principais([Documento("e.pdf", tipo, [Clausula(f"c{i}", "e.pdf", t, pagina=1) for i, t in enumerate(textos)])])
    return {k: fs[k]["valor"] for k in ("sessao", "valor_total") if k in fs}


@pytest.mark.parametrize("textos,dia", [
    (["DATA DA SESSÃO PÚBLICA", "DIA 15/12/2025 ÀS 09:00 (HORÁRIO DE BRASÍLIA)"], "2025-12-15"),
    (["A abertura do certame será na data, hora e local abaixo:", "DATA: 13/08/2026. HORÁRIO: 10h"], "2026-08-13"),
    (["Data/hora para envio das propostas: a partir da disponibilização do edital, até as 07:59h do dia 26/03/2025"], "2025-03-26"),
    (["Início de propostas | Limite de impugnação | Final de propostas | Início da sessão", "03/11/2026 10:00 | 10/11/2026 23:59 | 13/11/2026 10:00 | 13/11/2026 10:01"], "2026-11-13"),
    (["Recebimento de propostas: início: 03/11/2026 às 18h término: 09/11/2026 às 8h20"], "2026-11-09"),
    (["Orçamento sigiloso. DATA DA SESSÃO PÚBLICA dia 16/06/2026 às 09:00h (horário de Brasília)"], "2026-06-16"),
    (["Período Oficial da Disputa : Das :08:30 às 10:30h de 10/11/2026"], "2026-11-10"),
    (["Data de | Abertura: 18/08/2026 | às 8:30, sítio | www.gov.br/compras"], "2026-08-18"),
    (["Abertura: 13/11/2026 00:01 → Encerramento: 30/11/2026 09:00"], "2026-11-30"),
    (["Recebimento das propostas até as 09h do dia 17/09/2026.", "Fica estabelecida nova data de abertura: 30/09/2026 horário: 08h30min"], "2026-09-30"),
    # o edital republicado vem no mesmo pacote que o antigo: vale a data mais nova
    (["Data da sessão: 20 de março de 2026, horário: 09:00h", "Data da sessão: 25 de março de 2026, horário: 09:00h"], "2026-03-25"),
    (["Data da sessão de 14/05/2025 | Horário da fase de lances: das 09h até 17h"], "2025-05-14"),
    # cartão do CNPJ da empresa que fez o projeto
    (["Data e horário sessão pública | data: 14/11/2026 horário: 09:00h", "Cadastro nacional da pessoa jurídica. Data de abertura 10/10/1978", "Cadastro nacional da pessoa jurídica. Data de abertura 02/09/1996"], "2026-11-14"),
    (["Período do credenciamento: de 23/06/2026 até 22/12/2026 no site"], "2026-12-22"),
    (["As inscrições acontecerão no período de 12 de julho de 2026 a 02 de agosto de 2026, nos dias úteis"], "2026-08-02"),
    (["Recebimento das propostas: 15:00 horas do dia 20/05/2026 até as 15:00 horas do dia 30/05/2026."], "2026-05-30"),
])  # fmt: skip
def test_sessao(textos, dia):
    assert ler(*textos)["sessao"] == dia


@pytest.mark.parametrize("texto", [
    "O prazo para impugnação termina às 23h59 do dia 10/11/2026.",
    "Conforme a Lei nº 14.133, publicada em 01/04/2021.",
    "Os esclarecimentos serão pedidos até 3 (três) dias antes da data designada para a realização do pregão, até o dia 10/07/2026, às 23h59.",
    "Pedido de esclarecimento até 3 dias úteis antes da data de abertura do certame, até as 23h59 do dia 10/11/2026.",
])  # fmt: skip
def test_data_que_nao_e_da_sessao(texto):
    assert "sessao" not in ler(texto)


@pytest.mark.parametrize("textos,valor", [
    (["A despesa total estimada da presente contratação é de R$ 414.944,18 (quatrocentos e quatorze mil)."], 414944.18),
    (["VALOR TOTAL DA CONTRATAÇÃO:", "715.150,56 (SETECENTOS E QUINZE MIL, CENTO E CINQUENTA REAIS)"], 715150.56),
    (["VALOR | TOTAL: | R$ 220.832,00"], 220832.0),
    # o preço do primeiro item não é o total, mesmo logo depois do cabeçalho
    (["ITEM | UN | QTD | DESCRIÇÃO | VALOR UNITÁRIO | VALOR TOTAL ESTIMADO (R$) 1 | CX | 650 | ÁCIDO 100 MG | R$ 40,00 | R$ 26.000,00", "O custo estimado total da contratação é de R$ 1.470.475,00."], 1470475.0),
    (["21.1 A estimativa de custo com a aquisição do presente objeto é de R$ 7.585.279,11 (sete milhões)."], 7585279.11),
    (["Contratação de serviços de pedreiro | hora | 25.000 | R$ 33,51 VALOR | TOTAL: R$ | 837.750,00"], 837750.0),
    # a soma das linhas confirma o total, com qualquer rótulo
    (["1 | caneta | 10 | 25,50 | 255,00 2 | papel | 20 | 30,00 | 600,00 3 | mesa | 2 | 450,00 | 900,00", "Totalizador do tipo referência | 1.755,00"], 1755.0),
    (["1 | massa asfáltica | sac | 1.000 | R$ 30,00 | R$ 30.000,00 VALOR TOTAL GERAL: | R$ 30.000,00"], 30000.0),
    (["Valor total da contratação R$ 48.233,22 (quarenta e oito mil, duzentos e trinta e três reais)", "O valor estimado total da contratação é de R$ 60.997,94"], 48233.22),
    (["2. Valor global máximo aceitável pela Administração R$ 10.593.889,33 (dez milhões, quinhentos mil)"], 10593889.33),
    (["1.2 O valor máximo para este pregão é de R$ 145.694,26 (cento e quarenta e cinco mil)"], 145694.26),
])  # fmt: skip
def test_valor(textos, valor):
    assert ler(*textos)["valor_total"] == valor


@pytest.mark.parametrize("texto", ["A multa será de R$ 5.000,00 (cinco mil reais).", "Patrimônio líquido mínimo de R$ 20.026.339,38 (vinte milhões).",
                                   "A garantia da proposta deverá ser apresentada no valor de R$ 10.042.496,30 (dez milhões).", "1% (um por cento) do valor estimado para a contratação, o que perfaz a importância de R$ 896.713,37."])  # fmt: skip
def test_valor_de_outra_coisa(texto):
    assert "valor_total" not in ler(texto)


def test_soma_dos_itens():
    from papero_licita.capa import soma_dos_itens

    # a linha em que a conta não fecha (7 x 3,00) fica fora
    assert soma_dos_itens("1 | caneta | 10 | 25,50 | 255,00 2 | papel | 20 | 30,00 | 600,00 3 | mesa | 7 | 3,00 | 22,00")[:2] == (855.0, 2)


def test_soma_vira_valor_so_quando_a_tabela_entra_inteira():
    linhas = "1 | caneta azul | un | 100 | R$ 25,50 | R$ 2.550,00 2 | papel A4 | cx | 20 | R$ 30,00 | R$ 600,00 3 | mesa | un | 7 | R$ 300,00 | R$ 2.100,00"
    d = Documento("e.pdf", "edital", [Clausula("c0", "e.pdf", "Item | Descrição | Un | Qtd | Unitário | Total " + linhas, pagina=1)])
    f = fatos_principais([d])["valor_total"]
    assert (f["valor"], f["somado"]) == (5250.0, 3)
    # um item sem conta que feche: a soma sairia pela metade
    assert "valor_total" not in ler(linhas + " 4 | armário | un | 3 | R$ 900,00 | R$ 9.999,00 5 | lousa | un | 2 | R$ 80,00 | R$ 777,00")


def test_a_mesma_tabela_no_edital_e_no_anexo_nao_dobra():
    from papero_licita.capa import soma_inteira

    t = "1 | caneta | 100 | 25,50 | 2.550,00 2 | papel | 20 | 30,00 | 600,00 "
    assert soma_inteira(t + t)[:2] == (3150.0, 2)


def test_orcamento_sigiloso():
    def fs(t):
        return fatos_principais([Documento("e.pdf", "edital", [Clausula("c0", "e.pdf", t, pagina=1)])])

    assert "valor_sigiloso" in fs("VALOR TOTAL DA CONTRATAÇÃO: Sigiloso")
    assert "valor_sigiloso" in fs("Valor total da contratação orçamento sigiloso. Data da sessão pública")
    assert "valor_sigiloso" not in fs("O valor final mínimo parametrizado possuirá caráter sigiloso para os demais fornecedores")
    assert "valor_sigiloso" not in fs("O orçamento estimado da presente contratação não será de caráter sigiloso")
    assert "valor_sigiloso" not in fs("O valor total da contratação é de R$ 90.000,00. Orçamento sigiloso: não")


def test_quadro_do_portal_vence_a_data_digitada():
    assert ler("Data da sessão pública: 07/07/2025 às 09h01min", "Início de propostas | Limite de impugnação | Final de propostas | Início da sessão", "24/06/2026 09:00 | 02/07/2026 23:59 | 07/07/2026 09:00 | 07/07/2026 09:01")["sessao"] == "2026-07-07"


def test_dois_valores_quase_iguais_pedem_conferencia():
    def fato(*ts):
        return fatos_principais([Documento("e.pdf", "edital", [Clausula(f"c{i}", "e.pdf", t, pagina=1) for i, t in enumerate(ts)])])["valor_total"]

    um = "Valor total estimado da contratação: R$ 58.500,00 (cinquenta e oito mil e quinhentos reais)."
    assert "conferir" not in fato(um)
    assert fato(um, "Valor total estimado da contratação: R$ 61.200,00 (sessenta e um mil e duzentos reais).")["conferir"] in ("58500.0", "61200.0")


def test_valor_acima_de_e_da_empresa_vencedora_nao_sao_o_estimado():
    assert ler("Este processo possui valor estimado de contratação acima de R$ 80.000,00.") == {}
