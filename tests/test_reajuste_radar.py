from datetime import date
from decimal import Decimal

import pytest

from papero_licita import radar, reajuste as R
from papero_licita.contratos import Indice

HOJE = date(2026, 12, 28)
# IPCA mensal de 2023 (IBGE); o acumulado oficial do ano é 4,62%
IPCA_2023 = dict(zip((f"2023-{m:02}" for m in range(1, 13)), map(Decimal, "0.53 0.84 0.71 0.61 0.23 -0.08 0.12 0.23 0.26 0.24 0.28 0.56".split())))


def test_reajuste_bate_com_o_acumulado_oficial():
    r = R.conta(IPCA_2023, date(2022, 12, 10), 100000, date(2024, 1, 5))
    assert round(r["percentual"], 2) == 4.62 and (r["primeiro"], r["ultimo"]) == ("2023-01", "2023-12")
    assert r["novo"] == 104621.1 and r["diferenca"] == 4621.1  # 4,6211% de cem mil, como se lê no ofício
    assert r["percentual"] == 4.6211 and r["anos"] == 1


def test_sem_um_ano_ou_sem_o_indice_nao_ha_conta():
    assert R.conta(IPCA_2023, date(2023, 6, 1), 1, date(2024, 5, 31)) == {"motivo": "cedo", "quando": "2024-06-01"}
    assert R.conta(IPCA_2023, date(2023, 3, 15), 1, date(2024, 3, 20)) == {"motivo": "falta", "mes": "2024-01"}  # três meses sem índice
    furada = {k: v for k, v in IPCA_2023.items() if k != "2023-06"}
    assert R.conta(furada, date(2022, 12, 10), 1, date(2024, 1, 5)) == {"motivo": "falta", "mes": "2023-06"}


def test_ultimo_mes_sem_indice_vira_previa():
    r = R.conta(IPCA_2023, date(2023, 1, 15), 100000, date(2024, 2, 1))
    assert r["faltam"] == ["2024-01"] and (r["primeiro"], r["ultimo"], r["anos"]) == ("2023-02", "2023-12", 1)
    assert r["percentual"] == 4.0695 and r["novo"] == 104069.5 and r["aniversario"] == "2024-01-15"
    assert "faltam" not in R.conta(IPCA_2023, date(2022, 12, 10), 1, date(2024, 1, 5))


def test_conta_parte_do_ultimo_reajuste():
    base = date(2023, 3, 10)
    assert R.contar_de(base, None) == base
    assert R.contar_de(base, date(2025, 4, 2)) == date(2025, 3, 10)
    assert R.contar_de(base, date(2025, 1, 20)) == date(2025, 3, 10)  # publicado um pouco antes do aniversário
    assert R.contar_de(base, date(2024, 9, 1)) == date(2024, 3, 10)


def test_prazo_para_perguntar_conta_dias_uteis_para_tras():
    assert R.limite_pedido("2026-06-19") == date(2026, 6, 16)
    assert R.limite_pedido("2026-06-22") == date(2026, 6, 17)
    assert R.limite_pedido("2027-01-04") == date(2026, 12, 28)  # réveillon e fim de semana
    assert R.limite_pedido("2027-03-30") == date(2027, 3, 23)  # semana santa
    assert R.limite_pedido(None) is None
    assert [R.pascoa(a) for a in (2024, 2025, 2026, 2027)] == [date(2024, 3, 31), date(2025, 4, 20), date(2026, 4, 5), date(2027, 3, 28)]


def registro(n, objeto, fim="2027-03-10", inicio="2026-03-10", valor=50000, forn="22333444000181", **k):
    return {"numeroControlePNCP": f"00394460000141-2-{n:06}/2026", "tipoPessoa": "PJ", "niFornecedor": forn, "nomeRazaoSocialFornecedor": "BETA LTDA", "orgaoEntidade": {"cnpj": "00394460000141", "razaoSocial": "ORGAO"},
            "unidadeOrgao": {"ufSigla": "GO"}, "tipoContrato": {"nome": "Contrato (termo inicial)"}, "objetoContrato": objeto, "valorGlobal": valor, "dataVigenciaInicio": inicio, "dataAssinatura": inicio, "dataVigenciaFim": fim, **k}


@pytest.fixture
def indice(tmp_path):
    i = Indice(tmp_path / "c.db")
    i.guardar([registro(1, "Serviço de LIMPEZA e conservação predial"), registro(2, "Compra de material de limpeza predial"), registro(3, "Limpeza predial", fim="2027-01-30", inicio="2026-12-01"),
               registro(4, "Limpeza predial", forn="11222333000181"), registro(5, "Limpeza predial", fim="2028-03-10"), registro(6, "Limpeza  predial", tipoContrato={"nome": "Empenho"}), registro(7, "Vigilância armada")])
    return i


def test_radar_acha_so_o_que_interessa(indice):
    b = radar.limpar({"palavras": ["limpeza predial", "Limpeza Predial", "x"], "menos": ["material"], "ufs": ["GO", "ZZ"], "minimo": "abc"})
    assert b == {"palavras": ["limpeza predial"], "menos": ["material"], "ufs": ["GO"], "minimo": 0.0}
    assert [c["controle"][17:23] for c in radar.procurar(indice, b, "11222333000181", HOJE)] == ["000001"]
    assert not radar.procurar(indice, {**b, "ufs": ["SP"]}, "11222333000181", HOJE)
    assert not radar.procurar(indice, {**b, "palavras": []}, "11222333000181", HOJE)


def test_radar_tira_o_que_ja_foi_prorrogado(indice):
    c = indice.um("00394460000141-2-000001/2026")
    assert radar.com_termos(c, None, HOJE)["conferido"] is False
    assert radar.com_termos(c, [], HOJE)["fim"] == "2027-03-10"
    t = {"sequencialTermoContrato": 1, "tipoTermoContratoNome": "Termo Aditivo", "dataAssinatura": "2026-12-01", "dataVigenciaFim": "2028-03-10", "qualificacaoVigencia": True}
    assert radar.com_termos(c, [t], HOJE) is None
    assert radar.com_termos(c, [{"tipoTermoContratoNome": "Termo de Rescisão", "dataAssinatura": "2026-12-01"}], HOJE) is None


def test_radar_junta_fornecedores_do_mesmo_caso(indice):
    c = radar.com_termos(indice.um("00394460000141-2-000001/2026"), [], HOJE)
    j = radar.juntar([c, {**c, "valor": 70000}], 100000)
    assert len(j) == 1 and j[0]["valor"] == 120000 and j[0]["mais"] == 1
    assert not radar.juntar([c], 100000) and radar.juntar([{**c, "valor": None}], 100000)
