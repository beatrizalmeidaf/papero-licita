import hashlib
import hmac
import io
import json
import re
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from papero_licita.web import app as web
from papero_licita.web import correio, folha
from papero_licita.web.config import Config, Plano

H = {"X-Papero": "1"}
SEGREDO = "whsec_teste"


def edital() -> bytes:
    from fpdf import FPDF

    pdf = FPDF(unit="pt", format="A4")
    pdf.add_page()
    pdf.set_font("helvetica", size=11)
    pdf.multi_cell(0, 16, "8. DA HABILITACAO\n8.1. O licitante devera apresentar prova de regularidade relativa ao Fundo de Garantia do Tempo de Servico (FGTS).")  # fmt: skip
    return bytes(pdf.output())


@pytest.fixture
def site(tmp_path, monkeypatch):
    codigos = {}
    monkeypatch.setattr(correio, "enviar_codigo", lambda cfg, email, c: codigos.__setitem__(email, c))  # fmt: skip
    cfg = Config(
        tmp_path, url="https://licita.teste", segredo="x" * 32, segredo_pagamento=SEGREDO,
        planos={"teste": Plano("Teste", 0, 2, 30), "individual": Plano("Individual", 79, 5, 180, "https://pagar.teste/a")},
    )  # fmt: skip
    a = web.criar_app(cfg)
    with TestClient(a, base_url="https://licita.teste", headers=H) as c:
        c.codigos, c.app_, c.cfg = codigos, a, cfg
        yield c


def entrar(c, email="ana@empresa.com.br"):
    c.cookies.clear()
    assert c.post("/api/codigo", json={"email": email}).status_code == 200
    r = c.post("/api/entrar", json={"email": email, "codigo": c.codigos[email]})
    assert r.status_code == 200
    return r


def analisar(c, dados=None, nome="edital.pdf"):
    r = c.post("/api/analises")
    if r.status_code != 200:
        return r.status_code, None
    i = r.json()["id"]
    assert c.put(f"/api/analises/{i}/arquivos", content=dados or edital(), headers={"X-Nome": nome}).status_code == 200  # fmt: skip
    s = c.post(f"/api/analises/{i}/iniciar", json={}).status_code
    for _ in range(300):
        a = c.get(f"/api/analises/{i}").json()
        if a["estado"] in ("pronta", "falhou"):
            return s, a
        time.sleep(0.05)
    raise AssertionError("não terminou")


def test_relatorio_vai_so_para_o_email_da_conta(site, monkeypatch):
    enviados = []
    monkeypatch.setattr(correio, "_enviar", lambda cfg, email, m, resumo: enviados.append((email, m)))
    entrar(site)
    _, a = analisar(site)
    site.app_.state.banco.estado(a["id"], "pronta", nome="Compra\nBcc: x@y.z", resumo={})
    r = site.post(f"/api/analises/{a['id']}/email", json={"email": "outro@empresa.com.br"})
    assert r.json() == {"email": "ana@empresa.com.br"}
    email, m = enviados[0]
    assert email == "ana@empresa.com.br" and m["Bcc"] is None
    anexo = next(m.iter_attachments())
    assert anexo.get_content_type() == "application/pdf" and anexo.get_content()[:5] == b"%PDF-"


def test_llm_so_roda_no_plano_que_inclui(site, monkeypatch):
    fila, pedidos = site.app_.state.fila, []
    site.cfg.llm, site.cfg.modelo = "http://127.0.0.1:9", "m"
    site.cfg.planos["individual"] = Plano("Individual", 79, 5, 180, llm=True)
    roda = fila._roda
    monkeypatch.setattr(fila, "_roda", lambda a, t: (pedidos.append(a), roda([x for x in a if x not in ("--llm", "http://127.0.0.1:9", "--modelo", "m")], t))[1])  # fmt: skip
    entrar(site)
    analisar(site)
    assert not any("--llm" in a for a in pedidos)
    site.app_.state.banco.mudar_plano("individual", email="ana@empresa.com.br")
    analisar(site)
    assert any("--llm" in a for a in pedidos)
    p = site.get("/api/eu").json()["planos"]
    assert p["individual"]["llm"] and not p["teste"]["llm"]


def aviso(c, evento, t=None, segredo=SEGREDO):
    corpo, t = json.dumps(evento).encode(), str(int(t or time.time()))
    v1 = hmac.new(segredo.encode(), t.encode() + b"." + corpo, hashlib.sha256).hexdigest()
    return c.post("/api/pagamento", content=corpo, headers={"Stripe-Signature": f"t={t},v1={v1}"}).status_code  # fmt: skip


