"""Um edital em Word, com numeração automática e o termo de referência no mesmo arquivo: os erros que ele mostrou."""

import io
import zipfile

import pytest

from papero_licita import fatos, regras, relatorio
from papero_licita.habilitacao import analisar
from papero_licita.modelo import Clausula, Documento
from papero_licita.pacote import ler

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
NIVEIS = "".join(
    f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="{"".join(f"%{k}." for k in range(1, i + 2))}"/></w:lvl>'
    for i in range(3)
)
NUMERACAO = (
    f'<w:numbering {W}><w:abstractNum w:abstractNumId="0">{NIVEIS}</w:abstractNum>'
    '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/><w:lvlText w:val="%1)"/></w:lvl></w:abstractNum>'
    '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
    '<w:num w:numId="3"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num></w:numbering>'
)
ESTILOS = f'<w:styles {W}><w:style w:styleId="Sub"><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr></w:pPr></w:style><w:style w:styleId="Neto"><w:basedOn w:val="Sub"/></w:style></w:styles>'


def docx(*paragrafos) -> Documento:
    """(texto, nível, lista) ou (texto, estilo) ou só o texto."""
    corpo = ""
    for p in paragrafos:
        p = (p,) if isinstance(p, str) else p
        pr = ""
        if len(p) == 3:
            pr = f'<w:pPr><w:numPr><w:ilvl w:val="{p[1]}"/><w:numId w:val="{p[2]}"/></w:numPr></w:pPr>'
        elif len(p) == 2:
            pr = f'<w:pPr><w:pStyle w:val="{p[1]}"/></w:pPr>'
        corpo += f"<w:p>{pr}<w:r><w:t>{p[0]}</w:t></w:r></w:p>"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{corpo}</w:body></w:document>")
        z.writestr("word/numbering.xml", NUMERACAO)
        z.writestr("word/styles.xml", ESTILOS)
    return ler("edital.docx", b.getvalue())


EDITAL = docx(
    "EDITAL DE PREGÃO ELETRÔNICO Nº 1/2026",
    "INTEGRAM O PRESENTE EDITAL OS SEGUINTES ANEXOS:",
    "Anexo I – Termo de Referência;",
    "Anexo II - Forma e critérios de seleção do fornecedor;",
    "Anexo III - Descrição dos itens e quantidade máxima de contratação",
    "Anexo IV - Modelo de Proposta Financeira;",
    "Anexo V – Minuta do Contrato.",
    ("DA PROPOSTA FINANCEIRA", 0, 1),
    ("A proposta financeira terá validade de 60 (sessenta) dias.", 1, 1),
    ("DA HABILITAÇÃO", 0, 1),
    ("Os licitantes poderão deixar de apresentar os documentos de habilitação que constem no Cartão de Registro Cadastral (CRC) do Município.", 1, 1),
    ("Prova de regularidade fiscal, mediante a apresentação dos seguintes documentos:", "Neto"),
    "c) Certidão de regularidade fiscal junto ao Município do domicílio ou sede da licitante;",
    "d) Caso a licitante tenha filial no Município de Canoas deverá apresentar Certidão negativa de Tributos Municipais;",
    "e) Cadastro Nacional de Pessoas Jurídicas (CNPJ);",
    ("DAS PENALIDADES", 0, 1),
    ("O não pagamento do valor integral das multas arbitradas poderá ser objeto de protesto.", 1, 1),
    ("Declaração de inidoneidade para licitar ou contratar.", 1, 1),
    "TERMO DE REFERÊNCIA",
    ("DA SUBCONTRATAÇÃO", 0, 3),
    ("É vedada a subcontratação ou transferência total ou parcial do objeto da licitação.", 1, 3),
    ("DAS OBRIGAÇÕES DA CONTRATADA", 0, 3),
    ("Não subcontratar o objeto deste contrato, salvo esteja expressamente permitido neste Termo;", 1, 3),
    ("DO PAGAMENTO", 0, 3),
    ("O pagamento será efetuado a cada entrega do objeto, acompanhado da respectiva nota fiscal, até o 30.º dia consecutivo, após o ateste.", 1, 3),
    ("DO REAJUSTE", 0, 3),
    ("Após o prazo de 12 (doze) meses, os preços poderão ser reajustados, mediante a aplicação do Índice Nacional de Preços ao Consumidor Amplo - IPCA.", 1, 3),
    ("Não requerido o reajuste no prazo previsto, haverá a renúncia tácita a este.", 1, 3),
    "ANEXO I DO TERMO DE REFERÊNCIA",
    "DESCRIÇÃO DO(S) ITEM(NS) E QUANTIDADE(S) MÁXIMA(S) DA CONTRATAÇÃO",
    "1 | 458194 | Ar-condicionado Split 9.000 btu/h, 220v, Selo PROCEL, com certificação do INMETRO | 2",
    "FORMA E CRITÉRIOS DE SELEÇÃO DO FORNECEDOR",
    "Apresentação de amostra(s) / prova(s)",
    "Não haverá a exigência de amostra(s) / prova(s) para esta contratação.",
    "MODELO DE DECLARAÇÃO DE HABILITAÇÕES",
    "2) Tomou conhecimento de todas as informações e das condições locais para o cumprimento das obrigações.",
    "4) Não possui em seu quadro societário, servidores efetivos vinculados ao município de Canoas.",
)


