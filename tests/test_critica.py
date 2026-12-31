"""O que a crítica da demonstração encontrou: cláusula fora do assunto, nome de órgão, reajuste a pedir e índice sem resposta."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from papero_licita import contrato_lido, nomes, reajuste

RAIZ = Path(__file__).resolve().parent.parent
TELAS = RAIZ / "src" / "papero_licita" / "web" / "telas"


def test_nome_de_orgao_se_le_como_se_escreve():
    assert nomes.proprio("SECRETARIA DE ESTADO DA SAUDE") == "Secretaria de Estado da Saúde"
    assert nomes.orgao("SECRETARIA DE ESTADO DA SAUDE", "SP").endswith("(SP)")
    assert nomes.proprio("Prefeitura de Serra Alva") == "Prefeitura de Serra Alva"


def test_a_lista_de_acentos_da_tela_e_a_do_servidor():
    js = (TELAS / "app.js").read_text(encoding="utf-8")
    assert re.search(r"COM_ACENTO=Object\.fromEntries\(`([^`]*)`", js)[1].split() == list(nomes.ACENTOS)


@pytest.mark.parametrize("de", ["01/01/2018", "01/12/2017"])
def test_banco_central_responde_304_para_um_endereco(monkeypatch, tmp_path, de):
    pedidos = []

    def get(url, params, timeout):
        pedidos.append(params["dataInicial"])
        ok = params["dataInicial"] == de
        return SimpleNamespace(status_code=200 if ok else 304, json=lambda: [{"data": "01/11/2026", "valor": "0.30"}])

    monkeypatch.setattr(reajuste.requests, "get", get)
    assert str(reajuste.serie("INPC", tmp_path)["2026-11"]) == "0.30" and pedidos[-1] == de


def test_painel_de_exemplo_e_de_um_ramo_so_e_sem_clausula_trocada():
    C = json.loads((RAIZ / "implantacao" / "painel_exemplo.json").read_text(encoding="utf-8"))["contratos"]
    assert len(C) == 18
    for x in C:
        assert not re.search(r"impress|telefon|software|paviment", x["base"]["objeto"], re.I), x["base"]["objeto"]
        for r in x["regras"]:
            if r["assunto"] == "pagamento":
                assert not re.search(r"reposi..o da garantia|garantia for utilizad", " ".join(f["trecho"] for f in r["fontes"]), re.I)


def _contrato(*linhas):
    from papero_licita.modelo import Clausula, Documento

    cs = [Clausula(id=f"c#{i}", doc="contrato.pdf", pagina=2, texto=t, numero=n) for i, (n, t) in enumerate(linhas)]
    return Documento(nome="contrato.pdf", tipo="contrato", clausulas=cs)


def test_indice_depois_da_quebra_de_linha_e_de_pagina():
    d = _contrato(
        ("7.1", "7.1. Os preços são fixos e irreajustáveis no prazo de um ano contado da data do orçamento estimado."),
        ("7.2", "preços iniciais serão reajustados, mediante a aplicação, pela Contratante, do índice Nacional"),
        ("7.2", "Ministério Público do Estado Página 2 | 14 Rua João Diogo, 100, Belém-Pará CEP 66015-165"),
        ("7.2", "de Preços ao Consumidor Amplo (IPCA), apurado pelo IBGE."),
    )
    r = {x["assunto"]: x for x in contrato_lido.ler([d])}
    assert r["reajuste"]["dado"] == "IPCA" and any("Nacional de Preços ao Consumidor Amplo (IPCA)" in f["trecho"] for f in r["reajuste"]["fontes"])


def test_clausula_de_garantia_nao_entra_como_pagamento():
    d = _contrato(
        ("5.3", "5.3. O pagamento será efetuado no prazo de até 30 (trinta) dias, contados do recebimento da nota fiscal."),
        ("8.7", "8.7. Se o valor da garantia for utilizado em pagamento de qualquer obrigação, a contratada deverá fazer a respectiva reposição no prazo de 10 (dez) dias úteis."),
    )
    r = {x["assunto"]: x for x in contrato_lido.ler([d])}
    assert "30 (trinta)" in r["pagamento"]["fontes"][0]["trecho"] and r["pagamento"]["total"] == 1


def test_postos_estimados_nao_sao_exigencia_e_o_servico_e_reconhecido():
    from datetime import date

    from papero_licita import atestados

    t = "a) Atestado(s) de capacidade técnica que comprove(m) que a licitante executou satisfatoriamente serviços de limpeza e conservação com regime de dedicação exclusiva de mão de obra, com, no mínimo, 19 (dezenove) postos de trabalho, quantitativo correspondente a 50% (cinquenta por cento) dos 38 (trinta e oito) postos estimados"
    d = _contrato(("5.8.1", t))
    d.tipo = "termo_de_referencia" if "termo_de_referencia" in atestados.DOCS else atestados.DOCS[0]
    e = atestados.exigido([d])
    assert [q["quanto"] for q in e["quantidades"]] == [19]
    meu = {"id": "a", "objeto": "Serviços de limpeza, asseio e conservação predial, com fornecimento de mão de obra, materiais e equipamentos", "quantidades": [{"quanto": 42, "unidade": "postos"}], "inicio": "2023-01-01", "fim": "2026-01-01"}
    r = atestados.cruzar(e, "Limpeza e serviços de lavanderia nas EMEIs", [meu], date(2026, 12, 31))
    assert [(c["tem"], c["situacao"]) for c in r["contas"] if c["tipo"] == "quantidade"] == [(42, "alcanca")]


def test_estado_na_frente_do_nome_vira_sigla():
    assert nomes.orgao("PARA MINISTERIO PUBLICO", "PA") == "Ministério Público (PA)"
    assert nomes.orgao("SAO PAULO SECRETARIA DA SEGURANCA PUBLICA") == "Secretaria da Segurança Pública (SP)"
    assert nomes.orgao("GOVERNO DO ESTADO DO PARA") == "Governo do Estado do Pará"
    assert nomes.orgao("SAO PAULO CAMARA MUNICIPAL").startswith("São Paulo")
    assert "'" + nomes.ESTADOS + "'" in (TELAS / "app.js").read_text(encoding="utf-8")
