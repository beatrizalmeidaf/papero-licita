"""Os indicadores da carteira e o raio-x do órgão."""
from datetime import date

from test_empresa import painel, registro  # noqa: F401
from test_web import entrar, site  # noqa: F401

from papero_licita import gestao as G
from papero_licita import indicadores as I
from papero_licita import orgao as O

HOJE = date(2026, 12, 29)


def ct(i, ini, fim, valor, orgao="11111111000191", nome="Prefeitura A", **k):
    c = {"id": i, "controle": i, "inicio": ini, "assinatura": ini, "fim": fim, "valor": valor, "tipo": "Contrato", "objeto": "limpeza", "orgao": nome, "orgao_cnpj": orgao, **k}
    return {**c, "s": G.situacao(c, [], {}, HOJE)}


def test_receita_soma_por_mes_e_conta_os_dias_do_ultimo():
    r = I.receita([ct("a", "2026-01-01", "2026-12-31", 120000.0), ct("b", "2026-02-11", "2027-02-10", 36500.0), ct("c", "2026-01-01", "2026-12-31", None)], HOJE)
    assert [x["m"] for x in r["meses"]][:3] == ["2026-12", "2027-01", "2027-02"] and len(r["meses"]) == 12
    assert r["meses"][0] == {"m": "2026-12", "valor": 13041.67, "n": 2}  # 10.000 + 36.500 / 12
    assert r["meses"][1] == {"m": "2027-01", "valor": 3041.67, "n": 1}
    assert r["meses"][2]["valor"] == 1086.31  # 10 dos 28 dias de fevereiro
    assert r["meses"][3] == {"m": "2027-03", "valor": 0.0, "n": 0} and r["sem_valor"] == 1


def test_dependencia_fecha_em_cem():
    d = I.dependencia([ct("a", "2026-01-01", "2027-12-31", 750.0), ct("b", "2026-01-01", "2027-12-31", 250.0, "22222222000191", "Prefeitura B")])
    assert d["total"] == 1000 and [(o["orgao"], o["parte"]) for o in d["orgaos"]] == [("Prefeitura A", 75.0), ("Prefeitura B", 25.0)]


def test_atraso_nas_faixas_certas():
    n = lambda v, venc, **k: {"numero": "1", "valor": v, "emissao": "2026-06-01", "vencimento": venc, "pago_em": None, "valor_pago": None, **k}
    r = I.atrasos([n(10.0, "2026-12-29"), n(20.0, "2026-12-28"), n(30.0, "2026-11-29"), n(40.0, "2026-11-27"), n(50.0, "2026-09-30"), n(60.0, "2026-09-29"), n(99.0, "2026-09-01", pago_em="2026-09-01", valor_pago=99.0)], HOJE)
    assert [(x["faixa"], x["n"], x["valor"]) for x in r] == [("a_vencer", 1, 10.0), ("30", 2, 50.0), ("60", 1, 40.0), ("90", 1, 50.0), ("mais", 1, 60.0)]


def pub(i, cnpj, ini, fim, objeto, valor=1000.0, **k):
    return {"controle": i, "cnpj": cnpj, "nome": "Empresa " + cnpj[0], "orgao": "Prefeitura A", "orgao_cnpj": "11111111000191", "unidade": "Obras", "municipio": "Pedra Clara", "uf": "GO", "tipo": "Contrato", "categoria": "Serviços", "numero": i,
            "objeto": objeto, "valor": valor, "assinatura": ini, "inicio": ini, "fim": fim, "publicado": ini, "compra": i, "receita": 0, **k}  # fmt: skip


def test_continuidade_acha_o_sucessor_e_nao_mistura_objetos():
    A, B = "1" * 14, "2" * 14
    cs = [pub("1", A, "2025-03-01", "2026-02-28", "Manutenção preventiva de elevadores do paço"), pub("2", A, "2026-03-05", "2027-03-04", "Manutenção preventiva de elevadores do paço municipal"),
          pub("3", A, "2025-04-01", "2026-03-31", "Vigilância armada nas escolas"), pub("4", B, "2026-04-10", "2027-04-09", "Serviço de vigilância armada nas escolas"),
          pub("5", A, "2025-04-01", "2026-03-31", "Dedetização de prédios públicos"), pub("6", B, "2026-04-02", "2027-04-01", "Locação de impressoras multifuncionais"),
          pub("7", A, "2025-04-01", "2026-03-31", "Credenciamento de exames laboratoriais clínicos"), pub("8", B, "2026-04-02", "2027-04-01", "Credenciamento de exames laboratoriais clínicos")]  # fmt: skip
    r = O.continuidade(cs, HOJE)
    assert (r["casos"], r["ficou"]) == (2, 1) and {(a["controle"], b["controle"]) for a, b in r["pares"]} == {("1", "2"), ("3", "4")}
    x = O.raio(cs, HOJE)
    assert x["contratos"] == 4 and sum(m["n"] for m in x["meses"]) == 4 and x["por_valor"]
    assert [(f["raiz"], f["contratos"], f["parte"]) for f in x["fornecedores"]] == [(B[:8], 3, 75.0), (A[:8], 1, 25.0)] and x["novos"] == 1


def test_orgao_sem_valor_publicado_conta_contratos():
    cs = [pub(str(k), "3" * 14, "2026-05-01", "2027-04-30", f"serviço número {k}", None) for k in range(9)] + [pub("x", "4" * 14, "2026-05-01", "2027-04-30", "outro serviço", 500.0)]
    x = O.raio(cs, HOJE)
    assert not x["por_valor"] and [f["parte"] for f in x["fornecedores"]] == [90.0, 10.0]