def _item(comeco: str) -> str:
    return next(c.numero for c in EDITAL.clausulas if c.texto.startswith(comeco))


def test_o_item_e_o_que_o_word_mostra():
    assert _item("A proposta financeira terá") == "1.1"
    assert _item("Os licitantes poderão deixar") == "2.1"
    assert _item("Prova de regularidade fiscal") == "2.2"  # número herdado do estilo
    assert _item("e) Cadastro Nacional") == "2.2"
    assert _item("É vedada a subcontratação") == "1.1"  # o termo de referência recomeça a conta
    assert _item("O pagamento será efetuado") == "3.1"
    assert _item("Não haverá a exigência de amostra") == ""  # título sem número não herda o último item
    assert _item("1 | 458194") == ""


def test_documentos():
    r = analisar([EDITAL])
    achou = {(e.tipo, e.situacao): e for e in reversed(r.exigencias)}
    assert ("cnpj", "exigido") in achou and ("parentesco", "exigido") in achou and ("vistoria", "exigido") in achou
    assert achou[("fazenda_municipal", "exigido")].trecho.startswith("c) Certidão")
    assert achou[("fazenda_municipal", "revisar")].motivo.startswith("só para quem")
    assert ("sicaf", "exigido") not in achou and ("sicaf", "revisar") in achou
    tipos = {e.tipo for e in r.exigencias}
    assert not tipos & {"conselho", "certificacao", "idoneidade", "outro_documento"}


def test_regras_mostram_a_clausula_principal():
    r = {x["assunto"]: x for x in regras.achar([EDITAL])}
    primeiro = lambda k: r[k]["fontes"][0]["trecho"]
    assert primeiro("pagamento").startswith("O pagamento será efetuado")
    assert not any("multas" in f["trecho"] for f in r["pagamento"]["fontes"])
    assert primeiro("subcontratar").startswith("É vedada")
    assert "IPCA" in primeiro("reajuste")
    assert r["amostra"]["nega"] and "amostra" not in relatorio.resumir(relatorio.montar([EDITAL]))["pontos"]
    assert {f.fato: f.valor for f in fatos.extrair([EDITAL])}["prazo_pagamento"] == (30, "dias")


@pytest.mark.parametrize("texto, tipo", [
    ("5.1. Os documentos com assinatura eletrônica devem ser apresentados com certificação disponibilizada pela ICP-Brasil.", "certificacao"),
    ("5.2. Prova de regularidade com a Fazenda Municipal ou Distrital do domicílio ou sede do fornecedor;", "fazenda_estadual"),
    ("5.3. pessoa jurídica que tenha sido condenada judicialmente por exploração de trabalho infantil;", "menor"),
    ("5.4. sanção de impedimento de licitar e contratar ou de declaração de inidoneidade superveniente;", "idoneidade"),
])  # fmt: skip
def test_so_parece_documento(texto, tipo):
    docs = _doc("5. DOCUMENTOS DE HABILITAÇÃO", texto)
    assert tipo not in {e.tipo for e in analisar(docs).exigencias}


