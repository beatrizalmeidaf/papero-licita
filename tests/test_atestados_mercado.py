"""Atestados, plano anual do órgão e preços praticados."""
from datetime import date

import pytest
from test_empresa import painel  # noqa: F401
from test_web import entrar, site  # noqa: F401

from papero_licita import atestados as A
from papero_licita import pca, precos, radar
from papero_licita.assunto import nucleo, parecenca
from papero_licita.contratos import Indice
from papero_licita.modelo import Clausula, Documento

HOJE = date(2026, 12, 28)


def edital(*textos):
    return [Documento("e.pdf", "edital", [Clausula(f"e#{i}", "e.pdf", t, "8.4", pagina=1) for i, t in enumerate(textos)], paginas=1)]


def quantias(r):
    return [(q["quanto"], q["unidade"]) for q in r["quantidades"]]


# --- o que o edital pede
def test_lista_de_quantidades_minimas_vem_inteira():
    r = A.exigido(edital("Capacidade técnico-operacional mediante atestados que comprovem a execução das parcelas de maior relevância, nas quantidades mínimas indicadas:",
                         "• Pavimentação com blocos de concreto, sobre colchão de areia — 28.500,00 m²;", "• Tubo de PEAD corrugado, DN 800 mm, junta elástica — 750,00 m;", "• Base de brita graduada, inclusive fornecimento — 6.636,50 m³."))  # fmt: skip
    assert quantias(r) == [(28500, "m²"), (750, "m"), (6636.5, "m³")]


def test_tempo_percentual_soma_e_conselho():
    r = A.exigido(edital("8.4.1 Atestado de capacidade técnica que comprove experiência mínima de 3 (três) anos na prestação dos serviços, sendo aceito o somatório de atestados.",
                         "8.4.2 O atestado deverá comprovar no mínimo 50% do quantitativo do objeto e estar registrado no CREA."))  # fmt: skip
    assert [t["meses"] for t in r["tempo"]] == [36] and [p["quanto"] for p in r["percentuais"]] == [50]
    assert r["soma"]["pode"] is True and r["conselho"]["fonte"]["pagina"] == 1


def test_o_que_nao_e_exigencia_da_empresa_fica_de_fora():
    r = A.exigido(edital("Atestado do responsável técnico, engenheiro civil, com experiência mínima de 5 anos.", "É vedada a exigência de atestado com quantitativos superiores ao limite de 50% das parcelas."))
    assert not r["tempo"] and not r["percentuais"] and not r["quantidades"]
    assert A.exigido(edital("O pagamento será feito em até 30 dias.")) is None


# --- o atestado da empresa
def test_le_atestado():
    t = "PREFEITURA MUNICIPAL DE X\nSecretaria de Administração\nATESTADO\nAtestamos que a empresa ALFA, CNPJ 11.222.333/0001-81, prestou a este órgão serviços de limpeza, asseio e conservação predial, no período de 01/03/2022 a 28/02/2025. Área de 12.500 m2, com 42 postos de trabalho."
    r = A.ler(t, "11222333000181")
    assert r["orgao"] == "PREFEITURA MUNICIPAL DE X" and r["objeto"] == "serviços de limpeza, asseio e conservação predial"
    assert (r["inicio"], r["fim"]) == ("2022-03-01", "2025-02-28") and quantias(r) == [(12500, "m²"), (42, "postos")] and not r["avisos"]
    assert any("CNPJ" in a for a in A.ler(t, "99888777000100")["avisos"])
    t = "ATESTADO DE CAPACIDADE TÉCNICA\nO Município de Exemplo, CNPJ 11.222.333/0001-81, atesta que a empresa ALFA executou serviços de limpeza predial."
    assert A.ler(t)["orgao"] == "Município de Exemplo"  # e não "ESTADO DE CAPACIDADE", tirado do título


def test_metro_quadrado_que_o_ocr_perdeu():
    assert quantias(A.ler("Atestamos que executou limpeza: 12.500 m? de área interna")) == [(12500, "m²")]


