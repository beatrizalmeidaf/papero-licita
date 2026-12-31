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
])  # fmt: skip
def test_sessao(textos, dia):
    assert ler(*textos)["sessao"] == dia


@pytest.mark.parametrize("texto", [
    "O prazo para impugnação termina às 23h59 do dia 10/11/2026.",
    "Conforme a Lei nº 14.133, publicada em 01/04/2021.",
    "Pedido de esclarecimento até 3 dias úteis antes da data de abertura do certame, até as 23h59 do dia 10/11/2026.",
])  # fmt: skip
def test_data_que_nao_e_da_sessao(texto):
    assert "sessao" not in ler(texto)


@pytest.mark.parametrize("textos,valor", [
    (["A despesa total estimada da presente contratação é de R$ 414.944,18 (quatrocentos e quatorze mil)."], 414944.18),
    (["VALOR TOTAL DA CONTRATAÇÃO:", "715.150,56 (SETECENTOS E QUINZE MIL, CENTO E CINQUENTA REAIS)"], 715150.56),
])  # fmt: skip
def test_valor(textos, valor):
    assert ler(*textos)["valor_total"] == valor


@pytest.mark.parametrize("texto", ["A multa será de R$ 5.000,00 (cinco mil reais).", "Patrimônio líquido mínimo de R$ 20.026.339,38 (vinte milhões)."])
def test_valor_de_outra_coisa(texto):
    assert "valor_total" not in ler(texto)
