import io
import json
import zipfile

import openpyxl
import pytest

from papero_licita import fatos, habilitacao, modelo_llm, pacote, relatorio, retificacao
from papero_licita.modelo import Clausula, Documento, citacao_valida


def doc(textos, nome="edital.pdf", tipo="edital", secao="8. DA HABILITAÇÃO"):
    return Documento(nome, tipo, [Clausula(f"{nome}#{i}", nome, t, str(i), secao, pagina=1 + i // 5) for i, t in enumerate(textos)], paginas=3)


BASE = [
    "8.1. Prova de regularidade com o Fundo de Garantia do Tempo de Serviço (FGTS);",
    "8.2. Certidão negativa de falência expedida pelo distribuidor da sede do licitante;",
    "8.3. O pagamento será efetuado no prazo de até 30 (trinta) dias após o recebimento.",
    "8.4. A sessão pública ocorrerá no dia 10/11/2026 às 9h.",
]


def test_exigencias_com_citacao_literal():
    r = habilitacao.analisar([doc(BASE)])
    assert {"fgts", "falencia"} <= {e.tipo for e in r.exigencias if e.situacao == "exigido"}
    assert all(citacao_valida(e.trecho, e.clausula) for e in r.exigencias)
    assert "balanco" in r.nao_encontrados


def test_pagina_insegura_nunca_e_exigido():
    d = doc(BASE)
    d.inseguras = {1: "text_loss"}
    for c in d.clausulas:
        c.confiavel = False
    r = habilitacao.analisar([d])
    assert {e.situacao for e in r.exigencias} == {"revisar"} and r.paginas_inseguras == [("edital.pdf", 1, "text_loss")]


def test_documento_desconhecido_vai_para_revisao():
    r = habilitacao.analisar([doc(["f) Declaração de atendimento à logística reversa dos produtos ofertados;"])])
    assert [(e.tipo, e.situacao) for e in r.exigencias] == [("outro_documento", "revisar")]


def test_modelo_so_entra_com_trecho_que_existe():
    d = doc(["8.9. Apresentar documento que a regra não conhece, relativo ao FGTS da empresa."], secao="1. OBJETO")
    r = habilitacao.Resultado()
    resposta = {"itens": [
        {"id": "c0", "tipo": "fgts", "trecho": "relativo ao FGTS da empresa"},
        {"id": "c0", "tipo": "cndt", "trecho": "certidão que não está no texto"},
        {"id": "c7", "tipo": "cndt", "trecho": "relativo ao FGTS da empresa"},
        {"id": "c0", "tipo": "inventado", "trecho": "relativo ao FGTS da empresa"},
    ]}  # fmt: skip
    fim = modelo_llm.segunda_leitura(r, [d], "", "", chamada=lambda *a: json.dumps(resposta))
    assert fim == {"novos": 1, "rejeitados": 3, "lotes_com_falha": 0}
    assert (r.exigencias[0].tipo, r.exigencias[0].situacao) == ("fgts", "revisar")


def test_contradicao_entre_documentos_e_com_o_pncp():
    tr = doc(["5.1. O pagamento será efetuado no prazo de até 15 (quinze) dias após o aceite."], "tr.pdf", "termo_referencia")
    c = {x["fato"]: x for x in fatos.contradicoes([doc(BASE), tr], {"dataEncerramentoProposta": "2026-11-12T09:00:00"})}
    assert [v["valor"] for v in c["prazo_pagamento"]["valores"]] == [(30, "dias"), (15, "dias")]
    assert c["prazo_pagamento"]["entre_documentos"] and c["sessao"]["pncp"] == ["2026-11-12"]


def test_parcelas_que_somam_o_total_nao_sao_contradicao():
    d = doc(["Valor estimado: R$ 334.585,00 Dotação A", "Valor estimado: R$ 68.475,00 Dotação B"])
    assert not fatos.contradicoes([d], {"valorTotalEstimado": 403060.0})
    assert fatos.contradicoes([d], {"valorTotalEstimado": 403061.0})


@pytest.mark.parametrize("de,para,tipo", [("30 (trinta)", "45 (quarenta e cinco)", "fato:prazo_pagamento"), ("(FGTS)", "(INSS)", None)])
def test_retificacao(de, para, tipo):
    novo = [t.replace(de, para) for t in BASE]
    r = retificacao.comparar(doc(BASE), doc(novo, "v2.pdf"))
    assert [m["mudanca"] for m in r["mudancas"]] == ["alterada"]
    assert tipo is None or tipo in r["mudancas"][0]["afeta"]


def test_renumerar_nao_e_mudanca():
    novo = ["9." + t[2:] for t in BASE]
    assert not retificacao.comparar(doc(BASE), doc(novo, "v2.pdf"))["mudancas"]


def test_campo_de_modelo_publicado_em_branco():
    d = doc(["1.8. O prazo é de [indicar o prazo, limitado a 5 anos] contados da assinatura."], secao="1. OBJETO")
    assert fatos.campos_em_branco([d])[0]["campo"].startswith("[indicar o prazo")


def test_pacote_zip_dentro_de_zip_copias_e_ilegiveis(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.append(["Item", "Valor"])
    wb.active.append(["Limpeza", 1200.5])
    x = io.BytesIO()
    wb.save(x)
    dentro = io.BytesIO()
    with zipfile.ZipFile(dentro, "w") as z:
        z.writestr("custos.xlsx", x.getvalue())
    with zipfile.ZipFile(tmp_path / "tudo.zip", "w") as z:
        z.writestr("anexos.zip", dentro.getvalue())
        z.writestr("copia/custos.xlsx", x.getvalue())
        z.writestr("projeto.dwg", b"AC1027")
        z.writestr("quebrado.pdf", b"%PDF-1.4 lixo")
    ds = {d.nome.split("/")[-1] + ("*" if d.igual_a else ""): d for d in pacote.abrir(tmp_path, processos=1)}
    assert ds["custos.xlsx"].clausulas[1].texto == "Limpeza | 1200.5"
    assert ds["custos.xlsx"].clausulas[1].local == "aba Sheet, linha 2"
    assert "custos.xlsx*" in ds and "não lido" in ds["projeto.dwg"].erro and ds["quebrado.pdf"].erro


def test_relatorio_nunca_diz_apto_e_mostra_o_que_nao_leu():
    ruim = Documento("anexo.pdf", "outro", erro="nenhum texto (digitalizado?): precisa de OCR")
    md = relatorio.markdown(relatorio.montar([doc(BASE), ruim]))
    assert "anexo.pdf" in md.split("## 2.")[0]
    assert "empresa apta" not in md.lower() and "Não quer dizer que não seja exigido" in md


def test_anexo_listado_so_alerta_se_o_titulo_nao_aparece():
    d = doc(["16.1. Anexo I – Memorial Descritivo;", "16.2. Anexo II – Curva ABC de insumos;"], secao="16. DISPOSIÇÕES")
    corpo = doc(["MEMORIAL DESCRITIVO DA OBRA"], "memorial.pdf", "outro")
    assert [a["anexo"] for a in fatos.anexos_ausentes([d, corpo])] == [2]


def test_documento_pouco_parecido_nao_sai_da_analise():
    a = doc([f"{i}.1. Cláusula comum número {i} do edital do município" for i in range(30)], "a.pdf")
    b = doc([c.texto for c in a.clausulas[:15]] + [f"{i}.1. Outra coisa bem diferente {i}, lote" for i in range(15, 30)], "b.pdf")
    igual = doc([c.texto for c in a.clausulas], "c.pdf")
    assert retificacao.versoes([a, b]) and retificacao.substituidas([a, b]) == set()
    assert retificacao.substituidas([a, igual]) == {"a.pdf"}


def test_algarismos_separados_no_pdf():
    d = doc(["6.10. O prazo de validade da proposta não será inferior a 9 0 (noventa) dias."])
    assert [f.valor for f in fatos.extrair([d])] == [(90, "dias")]


def test_documentos_de_cooperativa_e_procuracao_tem_tipo():
    d = doc(["a) a relação dos cooperados que executarão o contrato;", "b) Procuração dos representantes na licitação;", "c) Certidão negativa de débitos do INSS;"])
    assert [e.tipo for e in habilitacao.analisar([d]).exigencias] == ["cooperativa", "procuracao", "fazenda_federal"]


def test_regra_de_procedimento_nao_vira_exigido():
    d = doc(["9.20. Quando a fase de habilitação anteceder a de julgamento, não caberá exclusão de licitante, salvo em razão de fatos supervenientes."])
    assert all(e.situacao == "revisar" for e in habilitacao.analisar([d]).exigencias)


def test_ocr_le_com_posicao_e_avisa_que_veio_de_imagem(tmp_path):
    pytest.importorskip("tesserocr")
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("L", (1240, 1754), 255)
    pincel = ImageDraw.Draw(im)
    fonte = ImageFont.load_default(34)
    pincel.text((100, 200), "8. DOCUMENTOS DE HABILITACAO", font=fonte, fill=0)
    pincel.text((100, 300), "a) Prova de regularidade com o FGTS;", font=fonte, fill=0)
    f = io.BytesIO()
    im.save(f, "PDF", resolution=150)
    from papero_licita import ocr

    if not ocr.disponivel():
        pytest.skip("sem o modelo de português")
    p = tmp_path / "edital scan.pdf"
    p.write_bytes(f.getvalue())
    assert "OCR" in pacote.abrir(p, processos=1)[0].erro
    (d,) = pacote.abrir(p, ocr=5, processos=1)
    assert d.inseguras == {1: "lida_por_ocr"} and d.tipo == "edital" and not d.erro
    (e,) = [e for e in habilitacao.analisar([d]).exigencias if e.tipo == "fgts"]
    fonte = e.to_dict()["fonte"]
    assert e.situacao == "exigido" and fonte["imagem"] and 130 < fonte["bbox"][1] < 160  # 300 px a 150 dpi = 144 pt


def _sit(textos, **k):
    return {(e.clausula.numero, e.tipo): e.situacao for e in habilitacao.analisar([doc(textos, **k)]).exigencias}


def test_lista_de_documentos_do_pagamento_nao_e_habilitacao():
    r = _sit([
        "10.2.14. Quando solicitado, o CONTRATADO",
        "deverá entregar ao CONTRATANTE os seguintes documentos:",
        "1. Prova de regularidade relativa à Seguridade Social.",
        "4. Certidão de Regularidade do FGTS.",
    ])  # fmt: skip
    assert r and set(r.values()) == {"revisar"}


@pytest.mark.parametrize("texto, tipo", [
    ("10.1. Registro no Cadastro Nacional de Pessoa Jurídica – CNPJ;", "cnpj"),
    ("b) Balanços patrimoniais dos dois últimos exercícios;", "balanco"),
    ("9.1. Declaração de que a firma não possui em seu quadro servidor ou dirigente deste órgão;", "parentesco"),
    ("9.2. Declaração de acessibilidade conforme disposto no art. 93 da Lei nº 8.213 de 1991.", "reserva_cargos"),
    ("7 . 5 . Sociedade estrangeira: ato de autorização ou registro para funcionamento expedido pelo órgão;", "ato_constitutivo"),
    ("8.9. A licitante deverá apresentar declaração de disponibilidade da estrutura operacional mínima.", "outro_documento"),
])  # fmt: skip
def test_formas_antes_omitidas(texto, tipo):
    assert tipo in {t for _, t in _sit([texto])}


@pytest.mark.parametrize("texto, tipo", [
    ("9.9. O atendimento dos índices deverá ser atestado mediante declaração assinada por profissional habilitado da área contábil.", "atestado"),
    ("8.1. O(s) atestado(s) deverá(ão) conter a identificação do emitente e o período de execução;", "atestado"),
    ("6.4. O pregoeiro consultará o cadastro informativo de créditos não quitados do setor público federal (CADIN).", "fazenda_federal"),
])  # fmt: skip
def test_citacao_nao_vira_exigido(texto, tipo):
    assert "exigido" not in {s for (_, t), s in _sit([texto]).items() if t == tipo}


def test_antecedencia_e_cota_nao_sao_contradicao():
    d = doc([
        "5.2. O prazo de entrega dos bens é de 30 (trinta) dias, contados da nota de empenho.",
        "5.3. Se não for possível a entrega no prazo, a empresa avisará com 10 (dez) dias de antecedência.",
        "1.1. O valor total estimado da contratação é de R$ 300.000,00.",
        "2.1. O item 02 está reservado à cota de ME/EPP, por ter valor estimado superior a R$ 80.000,00.",
    ])  # fmt: skip
    assert fatos.contradicoes([d]) == []


def test_lotes_que_somam_o_total_e_prorrogacao_nao_sao_contradicao():
    d = doc([
        "2.7. Valor total estimado da contratação: R$ 600,00.",
        "Valor Total Estimado: R$ 100,00", "Valor Total Estimado: R$ 200,00", "Valor Total Estimado: R$ 300,00",
        "1.6. O prazo de vigência da contratação é de 12 (doze) meses.",
        "5.1. Durante a vigência contratual, podendo o contrato ser prorrogado por até 10 anos.",
    ])  # fmt: skip
    assert fatos.contradicoes([d]) == []


def test_diferenca_de_centavos_vai_para_o_fim():
    d = doc(["9.1. O custo estimado total da contratação é de R$ 48.466,39."])
    a = fatos.contradicoes([d], {"valorTotalEstimado": 48466.37})
    assert [x["gravidade"] for x in a] == ["baixa"]


def test_ata_e_chat_da_sessao_nao_entram_mas_data_da_sessao_entra():
    edital = doc(["Data da Sessão Pública: 17/11/2026 Hora Inicial: 09:00"])
    ata = doc(
        ["ATA DA SESSÃO DO PREGÃO", "Fica marcada a sessão pública para o dia 30/11/2026."],
        nome="final.pdf",
    )
    assert [f.valor for f in fatos.extrair([edital])] == ["2026-11-17"]
    assert fatos.extrair([ata]) == [] and fatos.contradicoes([edital, ata]) == []


def test_prorrogacao_da_proposta_nao_e_contradicao():
    d = doc([
        "13.8. A validade da proposta será de no mínimo 60 (sessenta) dias.",
        "24.14. O órgão poderá solicitar a prorrogação do prazo de validade da proposta por até 30 (trinta) dias.",
    ])  # fmt: skip
    assert fatos.contradicoes([d]) == []


def test_nivel_do_alerta_e_valor_derivado():
    d = doc([
        "O valor total estimado para a contratação é de R$ 34.190,61 mensais.",
        "Valor estimado anual da contratação: R$ 410.287,32.",
        "O pagamento será efetuado em até 30 (trinta) dias após o recebimento definitivo.",
        "O pagamento será efetuado no prazo de até 30 (trinta) dias úteis após o recebimento definitivo.",
    ])  # fmt: skip
    a = fatos.contradicoes([d])
    assert [(x["fato"], x["nivel"]) for x in a] == [("prazo_pagamento", "principal")]


def test_valor_com_ponto_no_lugar_da_virgula():
    d = doc(["VALOR ESTIMADO DA CONTRATAÇÃO: R$ 825.047.84 (oitocentos e vinte e cinco mil)."])
    assert [f.valor for f in fatos.extrair([d])] == [825047.84]


def test_janela_e_literal_e_mostra_o_valor():
    longo = "Considerações gerais sobre o objeto. " * 30 + "O valor total estimado da contratação é de R$ 10.500,00 conforme anexo. " + "Texto final. " * 40  # fmt: skip
    f = fatos.extrair([doc([longo])])[0]
    assert "10.500,00" in f.janela(300) and f.janela(300) in longo and len(f.janela(300)) <= 300


def test_filtro_do_modelo_marca_e_nunca_apaga():
    from papero_licita.modelo_llm import filtrar_alertas

    textos = [
        "O pagamento será efetuado em até 30 (trinta) dias após o recebimento.",
        "O pagamento será efetuado em até 10 (dez) dias após o recebimento.",
    ]
    a = fatos.contradicoes([doc(textos)])
    diz = lambda tipo: lambda *_: json.dumps({"itens": [{"id": "v0", "tipo": "sim"}, {"id": "v1", "tipo": tipo}]})  # fmt: skip
    assert filtrar_alertas(a, "", "", diz("sim")) == {"provavel_ruido": 0, "falhas": 0}
    assert filtrar_alertas(a, "", "", diz("nao"))["provavel_ruido"] == 1 and len(a) == 1
    b = fatos.contradicoes([doc(textos)])
    assert filtrar_alertas(b, "", "", lambda *_: "não é json")["falhas"] == 1
    assert not b[0].get("provavel_ruido")


def test_endereco_do_pncp():
    from papero_licita.pncp import identificar

    certo = ("12345678000199", 2026, 15)
    assert identificar("https://pncp.gov.br/app/editais/12345678000199/2026/15") == certo
    assert identificar("12345678000199-1-000015/2026") == certo
    with pytest.raises(ValueError):
        identificar("https://exemplo.com/edital")


def test_resumo_prefere_o_valor_do_edital():
    novo = doc(["O valor total estimado da contratação é de R$ 483.180,16."])
    velho = doc(["O valor total estimado da contratação é de R$ 467.192,40."] * 3, "tr.pdf", "termo_referencia")  # fmt: skip
    v = relatorio.fatos_principais([velho, novo])["valor_total"]
    assert (v["valor"], v["outros"], v["fonte"]["documento"]) == (483180.16, 1, "edital.pdf")


def test_versao_mais_nova_vem_do_nome_quando_o_pacote_esta_fora_de_ordem():
    textos = [f"{i}. Cláusula de número {i} com texto próprio do contrato e da entrega." for i in range(1, 31)]  # fmt: skip
    par = lambda a, b: [(x.nome, y.nome) for x, y in retificacao.versoes([doc(textos, a), doc(textos + ["99. Nova."], b)])]  # fmt: skip
    assert par("TR_12082026.pdf", "TR_24072026.pdf") == [("TR_24072026.pdf", "TR_12082026.pdf")]
    assert par("Edital_RETIFICADO.pdf", "Edital.pdf") == [("Edital.pdf", "Edital_RETIFICADO.pdf")]
    assert par("Edital 05-2026.pdf", "Edital 2.pdf") == [("Edital 05-2026.pdf", "Edital 2.pdf")]


def test_ata_e_homologacao_pelo_nome_nao_sao_edital():
    for n in ("07_AtaSessaoFinal_b64.pdf", "08_AtaAdjudicacao.pdf", "06_TERMO_DE_HOMOLOGACAO_001_2026.pdf"):  # fmt: skip
        assert pacote.tipo_de(n, "PREGÃO ELETRÔNICO 01/2026") == "ata_sessao", n
    assert pacote.tipo_de("Edital.pdf", "") == "edital"


def test_llm_repete_sem_temperature_se_o_modelo_recusa(monkeypatch):
    corpos = []

    class R:
        def __init__(self, status):
            self.status_code, self.text = status, "temperature is not supported"

        def raise_for_status(self):
            assert self.status_code == 200

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

    def post(url, headers, json, timeout):
        corpos.append(dict(json))
        return R(400 if "temperature" in json else 200)

    monkeypatch.setattr(modelo_llm.requests, "post", post)
    assert modelo_llm.chamar("x", "http://a", "m") == "ok"
    assert ["temperature" in c for c in corpos] == [True, False]


def test_aviso_que_e_o_edital_da_dispensa():
    lista = ["Prova de regularidade com o FGTS;", "Prova de regularidade com a Fazenda Nacional;", "Prova de regularidade com a Fazenda Estadual;",
             "Certidão Negativa de Débitos Trabalhistas (CNDT);", "Prova de inscrição no CNPJ;"]  # fmt: skip
    doc = lambda nome, tipo, ts: Documento(nome, tipo, [Clausula(f"{nome}#{i}", nome, t, secao="HABILITAÇÃO") for i, t in enumerate(ts)])  # fmt: skip
    aviso = doc("aviso.pdf", "aviso", ["6. DA HABILITAÇÃO", *lista])
    pacote._acha_edital([aviso, doc("tr.pdf", "termo_referencia", ["Objeto: compra de cadeiras."])])
    assert aviso.tipo == "edital" and {"fgts", "cndt"} <= {e.tipo for e in habilitacao.analisar([aviso]).exigencias}
    # se o edital já traz a lista, o aviso continua sendo aviso
    aviso = doc("aviso.pdf", "aviso", lista)
    pacote._acha_edital([aviso, doc("edital.pdf", "edital", lista)])
    assert aviso.tipo == "aviso"


def test_planta_nao_se_confunde_com_pagina_de_texto():
    assert pacote._desenho(2384, 5300, 5000) and pacote._desenho(842, 5079, 1145)
    assert not pacote._desenho(842, 9363, 9641) and not pacote._desenho(842, 5333, 2384)


def test_ocr_so_troca_pagina_que_tinha_texto_se_ler_melhor():
    bom = "O licitante deverá apresentar a prova de regularidade com a Fazenda para o fim de habilitação, na forma da lei e do edital. " * 3
    quebrado = "CCCooonnnssstttaaatttaaadddaaa eeexxxiiissstttêêênnnccciiiaaa " * 60
    for texto, lido, fica in ((quebrado, bom, bom), (bom, "xx yy zz", bom)):
        d = Documento("e.pdf", "edital", [Clausula("e#1", "e.pdf", texto.strip(), pagina=1)], paginas=1)
        pacote._por_ocr(d, [(1, [(lido.strip(), None, 95.0)])])
        assert [c.texto for c in d.clausulas] == [fica.strip()]
    assert pacote._mal_lidas(Documento("e.pdf", "edital", [Clausula("e#1", "e.pdf", quebrado, pagina=1)], paginas=1)) == [1]


def test_versao_digitalizada_so_compara_o_que_a_leitura_garante():
    def d(nome, prazo, ocr, ruido):
        ts = ["8. DOCUMENTOS DE HABILITAÇÃO", "8.1. Prova de regularidade com o FGTS;", f"9.1. O pagamento será efetuado no prazo de até {prazo} dias, contados da nota fiscal.", ruido]
        return Documento(nome, "edital", [Clausula(f"{nome}#{i}", nome, t, secao="8. DOCUMENTOS DE HABILITAÇÃO", pagina=1, ocr=ocr) for i, t in enumerate(ts)], paginas=1)

    r = retificacao.comparar(d("a", 30, 0, "Objeto: aquisição de cadeiras."), d("b", 10, 95, "0bjeto: aquislção de cadelras."))
    assert r["por_imagem"] and [m["afeta"] for m in r["mudancas"]] == [["fato:prazo_pagamento"]]


def test_conteudo_decide_o_formato():
    import openpyxl

    f = io.BytesIO()
    w = openpyxl.Workbook()
    w.active.append(["Item", "Cadeira"])
    w.save(f)
    d = pacote.ler("planilha.pdf", f.getvalue())  # extensão errada, comum no PNCP
    assert d.tipo == "planilha" and "Cadeira" in d.clausulas[0].texto
    assert pacote.ler("a.rtf", rb"{\rtf1\ansi 8.1. Prova de regularidade com o FGTS;\par}").clausulas[0].numero == "8.1"
    x = b"""<o:d xmlns:o="o" xmlns:t="t"><t:p>8.1. Prova</t:p><t:table-row><t:c><t:p>A</t:p></t:c><t:c><t:p>B</t:p></t:c></t:table-row></o:d>"""
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as arq:
        arq.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        arq.writestr("content.xml", x)
    assert [c.texto for c in pacote.ler("a.odt", z.getvalue()).clausulas] == ["8.1. Prova", "A | B"]


def test_abre_7z_e_ignora_lixo_do_sistema(tmp_path):
    pytest.importorskip("libarchive", exc_type=(ImportError, OSError, AttributeError))
    import libarchive

    p = tmp_path / "pacote.7z"
    with libarchive.file_writer(str(p), "7zip") as arq:
        arq.add_file_from_memory("Edital/edital.rtf", 6, b"{\\rtf1")
        arq.add_file_from_memory("__MACOSX/._edital.rtf", 3, b"abc")
    achados, ruins = pacote.listar(p)
    assert [n for n, _ in achados] == ["pacote.7z/Edital/edital.rtf"] and not ruins


def test_regras_de_leilao_so_aparecem_em_leilao():
    from papero_licita import regras

    ts = ["2.3. Poderão participar do leilão pessoas físicas maiores de 18 anos e pessoas jurídicas.",
          "2.4. Não poderão participar do leilão os servidores do órgão e seus parentes.",
          "5.1. A comissão do leiloeiro será de 5% (cinco por cento) sobre o valor da arrematação."]
    r = {x["assunto"]: x["fontes"][0]["trecho"][:3] for x in regras.achar([doc(ts)], "Leilão - Eletrônico")}
    assert r["pode"] == "2.3" and r["nao_pode"] == "2.4" and r["comissao"] == "5.1"
    assert "comissao" not in {x["assunto"] for x in regras.achar([doc(ts)], "Pregão - Eletrônico")}


def test_alertas_que_eram_ruido():
    """Casos dos meses de teste: datas e valores que parecem outra resposta e não são."""
    alerta = lambda textos, pub=None: [x["fato"] for x in fatos.contradicoes([doc(textos)], pub)]
    assert not alerta(["O prazo de entrega é de 1 (um) dia após o pedido.", "O prazo de entrega é de 24 (vinte e quatro) horas após o pedido."])
    # o total publicado está ao lado da parcela do órgão que licita
    assert not alerta(["VALOR TOTAL DA CONTRATAÇÃO: UFX: R$ 1.401.365,37 UFX E ÓRGÃOS PARTICIPANTES: R$ 1.560.178,23"], {"valorTotalEstimado": 1560178.17})
    # diferença de centavos com o PNCP continua a aparecer
    assert alerta(["O custo estimado total da contratação é de R$ 287.985,41."], {"valorTotalEstimado": 287985.43}) == ["valor_total"]
    assert not alerta(["A vigência da ata de registro de preços será de 12 (doze) meses.", "A vigência da Ata de Registro de Preços poderá alcançar até 24 (vinte e quatro) meses, mediante prorrogação."])
    # valor anual e valor dos cinco anos
    assert not alerta(["O valor total estimado da contratação é de R$ 500.000,00.", "O valor total estimado da contratação é de R$ 100.000,00 por ano."])
    assert alerta(["O valor total estimado da contratação é de R$ 500.000,00.", "O valor total estimado da contratação é de R$ 510.000,00."]) == ["valor_total"]


def test_alertas_em_edital_de_obra():
    """Concorrência: outras palavras para o total, prazo de execução e os ruídos vistos em editais de obra."""
    alerta = lambda textos, pub=None: [x["fato"] for x in fatos.contradicoes([doc(textos)], pub)]
    pub = {"valorTotalEstimado": 959833.75}
    for dito in ("Valor orçado pela administração R$ 900.000,00", "O preço máximo é de R$: 900.000,00.", "Valor global do objeto: R$ 900.000,00"):
        assert alerta([dito], pub) == ["valor_total"], dito
        assert not alerta([dito.replace("900.000,00", "959.833,75")], pub), dito
    # na capa, o rótulo numa linha e o valor na outra
    assert alerta(["VALOR TOTAL DA CONTRATAÇÃO", "R$ 900.000,00 (novecentos mil reais)"], pub) == ["valor_total"]
    assert not alerta(["Item 3 do quadro 2 da contratação", "R$ 900.000,00"], pub)
    # o objeto diz quatro meses e o edital, doze
    assert alerta(["Prazo de execução: 4 meses", "Prazo de execução das obras: 12 (doze) meses, contados da ordem de serviço."]) == ["prazo_execucao"]
    assert not alerta(["Prazo de execução: 4 meses", "O prazo para execução dos serviços será de 120 dias."])
    assert not alerta(["O prazo de execução é de 30 (trinta) meses.", "Prazo para execução: até 15 (quinze) dias corridos."])
    # linha solta de tabela, faixa de vulto, percentual do orçamento e valor simbólico no PNCP
    certo = "O valor total estimado da contratação é de R$ 959.833,75."
    assert not alerta([certo, "VALOR TOTAL | R$ 26.007,13"], pub)
    assert not alerta([certo, "Ações de menor vulto ou de valor estimado de até R$ 500.000,00."], pub)
    assert not alerta([certo, "Estrutura metálica, com valor total de R$ 316.147,85, correspondente a 32,9% do orçamento."], pub)
    assert not alerta([certo], {"valorTotalEstimado": 0.01})
    # recibo, apólice e opção não marcada não são o prazo de pagamento nem a vigência
    pago = "O pagamento será efetuado no prazo de até 30 (trinta) dias."
    assert not alerta([pago, "O município enviará o comprovante de pagamento em até 3 (três) dias."])
    assert not alerta([pago, "Entregará as apólices de seguro e fará o pagamento do prêmio em até 15 (quinze) dias."])
    assert not alerta(["O contrato terá vigência de 12 (doze) meses.", "Vigência do contrato: ☐ 30 dias. ☒ 360 dias."])


def test_edital_de_obra_e_reconhecido():
    assert pacote.tipo_de("00_arquivo.pdf", "CONCORRÊNCIA Nº 124/2026 Processo 1. Torna-se público, para conhecimento dos interessados") == "edital"
    assert pacote.tipo_de("00_arquivo.pdf", "PROJETO BÁSICO 1. OBJETO 1.1. Contratação de obra") == "termo_referencia"
    assert pacote.tipo_de("00_arquivo.pdf", "Relação de Itens - Concorrência Nº 90063/2026-000") == "outro"
    lista = ["a) prova de regularidade com o FGTS", "b) prova de regularidade com a Fazenda Federal", "c) prova de regularidade com a Fazenda Estadual", "d) certidão negativa de débitos trabalhistas", "e) inscrição no CNPJ"]
    solto = doc(["CONCORRÊNCIA 868/2026", *lista], "00_868.pdf", "outro")
    pacote._acha_edital([solto])
    assert solto.tipo == "edital"
    diario = doc([*(f"EXTRATO DE CONTRATO Nº {n}/2026" for n in range(6)), *lista], "diario.pdf", "outro")
    pacote._acha_edital([diario])
    assert diario.tipo == "outro"


def test_outros_totais_nao_sao_o_da_licitacao():
    alerta = lambda textos, pub=None: [x["fato"] for x in fatos.contradicoes([doc(textos)], pub)]
    certo, pub = "O valor total estimado da contratação é de R$ 6.355.004,42.", {"valorTotalEstimado": 6355004.42}
    assert not alerta([certo, "Valor total: R$ 5.600.000,00, contrapartida: R$ 755.004,42."][:1], pub)
    assert not alerta([certo, "Obra anterior, com valor total de R$ 2.932.489,00."], pub)
    assert not alerta([certo, "S = Valor orçado da licitação = R$ 1.000.000,00"], pub)
    # diferença pequena no contrato e estimativa declarada em outro ponto continuam a aparecer
    assert alerta([certo, "O valor total do termo é de R$ 6.300.000,00."], pub) == ["valor_total"]
    assert alerta([certo, "Pelos preços apurados, estima-se o valor total de R$ 2.938.724,00."], pub) == ["valor_total"]
    # repasse mais contrapartida na mesma frase, e preço mensal vezes doze, dão o publicado
    assert not alerta(["O valor da contratação é de R$ 49.901.804,26 de repasse e R$ 4.884.010,55 de contrapartida."], {"valorTotalEstimado": 54785814.81})
    assert not alerta(["O valor estimado para a contratação é de R$ 5.200,00 mensais."], {"valorTotalEstimado": 62400.0})
    assert alerta(["O valor estimado para a contratação é de R$ 5.200,00 mensais."], {"valorTotalEstimado": 70000.0}) == ["valor_total"]
    # garantia além do contrato, consórcio e data que o PDF quebrou
    assert not alerta(["O contrato terá vigência de 12 (doze) meses.", "A garantia cobre a vigência do contrato, acrescida de 90 (noventa) dias após o encerramento."])
    assert not alerta(["O prazo de execução é de 365 dias.", "O consórcio dura o prazo de conclusão do objeto, mais 180 (cento e oitenta) dias."])
    assert not alerta(["Início da sessão: dia 30/04/20 0226"], {"dataAberturaProposta": "2026-04-30T10:00:00"})


def test_ruidos_de_concorrencia_que_se_repetiam():
    alerta = lambda *textos: [x["fato"] for x in fatos.contradicoes([doc(list(textos))])]
    assert not alerta("Qualquer pessoa poderá impugnar o edital até 5 (cinco) dias úteis antes da abertura.", "Cabe à comissão julgar a impugnação em até 3 (três) dias úteis.")
    assert not alerta("O prazo de validade da proposta não será inferior a 60 (sessenta) dias.", "Esta proposta tem a validade 15 (quinze) dias.")
    assert not alerta("A vigência, que não se confunde com o prazo de execução da obra, é de 12 (doze) meses.", "O prazo de execução da obra será de 60 (sessenta) dias.")
    # o modelo de proposta do próprio edital com outra validade continua a aparecer
    assert alerta("O prazo de validade da proposta não será inferior a 60 (sessenta) dias.", "Esta proposta tem validade de 90 (noventa) dias.") == ["validade_proposta"]


def test_objeto_no_edital_avulso():
    """Sem os dados do PNCP, a licitação leva o nome do que se compra."""
    from papero_licita import fatos
    from papero_licita.modelo import Clausula, Documento

    def f(*ts):
        return fatos.objeto([Documento("e.pdf", "edital", clausulas=[Clausula(str(k), "e.pdf", t) for k, t in enumerate(ts)])])

    assert f("1. DO OBJETO", "1.1. O objeto da presente licitação é a contratação de empresa para limpeza predial, conforme Termo de Referência.") == "Contratação de empresa para limpeza predial"
    assert f("OBJETO: Aquisição de pneus e câmaras de ar para a frota municipal; valor de R$ 10,00") == "Aquisição de pneus e câmaras de ar para a frota municipal"
    assert f("1. DO OBJETO........................... 3", "O pagamento será feito em 30 dias.") == ""


def test_motor_do_navegador_da_o_mesmo_relatorio(tmp_path, monkeypatch):
    """A demonstração lê com motor.py; o resultado tem de ser o do servidor."""
    import json
    import sys
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).parent.parent / "implantacao"))
    sys.modules.pop("motor", None)
    import motor
    from fpdf import FPDF

    from papero_licita import cli

    p = FPDF()
    p.add_page()
    p.set_font("helvetica", size=11)
    p.multi_cell(0, 7, "EDITAL DE PREGAO ELETRONICO\n1. O objeto da presente licitacao e a aquisicao de material de limpeza para as escolas.\n8.1 O licitante devera apresentar certidao de regularidade do FGTS.\n8.2 O licitante devera apresentar certidao negativa de falencia.")
    pasta = tmp_path / "a" / "pacote"
    pasta.mkdir(parents=True)
    (pasta / "00_edital.pdf").write_bytes(bytes(p.output()))
    cli.main(["auditar", str(pasta), "-o", str(tmp_path / "r.json")])
    monkeypatch.setattr(motor, "RAIZ", tmp_path)
    r = json.loads(motor.ler("a"))
    assert r["relatorio"] == json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert r["indice"] == {"00_edital.pdf": "0.pdf"} and "fgts" in r["resumo"]["tipos"]
    vazio = {"papeis": [], "atestados": [], "balanco": None, "pesos": {"n": 1, "vezes": {}}, "carteira": 0}
    c = json.loads(motor.comparar(json.dumps(r["relatorio"]), r["nome"], json.dumps(vazio), "2026-12-30", "2027-01-20"))
    assert c["item"]["sessao"] == "2027-01-20" and c["com_empresa"]["cruzado"]["fgts"]["situacao"] == "falta"
    assert motor.folha("a", "0.pdf", 1, "10,10,80,30")[:4] == b"\x89PNG" and motor.relatorio(json.dumps(r["relatorio"]), "{}")[:4] == b"%PDF"