def meu(i, objeto, inicio="2022-01-01", fim="2023-12-31", *qs):
    return {"id": i, "objeto": objeto, "inicio": inicio, "fim": fim, "quantidades": [{"quanto": n, "unidade": u} for n, u in qs], "conselho": False}


def test_cruza_soma_so_o_mesmo_assunto_e_nao_conta_periodo_junto_duas_vezes():
    meus = [meu("a", "Limpeza e conservação predial", "2022-01-01", "2023-12-31", (6000, "m²")), meu("b", "Serviços de limpeza e conservação de prédios", "2023-01-01", "2024-12-31", (5000, "m²")), meu("c", "Locação de veículos", "2010-01-01", "2020-12-31", (90000, "m²"))]
    f = {"trecho": "x"}
    pede = {"quantidades": [{"quanto": 10000, "unidade": "m²", "fonte": f}, {"quanto": 20, "unidade": "postos", "fonte": f}], "tempo": [{"meses": 36, "fonte": f}], "percentuais": [{"quanto": 50, "fonte": f}], "soma": None, "conselho": {"fonte": f}}
    r = A.cruzar(pede, "Contratação de empresa para limpeza e conservação predial", meus, HOJE)
    assert {x["id"] for x in r["lista"]} == {"a", "b"} and r["sem_registro"]
    assert [(c["tem"], c["situacao"]) for c in r["contas"]] == [(11000, "alcanca"), (0, "sem_dado"), (36, "alcanca"), (None, "leia")]
    pede["soma"] = {"pode": False, "fonte": f}
    assert [(c["tem"], c["situacao"]) for c in A.cruzar(pede, "limpeza e conservação predial", meus, HOJE)["contas"]][:3] == [(6000, "falta"), (0, "sem_dado"), (24, "falta")]


def test_assunto_raro_perdido_num_objeto_longo_vira_talvez():
    o = "Serviços de controle, operação e fiscalização de portarias e edifícios, com catracas eletrônicas, estações de cadastramento e cobertura dos postos nos prédios da capital"
    r = A.cruzar(None, o, [meu("a", "Portaria e recepção nos campi")], HOJE, lambda k: 6.0)
    assert [(x["id"], x["nivel"]) for x in r["lista"]] == [("a", "talvez")]
    assert not A.cruzar(None, o, [meu("a", "Fornecimento de merenda escolar")], HOJE, lambda k: 6.0)["lista"]


def test_mesma_exigencia_em_dois_arquivos_aparece_uma_vez():
    t = "Atestado de capacidade técnica que comprove no mínimo 35 postos de trabalho em serviços de controle de portaria"
    r = A.exigido(edital(t.replace("mínimo", "mÌnimo").replace("técnica", "tÈcnica"), t))
    assert quantias(r) == [(35, "postos")] and "mínimo" in r["quantidades"][0]["fonte"]["trecho"]
    outra = t.replace("serviços de controle de portaria", "serviços de recepção")
    assert len(A.exigido(edital(t, outra))["quantidades"]) == 2  # mesmo número, outro serviço


def test_parecenca_ignora_a_formula_do_edital():
    a = "Registro de preços para futura e eventual contratação de empresa especializada na prestação de serviços de vigilância armada, para atender as necessidades da Secretaria"
    assert "vigilancia" in nucleo(a) and "necessidades" not in nucleo(a)
    assert parecenca(a, "Contratação de empresa especializada na prestação de serviços de limpeza, para atender as necessidades da Secretaria")[0] == 0
    assert parecenca(a, "Vigilância patrimonial")[0] < A.PARECE  # uma palavra só não basta


# --- plano anual e preços, com o PNCP trocado por respostas prontas
@pytest.fixture
def indice(tmp_path, monkeypatch):
    ix = Indice(tmp_path / "c.db")
    ix.web = {}

    def guardado(chave, buscar, validade):
        def pega(url, params):
            x = ix.web.get(url.split("/v1/")[1])
            if x is None:
                raise OSError("fora do ar")
            return x if params.get("pagina", 1) == 1 else []

        try:
            return buscar(pega)
        except OSError:
            return None

    monkeypatch.setattr(ix, "guardado", guardado)
    return ix


