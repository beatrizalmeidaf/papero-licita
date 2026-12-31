"""Notas a receber, limite de aditivo, preço mínimo, concorrentes, sanções, cópia de segurança, piloto e consulta rápida."""

import io
import time
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import pytest
from test_abertas_equipe import cheio, equipe  # noqa: F401
from test_empresa import painel, registro  # noqa: F401
from test_web import entrar, site  # noqa: F401

from papero_licita import aditivo, concorrentes, lance, pagamentos, sancoes, vendas
from papero_licita.web import copia

HOJE = date(2026, 12, 28)
UM = {f"2026-{m:02}": Decimal(1) for m in range(1, 12)}  # 1% todo mês; dezembro ainda não saiu


def nota(**k):
    return {"numero": "10", "emissao": "2026-10-01", "vencimento": "2026-10-31", "valor": 1000.0, "valor_pago": None, "pago_em": None, **k}


# --- pagamentos
def test_atraso_e_os_dois_meses_da_lei():
    s = pagamentos.situacao(nota(), date(2026, 12, 1))
    assert (s["estado"], s["atraso"], s["aberto"], s["passou"]) == ("atrasada", 28, 1000.0, False)  # o sábado e o feriado de finados levam o vencimento a 3 de novembro; dois meses se completam hoje: ainda não passou
    assert pagamentos.situacao(nota(), date(2026, 12, 2))["passou"]
    assert pagamentos.situacao(nota(), date(2026, 10, 31))["estado"] == "a_vencer"
    assert pagamentos.situacao(nota(emissao="2026-01-01", vencimento="2026-12-28"), HOJE)["passou"] is False  # ainda não venceu


def test_nota_paga_em_parte_continua_devida():
    s = pagamentos.situacao(nota(pago_em="2026-11-10", valor_pago=400), HOJE)
    assert s["estado"] == "atrasada" and s["aberto"] == 600.0
    s = pagamentos.situacao(nota(pago_em="2026-11-10", valor_pago=1000), HOJE)
    assert s["estado"] == "paga_tarde" and s["atraso"] == 7 and not s["passou"]
    assert pagamentos.situacao(nota(pago_em="2026-10-20", valor_pago=1000), HOJE)["estado"] == "paga"


def test_correcao_proporcional_aos_dias():
    c = pagamentos.correcao(Decimal(1000), date(2026, 10, 31), date(2026, 11, 30), UM, 1, 2)
    assert (c["dias"], c["atualizacao"], c["juros"], c["multa"], c["total"], c["faltam"]) == (30, 10.0, 10.0, 20.0, 40.0, [])
    c = pagamentos.correcao(Decimal(1000), date(2026, 10, 31), date(2026, 11, 15), UM)
    assert c["atualizacao"] == 4.99 and c["total"] == 4.99  # 1,01 elevado a meio mês
    c = pagamentos.correcao(Decimal(1000), date(2026, 10, 31), HOJE, UM)
    assert c["atualizacao"] == 10.0 and c["faltam"] == ["2026-12"]
    assert pagamentos.correcao(Decimal(1000), date(2026, 10, 31), date(2026, 10, 31), UM, 1, 2)["total"] == 0
    cai = pagamentos.correcao(Decimal(1000), date(2026, 10, 31), date(2026, 11, 30), {"2026-11": Decimal(-1)})
    assert cai["atualizacao"] == 0  # deflação não vira desconto


def test_prazo_lido_no_contrato():
    p = pagamentos.prazo_do_contrato
    assert p("até 30 dias contados do ateste") == 30 and p("10 dias úteis") is None and p("900 dias") is None and p(None) is None


# --- aditivo
def mexe(v, n=1, texto="Acréscimo de quantitativo", **k):
    return {"sequencialTermoContrato": n, "numeroTermoContrato": str(n), "tipoTermoContratoNome": "Termo Aditivo", "dataAssinatura": f"2026-0{n}-01", "valorAcrescido": v, "qualificacaoAcrescimoSupressao": True, "objetoTermoContrato": texto, **k}