def test_codigo_vale_uma_vez_e_trava_depois_de_cinco_erros(site):
    r = entrar(site)
    ck = r.headers["set-cookie"]
    assert "__Host-papero=" in ck and "HttpOnly" in ck and "Secure" in ck
    e = "ana@empresa.com.br"
    assert site.post("/api/entrar", json={"email": e, "codigo": site.codigos[e]}).status_code == 400
    site.post("/api/codigo", json={"email": e})
    certo = site.codigos[e]
    for _ in range(5):
        errado = "000000" if certo != "000000" else "111111"
        assert site.post("/api/entrar", json={"email": e, "codigo": errado}).status_code == 400
    assert site.post("/api/entrar", json={"email": e, "codigo": certo}).status_code == 400
    assert [site.post("/api/codigo", json={"email": e}).status_code for _ in range(4)][-1] == 429


def test_outro_site_e_visitante_nao_entram(site):
    assert site.post("/api/analises").status_code == 401
    assert site.get("/api/eu", headers={"Host": "outro.site"}).status_code == 403
    entrar(site)
    assert site.post("/api/analises", headers={"X-Papero": ""}).status_code == 403


def test_analise_completa_so_para_o_dono_e_limite_do_teste(site):
    entrar(site)
    s, a = analisar(site, nome="../../edital.pdf")
    assert s == 200 and a["estado"] == "pronta" and a["resumo"]["documentos"] == 1
    rel = site.get(f"/api/analises/{a['id']}/relatorio").json()
    f = next(e["fonte"] for e in rel["exigencias"] if e["tipo"] == "fgts")
    q = {"nome": f["documento"], "p": f["pagina"], "caixa": ",".join(map(str, f["bbox"]))}
    png = site.get(f"/api/analises/{a['id']}/folha", params=q)
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"
    assert site.get(f"/api/analises/{a['id']}/folha", params={**q, "p": 99}).status_code == 422
    assert site.get(f"/api/analises/{a['id']}/pdf", params={"nome": "../../papero.db"}).status_code == 404  # fmt: skip
    site.put(f"/api/analises/{a['id']}/marcas", json={"fgts": True, "inventado": True})
    assert site.get(f"/api/analises/{a['id']}").json()["marcas"] == {"fgts": True}

    r = site.get(f"/api/analises/{a['id']}/relatorio.pdf")
    assert r.status_code == 200 and r.content[:5] == b"%PDF-"

    entrar(site, "bia@outra.com.br")
    assert site.post(f"/api/analises/{a['id']}/email").status_code == 404
    for rota in ("", "/relatorio", "/relatorio.pdf", "/pdf?nome=x", "/folha?nome=x&p=1"):
        assert site.get(f"/api/analises/{a['id']}{rota}").status_code == 404
    assert site.delete(f"/api/analises/{a['id']}").status_code == 404

    entrar(site)
    assert analisar(site, b"nada", "x.txt")[1]["estado"] == "falhou"  # não desconta
    assert analisar(site)[0] == 200
    assert analisar(site)[0] == 402
    site.delete(f"/api/analises/{a['id']}")  # apagar não devolve
    assert not (site.cfg.dados / "analises" / a["id"]).exists()
    assert analisar(site)[0] == 402
    # apagar a conta e voltar também não
    assert site.delete("/api/conta").status_code == 200
    assert not any((site.cfg.dados / "analises").iterdir())
    entrar(site)
    assert site.get("/api/eu").json()["usuario"]["usadas"] == 2


def test_pagamento_libera_e_cancelamento_encerra(site):
    entrar(site)
    ref = re.search(r"client_reference_id=(.+)", site.get("/api/assinar/individual").json()["url"])[1]  # fmt: skip
    pago = {"type": "checkout.session.completed", "data": {"object": {
        "client_reference_id": ref, "payment_status": "paid", "subscription": "sub_1", "customer": "cus_1", "metadata": {"plano": "individual"}}}}  # fmt: skip
    plano = lambda: site.get("/api/eu").json()["usuario"]["plano"]
    assert aviso(site, pago, segredo="errado") == 400 and aviso(site, pago, t=time.time() - 900) == 400  # fmt: skip
    assert plano() == "teste"
    assert aviso(site, pago) == 200 and plano() == "individual"
    assert site.delete("/api/conta").status_code == 409
    fim = lambda s: {"type": "customer.subscription.deleted", "data": {"object": {"id": s}}}
    assert aviso(site, fim("sub_velha")) == 200 and plano() == "individual"
    assert aviso(site, fim("sub_1")) == 200 and plano() == "teste"
    pago["data"]["object"]["client_reference_id"] = "ninguem"
    assert aviso(site, pago) == 422