CONTRATO = {"orgao_cnpj": "00394460000141", "unidade": "Campus A", "objeto": "Serviços de limpeza e conservação predial", "categoria": "Serviços", "fim": "2027-03-10"}


def item(o_que, quando, valor=1000, tipo="Serviços"):
    return {"descricao": o_que, "grupoContratacaoNome": "", "classificacaoSuperiorNome": "", "categoriaItemPcaNome": tipo, "valorTotal": valor, "dataDesejada": quando}


def test_plano_do_orgao(indice, monkeypatch):
    prev = lambda: pca.previsto(indice, CONTRATO, [radar._casa("limpeza")], HOJE)
    monkeypatch.setattr(pca, "unidades", lambda ix, o, ano: None)
    assert prev()["situacao"] == "falhou"
    monkeypatch.setattr(pca, "unidades", lambda ix, o, ano: [])
    assert prev()["situacao"] == "sem_plano"
    monkeypatch.setattr(pca, "unidades", lambda ix, o, ano: [{"seq": 1, "nome": "Campus A", "n": 3}] if ano == 2027 else [])
    plano = [{"o_que": "Material de limpeza", "grupo": "", "servico": False, "valor": 10, "quando": "2027-03-01"}, {"o_que": "Serviço de limpeza", "grupo": "", "servico": True, "valor": 10, "quando": "2029-03-01"}]
    monkeypatch.setattr(pca, "itens", lambda ix, o, ano, seq: plano)
    assert prev()["situacao"] == "nao_achei"  # material não é serviço, e 2029 está longe
    plano.append({"o_que": "Serviço de limpeza predial", "grupo": "", "servico": True, "valor": 500, "quando": "2027-03-09"})
    r = prev()
    assert r["situacao"] == "previsto" and r["itens"][0]["quando"] == "2027-03-09" and r["itens"][0]["valor"] == 500


def test_preco_vencedor_e_resumo(indice):
    base = "orgaos/00394460000141/compras/2026/7/itens"
    indice.web = {base: [{"numeroItem": 1, "descricao": "Limpeza de área interna", "unidadeMedida": "M2", "quantidade": 100, "valorUnitarioEstimado": 10, "materialOuServico": "S", "temResultado": True}, {"numeroItem": 2, "descricao": "Portaria", "unidadeMedida": "M2", "quantidade": 1, "valorUnitarioEstimado": 10, "materialOuServico": "S", "temResultado": True}],
                  base + "/1/resultados": [{"valorUnitarioHomologado": 5, "dataCancelamento": "2026-01-01", "sequencialResultado": 1}, {"valorUnitarioHomologado": 8, "nomeRazaoSocialFornecedor": "BETA", "sequencialResultado": 2, "dataResultado": "2026-10-01"}]}  # fmt: skip
    ls = precos.ler_compra(indice, "00394460000141-1-000007/2026", [radar._casa("limpeza")])
    assert [(i["preco"], i["quem"]) for i in ls] == [(8, "BETA")]
    assert precos.ler_compra(indice, "00394460000141-1-000008/2026", []) is None  # PNCP fora do ar não vira "sem preço"
    c = lambda n: {"compra": n, "controle": n, "orgao": "O", "municipio": "M", "uf": "GO", "publicado": "2026-10-01"}
    r = precos.resumo([precos.linha(c(str(n)), {**ls[0], "preco": p, "est": 10}) for n, p in enumerate((6, 8, 9))])
    assert r["medidas"][0]["medida"] == "m²" and r["medidas"][0]["mediana"] == 8 and r["desconto"] == 20
    assert precos.resumo([precos.linha(c("1"), ls[0])])["medidas"] == []  # uma compra só não faz preço típico


# --- no site
def pdf(texto):
    from fpdf import FPDF

    p = FPDF()
    p.add_page()
    p.set_font("helvetica", size=12)
    p.multi_cell(0, 8, texto)
    return bytes(p.output())