def test_limite_de_aditivo_separa_acrescimo_de_supressao():
    c = {"valor": 1000.0, "objeto": "Limpeza"}
    x = aditivo.limite(c, [mexe(100), mexe(-50, 2, "Supressão de postos")])
    assert x["acrescimo"] == {"usado": 100, "percentual": 10, "limite": 25, "valor_limite": 250, "cabe": 150, "passou": False}
    assert x["supressao"]["usado"] == 50 and x["supressao"]["cabe"] == 200
    assert aditivo.limite(c, [mexe(260)])["acrescimo"]["passou"]
    assert not aditivo.limite(c, [mexe(250)])["acrescimo"]["passou"]


def test_termo_que_tambem_prorroga_fica_para_conferir():
    x = aditivo.limite({"valor": 1000.0, "objeto": "Limpeza"}, [mexe(200, qualificacaoVigencia=True)])
    assert x["acrescimo"]["usado"] == 0 and len(x["conferir"]) == 1
    x = aditivo.limite({"valor": 1000.0, "objeto": "Limpeza"}, [mexe(200, qualificacaoVigencia=True)], {"adit_mais": 80, "adit_base": 2000})
    assert x["acrescimo"]["percentual"] == 4 and not x["conferir"]


def test_so_reforma_vai_a_cinquenta():
    assert aditivo.limite({"valor": 100.0, "objeto": "Reforma do prédio da câmara"}, [])["acrescimo"]["limite"] == 50
    assert aditivo.limite({"valor": 100.0, "objeto": "Reforma do prédio da câmara"}, [])["supressao"]["limite"] == 25
    assert aditivo.limite({"valor": 100.0, "objeto": "Reforma de pneus"}, [])["acrescimo"]["limite"] == 25
    assert aditivo.limite({"valor": None}, []) is None


# --- lance
def test_preco_minimo_cobre_custo_imposto_e_margem():
    p = lance.minimo(100_000, 10, 14.25, 8)
    assert p == 141_479.10 and lance.sobra(p, 100_000, 10, 14.25)["percentual"] == 8.0
    assert lance.minimo(100, 0, 60, 40) is None and lance.minimo(0, 0, 0, 0) is None
    assert lance.sobra(110_000, 100_000, 10, 14.25)["reais"] == -15_675.0


def test_faixas_da_lei():
    e = lance.exequivel
    assert e(74.99, 100, "obra")["nivel"] == "suspeito" and e(75, 100, "obra") == {"nivel": "garantia", "percentual": 75.0, "limite": 75.0, "garantia": 25.0}
    assert e(85, 100, "obra")["nivel"] == "ok" and e(49.99, 100, "servico")["nivel"] == "suspeito" and e(50, 100, "servico")["nivel"] == "ok"
    assert e(10, 0, "obra") is None


# --- concorrentes
def test_desconto_e_a_mediana_por_compra(monkeypatch):
    monkeypatch.setattr(concorrentes.precos, "linha", lambda c, i: {"desconto": i["d"]})
    itens = {"a": [{"quem": "ALFA LIMPEZA LTDA", "d": 10}, {"quem": "BETA", "d": 90}], "b": [{"quem": "Alfa Limpeza", "d": 20}, {"quem": "ALFA LIMPEZA LTDA", "d": 40}]}
    assert concorrentes.desconto("Alfa Limpeza Ltda", itens) == {"percentual": 20.0, "compras": 2}
    assert concorrentes.desconto("Gama", itens) is None


# --- sanções
def pacote(cadastro, linhas):
    cab = ["CADASTRO", "CÓDIGO DA SANÇÃO", "CPF OU CNPJ DO SANCIONADO", "RAZÃO SOCIAL - CADASTRO RECEITA", "NOME DO SANCIONADO", "CATEGORIA DA SANÇÃO", "DATA INÍCIO SANÇÃO", "DATA FINAL SANÇÃO", "ÓRGÃO SANCIONADOR", "UF ÓRGÃO SANCIONADOR", "ESFERA ÓRGÃO SANCIONADOR", "ABRAGÊNCIA DA SANÇÃO", "NÚMERO DO PROCESSO"]
    corpo = "\n".join(";".join(f'"{x}"' for x in li) for li in [cab, *linhas])
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(f"{cadastro}.csv", corpo.encode("latin-1"))
    return b.getvalue()