def test_impugnacao_e_garantia_sao_as_do_edital():
    r = {x["assunto"]: x for x in regras.achar(_doc(
        "Impugnações ao Edital deverão ser dirigidas ao pregoeiro até 03 (três) dias úteis anteriores à data da sessão. Não serão aceitas por e-mail.",
        "Substituir o objeto avariado no prazo estabelecido, mediante toda e qualquer impugnação feita pelo CONTRATANTE;",
        "A garantia contratual dos serviços é a estabelecida na Lei nº 8.078, Código de Defesa do Consumidor.",
    ))}  # fmt: skip
    assert len(r["impugnar"]["fontes"]) == 1 and r["impugnar"]["fontes"][0]["trecho"].startswith("Impugnações")
    assert "garantia_contrato" not in r


def test_so_faltam_os_anexos_que_faltam():
    assert [a["anexo"] for a in fatos.anexos_ausentes([EDITAL])] == [4, 5]


def _doc(*textos: str) -> list[Documento]:
    return [Documento("e", "edital", [Clausula(f"e#{i}", "e", t, pagina=1) for i, t in enumerate(textos)])]


@pytest.mark.parametrize("textos, esperado", [
    (("Não será exigida amostra dos itens licitados.",), True),
    (("Não será exigida amostra. Entretanto, a Administração poderá solicitar ao licitante classificado.",), None),
    (("Não será exigida amostra para o item 3 do lote.",), None),
    (("Não será exigida amostra dos itens licitados.", "A licitante vencedora deverá apresentar amostra em 5 dias."), None),
    (("deixar de apresentar amostra;", "Caso o Termo de Referência exija a apresentação de amostra, o licitante deverá apresentá-la."), "fora"),
    (("O licitante classificado deverá apresentar amostra em até 5 dias úteis.",), None),
])  # fmt: skip
def test_amostra(textos, esperado):
    r = {x["assunto"]: x for x in regras.achar(_doc(*textos))}
    assert ("amostra" not in r) if esperado == "fora" else r["amostra"].get("nega") == esperado


def test_dia_do_mes_nao_e_prazo_de_pagamento():
    assert not fatos.extrair(_doc("O pagamento será efetuado até o 15º dia do mês subsequente ao da prestação dos serviços."))
    assert not fatos.extrair(_doc("A impugnação poderá ser feita até o 2º dia útil que anteceder a abertura do certame."))


def test_word_com_lista_quebrada_ainda_e_lido():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body><w:p><w:r><w:t>EDITAL Nº 1</w:t></w:r></w:p></w:body></w:document>")
        z.writestr("word/numbering.xml", "<quebrado")
    assert ler("edital.docx", b.getvalue()).clausulas[0].texto == "EDITAL Nº 1"


def test_trecho_partido_pelo_pdf_sai_com_a_frase_inteira():
    docs = _doc(
        "8. DOCUMENTOS DE HABILITAÇÃO",
        "a) Certidão Negativa de Falência, expedida pelo distribuidor da sede da pessoa",
        "jurídica, nos termos do art. 69 da Lei 14.133. O documento vale por 90 dias.",
        "b) Declaração de que cumpre a reserva de cargos para pessoa com deficiência e para reabi-",
        "litado da Previdência Social;",
    )
    fs = {e["tipo"]: e["fonte"] for e in reversed(relatorio.montar(docs)["exigencias"])}
    assert fs["falencia"]["trecho"].endswith("da pessoa")  # a citação segue literal
    assert relatorio.inteiro(fs["falencia"]).endswith("da pessoa jurídica, nos termos do art. 69 da Lei 14.133.")
    assert relatorio.inteiro(fs["reserva_cargos"]).endswith("reabilitado da Previdência Social;")


def test_objeto_e_o_que_se_compra():
    longe = "O Instituto, com sede na Avenida Um, " + "no Município de Canoas, " * 12 + "torna pública a licitação que tem como objeto: Registro de preços para aparelhos de ar condicionado."
    so_cita = "Poderão participar interessados cujo ramo seja compatível com o objeto desta licitação, e que estejam com credenciamento regular no portal."
    assert fatos.objeto(_doc(longe, so_cita)) == "Registro de preços para aparelhos de ar condicionado"
    assert fatos.objeto(_doc(so_cita)) == ""


def test_trecho_longo_vai_ate_o_fim_da_frase():
    c = "É vedada a participação de empresas em consórcio, " + "uma vez que o objeto tem natureza comum, " * 10 + "e a vedação não compromete a competitividade do certame. Outra frase."
    f = next(x for x in relatorio.montar(_doc(c))["regras"] if x["assunto"] == "consorcio")["fontes"][0]
    assert f["trecho"] in c and relatorio.inteiro(f).endswith("competitividade do certame.")