def test_atestado_no_site(painel):  # noqa: F811
    u, c = f"/api/empresas/{painel.emp}/atestados", painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"][0]["id"]
    r = painel.post(u[:-1], content=pdf("Atestamos que a empresa ALFA, CNPJ 11.222.333/0001-81, executou serviços de limpeza predial no período de 01/01/2022 a 31/12/2023, com 30 postos.")).json()
    assert r["objeto"] == "serviços de limpeza predial" and r["arquivo"]
    assert painel.get(u).json()["atestados"] == []  # nada entra sem confirmar
    assert painel.post(u[:-1], content=b"oi").status_code == 415
    i = painel.post(u, json={**r, "contrato": c}).json()["id"]
    assert painel.post(u, json={**r, "arquivo": ""}).status_code == 409  # repetido contaria em dobro
    assert painel.post(u, json={**r, "id": i, "orgao": "Câmara Y"}).status_code == 200
    a = painel.get(u).json()["atestados"][0]
    assert a["orgao"] == "Câmara Y" and a["quantidades"][0]["quanto"] == 30
    x = painel.get(f"/api/atestados/{i}/arquivo")
    assert x.content.startswith(b"%PDF") and len(list((painel.app_.state.vigia.cfg.dados / "atestados").iterdir())) == 1
    for ruim in ({"objeto": "x"}, {"objeto": "limpeza", "inicio": "2025-01-01", "fim": "2024-01-01"}, {"objeto": "limpeza", "quantidades": [{"quanto": 1, "unidade": "luas"}]}, {"objeto": "limpeza", "arquivo": "../../x"}):
        assert painel.post(u, json=ruim).status_code == 400, ruim
    entrar(painel, "bia@outra.com.br")
    assert painel.get(u).status_code == painel.get(f"/api/atestados/{i}/arquivo").status_code == painel.delete(f"/api/atestados/{i}").status_code == 404
    assert painel.get(f"/api/empresas/{painel.emp}/precos").status_code == painel.put(f"/api/empresas/{painel.emp}/responsavel", json={"ids": [c]}).status_code == 404
    entrar(painel)
    assert painel.delete(f"/api/atestados/{i}").status_code == 200
    assert not list((painel.app_.state.vigia.cfg.dados / "atestados").iterdir())


def test_apagar_a_empresa_apaga_os_pdfs(painel):  # noqa: F811
    r = painel.post(f"/api/empresas/{painel.emp}/atestado", content=pdf("Atestamos que executou serviços de limpeza predial.")).json()
    assert painel.post(f"/api/empresas/{painel.emp}/atestados", json=r).status_code == 200
    pasta = painel.app_.state.vigia.cfg.dados / "atestados"
    assert len(list(pasta.iterdir())) == 1
    painel.delete(f"/api/empresas/{painel.emp}")
    assert not list(pasta.iterdir())


def test_rascunho_esquecido_some_em_um_dia(painel):  # noqa: F811
    v = painel.app_.state.vigia
    for n in range(2):
        r = painel.post(f"/api/empresas/{painel.emp}/atestado", content=pdf(f"Atestamos que executou serviços de limpeza predial {n}.")).json()
    painel.post(f"/api/empresas/{painel.emp}/atestados", json=r)
    v.varrer_atestados()
    assert len(list((v.cfg.dados / "atestados").iterdir())) == 2
    v.varrer_atestados(idade=-1)
    assert len(list((v.cfg.dados / "atestados").iterdir())) == 1  # o confirmado fica


def test_responsavel_em_lote(painel):  # noqa: F811
    cs = painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"]
    r = painel.put(f"/api/empresas/{painel.emp}/responsavel", json={"ids": [c["id"] for c in cs] + ["outro"], "responsavel": "Ana"})
    assert r.json() == {"mudados": 2}
    assert {c["ajustes"]["responsavel"] for c in painel.get(f"/api/empresas/{painel.emp}/contratos").json()["contratos"]} == {"Ana"}
    painel.put(f"/api/empresas/{painel.emp}/responsavel", json={"ids": [cs[0]["id"]], "responsavel": ""})
    assert "responsavel" not in painel.get(f"/api/contratos/{cs[0]['id']}").json()["ajustes"]
