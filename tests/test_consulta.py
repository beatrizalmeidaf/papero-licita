"""O painel do CNPJ sem cadastro: a busca do PNCP, a história, a projeção e o que há no ramo."""
from datetime import date
from decimal import Decimal

import requests

from papero_licita import raiox, ramo, vendas
from papero_licita.contratos import Indice

HOJE, EU, OUTRO = date(2026, 12, 28), "11222333000181", "11444777000161"


def item(n, ni=EU, **k):
    return {"numero_controle_pncp": f"01612556000100-2-{n:06}/2025", "fornecedor_ni": ni, "fornecedor_id": "7", "fornecedor_nome": "ALFA LTDA", "orgao_cnpj": "01612556000100", "orgao_nome": f"ÓRGÃO {n}", "uf": "GO", "municipio_nome": "Goiânia",
            "tipo_contrato_nome": "Contrato (termo inicial)", "description": "Manutenção de elevadores", "valor_global": 1200.0, "ano": "2025", "numero_contrato_empenho": str(n), "data_assinatura": "2025-03-10", "data_inicio_vigencia": "2025-03-10",
            "data_fim_vigencia": "2027-03-10", "data_publicacao_pncp": "2025-03-12T10:00:00", "data_atualizacao_pncp": "2025-03-12T10:00:00.123", "cancelado": False, **k}  # fmt: skip


def test_busca_separa_o_que_vende_do_que_compra(monkeypatch):
    pedidos = []

    def pede(**k):
        pedidos.append(k)
        if "fornecedores" in k:
            return {"total": 2, "items": [item(1), item(2)]}
        return {"total": 900, "items": [item(1), item(8, OUTRO, orgao_cnpj=EU)]}

    monkeypatch.setattr(vendas, "_pede", pede)
    r = vendas.buscar(EU)
    assert (r["total"], r["compras"], len(r["linhas"])) == (2, 898, 2) and len(pedidos) == 2
    monkeypatch.setattr(vendas, "_pede", lambda **k: {"total": 900, "items": [item(8, OUTRO)]})
    assert vendas.buscar(EU) == {"linhas": [], "total": 0, "compras": 900}


def test_linha_descarta_cancelado_e_reconhece_receita():
    assert vendas.linha(item(1, cancelado=True)) is None and vendas.linha(item(1, ni="12345678901")) is None
    assert vendas.linha(item(1))["numero"] == "1/2025" and vendas.linha(item(1))["receita"] == 0
    assert vendas.eh_receita("Concessão onerosa de uso de espaço público para lanchonete")
    assert not vendas.eh_receita("Cessão de direito de uso de software de gestão") and not vendas.eh_receita("Contratação de leiloeiro para alienação de bens")


def test_trazer_soma_ao_indice_so_atualiza_com_o_mais_novo_e_aguenta_falha(tmp_path, monkeypatch):
    i = Indice(tmp_path / "x.db")

    def cai(**k):
        raise requests.ConnectionError

    monkeypatch.setattr(vendas, "_pede", cai)
    assert vendas.trazer(i, EU)["pncp"] is False
    monkeypatch.setattr(vendas, "_pede", lambda **k: {"total": 1, "items": [item(1)]})
    assert vendas.trazer(i, EU)["lidos"] == 1 and i.do_fornecedor(EU)[0]["fim"] == "2027-03-10"
    for quando, fim in (("2024-01-01T00:00:00", "2027-03-10"), ("2026-01-01T00:00:00", "2029-01-01")):
        with i.abre() as b:
            b.execute("delete from cofre")
        monkeypatch.setattr(vendas, "_pede", lambda **k: {"total": 1, "items": [item(1, data_fim_vigencia="2029-01-01", data_atualizacao_pncp=quando)]})
        vendas.trazer(i, EU)
        assert i.do_fornecedor(EU)[0]["fim"] == fim


def test_historia_conta_repetido_uma_vez_e_ignora_receita():
    ls = [vendas.linha(x) for x in (item(1, numero_contratacao="a"), item(2, numero_contratacao="a"), item(3, tipo_contrato_nome="Empenho", data_assinatura="2024-05-01"), item(4, description="Alienação de imóvel"), item(5, valor_global=9e12))]
    r = vendas.resumir(ls, HOJE)
    assert r["por_ano"] == [[2024, 1, 1200.0], [2025, 2, 1200.0]] and r["contratos"] == 3 and r["valor"] == 2400.0


def test_projecao_so_para_quem_ainda_vai_fazer_um_ano():
    ipca = {f"{a}-{m:02}": Decimal(1) for a in (2025, 2026) for m in range(1, 13)}
    novo = vendas.linha(item(1, data_assinatura="2026-06-01", data_inicio_vigencia="2026-06-01", data_fim_vigencia="2028-06-01", valor_global=240000.0))
    r = raiox.resumir([novo], {}, ipca, HOJE)
    assert r["projecao"]["percentual"] == 12.6825 and r["contratos"][0]["projecao"] == r["projecao"]["mes"] == 1268.25
    assert raiox.resumir([vendas.linha(item(1))], {}, ipca, HOJE)["projecao"]["contratos"] == 0  # já fez um ano: é estimativa, não projeção
    assert raiox.resumir([{**novo, "objeto": "Vigilância armada com dedicação exclusiva de mão de obra"}], {}, ipca, HOJE)["projecao"]["mes"] == 0


def test_ramo_pede_duas_palavras_em_comum(tmp_path):
    meus = [vendas.linha(item(1, description="Manutenção preventiva de elevadores"))]
    achados = ramo.parecidos([{"objeto": o} for o in ("Manutenção de elevadores do paço", "Manutenção de veículos", "Merenda escolar", None)], meus, lambda k: 1.0)
    assert [x["objeto"] for x in achados] == ["Manutenção de elevadores do paço"] and achados[0]["com"] == "ÓRGÃO 1"
    assert ramo.achar(Indice(tmp_path / "x.db"), [], EU, HOJE)["ufs"] == []