def test_sancoes_da_empresa_e_do_parceiro(painel, monkeypatch):  # noqa: F811
    i, h = painel.app_.state.vigia.indice, date.today()
    linha = lambda n, cnpj, ini="01/01/2024", fim="": ["CEIS", str(n), cnpj, f"EMPRESA {n}", "", "Impedimento", ini, fim, "PREFEITURA Z", "GO", "MUNICIPAL", "", "1/2024"]
    enche = [linha(n, f"{n:014}") for n in range(10_000, 11_000)]
    monkeypatch.setattr(sancoes, "baixar", lambda c, hoje: (h, pacote(c, enche + [linha(1, "33000167000101"), linha(2, "33000167000101", fim="01/02/2025"), linha(3, "12345678901")] if c == "ceis" else [])))
    assert painel.get(f"/api/empresas/{painel.emp}/sancoes").json()["dia"] is None
    assert sancoes.atualizar(i, h) and not sancoes.atualizar(i, h)  # uma vez por dia
    u = f"/api/empresas/{painel.emp}/sancoes"
    assert painel.post(u, json={"cnpj": "33.000.167/0001-02"}).status_code == 400
    assert painel.post(u, json={"cnpj": "11.222.333/0001-81"}).status_code == 409  # é a própria
    q = painel.post(u, json={"cnpj": "33.000.167/0001-01", "nome": "Parceira"}).json()["quem"]
    assert [len(x["sancoes"]) for x in q] == [0, 1] and q[1]["sancoes"][0]["mesmo"]  # a vencida e a de pessoa física ficam fora
    assert [a for a in painel.get(f"/api/painel/{painel.emp}").json()["agenda"] if a["tipo"] == "sancao"]
    assert len(painel.delete(u + "/33000167000101").json()["quem"]) == 1


def test_lista_pela_metade_nao_apaga_a_anterior(painel, monkeypatch):  # noqa: F811
    i, h = painel.app_.state.vigia.indice, date.today()
    monkeypatch.setattr(sancoes, "baixar", lambda c, hoje: (h, pacote(c, [])))
    assert not sancoes.atualizar(i, h) and sancoes.dia(i) is None


# --- rotas
def contrato_de(p):
    return p.get(f"/api/empresas/{p.emp}/contratos").json()["contratos"][0]["id"]


def test_notas_do_cadastro_ao_recebimento(painel):  # noqa: F811
    c, d = contrato_de(painel), lambda n: (date.today() - timedelta(n)).isoformat()
    u = f"/api/empresas/{painel.emp}/notas"
    n = {"contrato": c, "numero": "77", "emissao": d(100), "valor": 1000}
    assert painel.post(u, json={"notas": [n]}).json() == {"novas": 1, "repetidas": 0}
    assert painel.post(u, json={"notas": [n]}).status_code == 409
    assert painel.post(u, json={"notas": [n, {**n, "numero": "76", "pago_em": d(75), "valor_pago": 1000}]}).json() == {"novas": 1, "repetidas": 1}
    assert painel.post(u, json={"notas": [{**n, "numero": "78", "emissao": d(-3)}]}).status_code == 400
    assert painel.post(u, json={"notas": [{**n, "contrato": "outro"}]}).status_code in (400, 404)
    r = painel.get(f"/api/empresas/{painel.emp}/recebimentos").json()
    x = next(q for q in r["notas"] if q["numero"] == "77")
    assert x["vencimento"] == d(70) and x["passou"] and r["resumo"]["atrasado"] == 1000 and r["resumo"]["maior_atraso"] == 70
    k = painel.get(f"/api/contratos/{c}/cobranca?indice=nenhum&juros=1&multa=2").json()
    assert k["correcao"] == round(1000 * 0.01 * 70 / 30, 2) + 20 and k["principal"] == 1000 and k["passaram"] == 1
    assert painel.get(f"/api/contratos/{c}/cobranca?indice=XYZ").status_code == 400
    p = painel.get(f"/api/painel/{painel.emp}").json()
    assert p["receber"]["atrasado"] == 1000 and [a for a in p["agenda"] if a["tipo"] == "receber"]
    painel.put(f"/api/notas/{x['id']}", json={"pago_em": d(0), "valor_pago": 1000}).raise_for_status()
    assert painel.get(f"/api/painel/{painel.emp}").json()["receber"]["n"] == 0
    painel.put(f"/api/notas/{x['id']}", json={"pago_em": None, "valor_pago": None}).raise_for_status()
    assert painel.get(f"/api/painel/{painel.emp}").json()["receber"]["n"] == 1
    painel.delete(f"/api/notas/{x['id']}").raise_for_status()
    assert [q["numero"] for q in painel.get(f"/api/empresas/{painel.emp}/recebimentos").json()["notas"]] == ["76"]