def test_reinicio_retoma_a_fila_e_prazo_apaga(site):
    entrar(site)
    b = site.app_.state.banco
    _, a = analisar(site)
    with b.abre() as x:
        x.execute("update analises set estado='lendo' where id=?", (a["id"],))
    assert b.na_fila() == [a["id"]]
    b.estado(a["id"], "pronta")
    assert b.vencidas() == []
    with b.abre() as x:
        x.execute("update analises set criado=criado-31*86400")
    assert b.vencidas() == [a["id"]]


def test_relatorio_tem_caixas_e_original_vem_marcado(site):
    from pypdf import PdfReader

    entrar(site)
    _, a = analisar(site)
    site.put(f"/api/analises/{a['id']}/marcas", json={"fgts": True})
    campos = PdfReader(io.BytesIO(site.get(f"/api/analises/{a['id']}/relatorio.pdf").content)).get_fields()
    assert [(c["/TU"], c["/V"]) for c in campos.values()] == [("Regularidade do FGTS (CRF)", "/Sim")]
    r = site.get(f"/api/analises/{a['id']}/marcado")
    assert r.status_code == 200 and "edital-marcado.pdf" in r.headers["content-disposition"]
    (nota,) = [x.get_object() for x in PdfReader(io.BytesIO(r.content)).pages[0]["/Annots"]]
    assert nota["/Subtype"] == "/Highlight" and "FGTS" in nota["/Contents"]
    site.cookies.clear()
    assert site.get(f"/api/analises/{a['id']}/marcado").status_code == 404


def test_internet_exige_configuracao(monkeypatch, tmp_path):
    monkeypatch.setenv("PAPERO_URL", "https://licita.teste")
    monkeypatch.setenv("PAPERO_DADOS", str(tmp_path))
    with pytest.raises(SystemExit, match="PAPERO_SMTP"):
        Config.do_ambiente()


def test_modo_local_nao_pede_conta(tmp_path):
    with TestClient(web.criar_app(Config(tmp_path, local=True)), base_url="http://127.0.0.1:8765", headers=H) as c:  # fmt: skip
        assert c.get("/api/eu").json()["usuario"]["total"] is None
        assert analisar(c)[1]["estado"] == "pronta"
        assert c.get("/api/eu", headers={"Host": "outro.site"}).status_code == 403


def test_imagem_destaca_o_trecho(tmp_path):
    from PIL import Image

    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(edital())

    def cor(caixa):
        folha.imagem(pdf, 1, tmp_path / "a.png", caixa)
        return Image.open(io.BytesIO((tmp_path / "a.png").read_bytes())).getpixel((420, 820))

    assert cor(None) == (255, 255, 255) and cor([200, 400, 220, 420]) != (255, 255, 255)


def test_exemplos_prontos_aparecem_para_visitante(tmp_path, monkeypatch):
    monkeypatch.setattr(web.Fila, "por", lambda self, i: None)
    a = web.criar_app(Config(tmp_path, url="https://licita.teste", segredo="x" * 32, exemplos=("u1", "u2", "u3")))  # fmt: skip
    with TestClient(a, base_url="https://licita.teste", headers=H) as c:
        for i in ("exemplo", "exemplo-3"):
            a.state.banco.estado(i, "pronta", nome="Pregão", resumo={"documentos": 7})
        assert [(e["id"], e["documentos"]) for e in c.get("/api/eu").json()["exemplos"]] == [("exemplo", 7), ("exemplo-3", 7)]  # fmt: skip


def test_telas_nao_repetem_nome_global():
    """As telas dividem o mesmo espaço de nomes: função repetida em dois arquivos apaga a outra sem dar erro ao carregar."""
    from collections import Counter

    telas = Path(__file__).parents[1] / "src/papero_licita/web/telas"
    nomes = Counter(m[1] or m[2] for f in telas.glob("*.js") for m in re.finditer(r"^(?:async )?function (\w+)|^(?:const|let|var) (\w+)=", f.read_text(), re.M))
    assert len(nomes) > 50 and [n for n, k in nomes.items() if k > 1] == []