def test_dados_novos_sao_so_da_conta(painel):  # noqa: F811
    c = contrato_de(painel)
    painel.post(f"/api/empresas/{painel.emp}/notas", json={"notas": [{"contrato": c, "numero": "1", "emissao": "2026-01-01", "valor": 5}]}).raise_for_status()
    i = painel.get(f"/api/empresas/{painel.emp}/recebimentos").json()["notas"][0]["id"]
    entrar(painel, "bia@outra.com.br")
    e = f"empresas/{painel.emp}"
    for m, u in (("get", f"{e}/recebimentos"), ("get", f"{e}/concorrentes"), ("get", f"{e}/sancoes"), ("post", f"{e}/notas"), ("post", f"{e}/sancoes"), ("delete", f"{e}/sancoes/33000167000101"), ("get", f"contratos/{c}/cobranca"), ("put", f"notas/{i}"), ("delete", f"notas/{i}")):
        k = {"json": {}} if m in ("post", "put") else {}
        assert getattr(painel, m)("/api/" + u, **k).status_code == 404, (m, u)


def test_quem_so_ve_nao_mexe(cheio, monkeypatch):  # noqa: F811
    c = contrato_de(cheio)
    equipe(cheio, monkeypatch, "ve@empresa.com.br", papel="ve")
    e = f"/api/empresas/{cheio.emp}"
    assert cheio.get(e + "/recebimentos").status_code == 200
    assert cheio.post(e + "/notas", json={"notas": [{"contrato": c, "numero": "1", "emissao": "2026-01-01", "valor": 5}]}).status_code == 403
    assert cheio.post(e + "/sancoes", json={"cnpj": "33000167000101"}).status_code == 403


def test_concorrentes_na_api(painel, monkeypatch):  # noqa: F811
    v = painel.app_.state.vigia
    longe = (date.today() + timedelta(90)).isoformat()
    v.indice.guardar([registro(n, niFornecedor=f"{n:08}000100", nomeRazaoSocialFornecedor=f"FIRMA {n}", dataVigenciaFim=longe) for n in (31, 32)])
    monkeypatch.setattr(v, "ler_precos", lambda *a: None)
    u = f"/api/empresas/{painel.emp}/concorrentes"
    painel.put(f"/api/empresas/{painel.emp}/radar", json={"palavras": ["palavra que ninguém usa"], "ufs": []})
    assert painel.get(u).json()["empresas"] == []
    objeto = v.indice.do_fornecedor(f"{31:08}000100")[0]["objeto"].split()[0]
    painel.put(f"/api/empresas/{painel.emp}/radar", json={"palavras": [objeto], "ufs": []})
    x = painel.get(u).json()
    assert {"FIRMA 31", "FIRMA 32"} <= {q["nome"] for q in x["empresas"]} and sum(q["voce"] for q in x["empresas"]) <= 1
    assert next(q for q in x["empresas"] if q["nome"] == "FIRMA 31")["n_acabando"] == 1 and x["n_orgaos"] >= 1


def test_consulta_rapida_nao_vai_ao_pncp(painel, monkeypatch):  # noqa: F811
    foi = []
    monkeypatch.setattr(vendas, "_pede", lambda **k: foi.append(1) or {"items": [], "total": 0})
    painel.cookies.clear()
    r = painel.get("/api/raiox/11222333000181?rapido=1").json()
    assert not foi and r["fonte"]["completando"] and r["historico"]["contratos"] == 2
    r = painel.get("/api/raiox/11222333000181").json()
    assert foi and "completando" not in r["fonte"]
    n = len(foi)
    assert not painel.get("/api/raiox/11222333000181?rapido=1").json()["fonte"]["completando"] and len(foi) == n
    assert painel.get("/api/raiox/11222333000180?rapido=1").status_code == 400


# --- piloto, visitas e cópia
def test_piloto_acaba_sozinho_e_assinatura_nao(painel):  # noqa: F811
    b = painel.app_.state.vigia.banco
    pago = next(k for k in b.planos if k != "teste")
    email = painel.get("/api/eu").json()["usuario"]["email"]
    assert b.mudar_plano(pago, email=email, dias=30) and not b.encerrar_pilotos()
    u = painel.get("/api/eu").json()["usuario"]
    assert u["plano"] == pago and u["piloto_ate"] > date.today().isoformat()
    with b.abre() as x:
        x.execute("update usuarios set plano_ate=? where email=?", (time.time() - 1, email))
    assert b.encerrar_pilotos() == 1 and painel.get("/api/eu").json()["usuario"]["plano"] == "teste"
    b.mudar_plano(pago, email=email, dias=30)
    b.mudar_plano(pago, email=email, assinatura="sub_1")  # assinou no meio do piloto
    assert painel.get("/api/eu").json()["usuario"]["piloto_ate"] is None and not b.encerrar_pilotos()


def test_visitas_deixa_os_cnpjs_prontos(painel, monkeypatch):  # noqa: F811
    v = painel.app_.state.vigia
    (v.cfg.dados / "visitas.txt").write_text("33.000.167/0001-01  # quinta\nlixo\n11222333000181\n", encoding="utf-8")
    assert v.visitas() == ["11222333000181", "33000167000101"]
    monkeypatch.setattr(v, "ramo", lambda *a: {})
    with v._consulta:  # a carga do índice segura esta trava por mais de uma hora: a visita não pode esperar por ela
        v.aquecer(v.visitas())
    assert not painel.get("/api/raiox/33000167000101?rapido=1").json()["fonte"]["completando"]


def test_copia_de_seguranca_volta_inteira(painel, tmp_path):  # noqa: F811
    cfg = painel.app_.state.vigia.cfg
    a = copia.do_dia(cfg, HOJE)
    assert a.exists() and oct(a.stat().st_mode)[-3:] == "600" and copia.do_dia(cfg, HOJE) == a
    r = copia.restaurar(a, tmp_path / "volta")
    assert r["contas"] == 1 and r["empresas"] == 1
    with pytest.raises(SystemExit):
        copia.restaurar(a, tmp_path / "volta")  # não escreve por cima
    for n in range(1, 20):
        copia.do_dia(cfg, HOJE + timedelta(n))
    assert len(list(a.parent.glob("papero-*.tar.gz"))) == 14 and not a.exists()


def test_vencimento_em_dia_sem_expediente_passa_para_o_util():
    # 12/12/2026 é sábado: pago na segunda não é atraso, e na terça é um dia só
    n = nota(emissao="2026-11-12", vencimento="2026-12-12")
    assert pagamentos.situacao(n, date(2026, 12, 14))["atraso"] == 0
    assert pagamentos.situacao({**n, "pago_em": "2026-12-14", "valor_pago": n["valor"]}, HOJE)["estado"] == "paga"
    x = pagamentos.cobrar([n], date(2026, 12, 15), None, 1, 2)["abertas"][0]
    assert (x["atraso"], x["dias"], x["vence_util"]) == (1, 1, "2026-12-14")
