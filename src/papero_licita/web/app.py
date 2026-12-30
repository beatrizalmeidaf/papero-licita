from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware

from .. import ocr, pncp
from ..relatorio_pdf import pdf as montar_pdf
from . import correio, empresa
from .banco import BRASILIA, Banco, SemSaldo, email_valido
from .config import Config
from .fila import Fila

TELAS = Path(__file__).with_name("telas")
EXEMPLO = "exemplo"  # o primeiro; os outros são exemplo-2, exemplo-3…
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; font-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"


class Freio:
    """No máximo `n` vezes por janela, por chave. Basta porque o servidor é um processo só."""

    def __init__(self):
        self.vezes: dict[str, deque] = defaultdict(deque)

    def passa(self, chave: str, n: int, janela: int) -> bool:
        agora = time.monotonic()
        if len(self.vezes) > 50_000:
            self.vezes = defaultdict(deque, {k: v for k, v in self.vezes.items() if v and v[-1] > agora - 3600})  # fmt: skip
        v = self.vezes[chave]
        while v and v[0] < agora - janela:
            v.popleft()
        if len(v) >= n:
            return False
        v.append(agora)
        return True


def assinatura_confere(segredo: str, cabecalho: str, corpo: bytes, agora: float | None = None) -> bool:
    """Assinatura do Stripe: HMAC-SHA256 de "t.corpo", com no máximo cinco minutos."""
    partes = [p.split("=", 1) for p in cabecalho.split(",") if "=" in p]
    t = next((v for k, v in partes if k.strip() == "t"), "")
    if not segredo or not t.isdigit() or abs((agora or time.time()) - int(t)) > 300:
        return False
    certa = hmac.new(segredo.encode(), t.encode() + b"." + corpo, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(certa.encode(), v.encode()) for k, v in partes if k.strip() == "v1")


def _nome_seguro(nome: str) -> str:
    return re.sub(r"[^\w.\- ()]+", "_", Path(nome.replace("\\", "/")).name).lstrip(".")[-120:] or "arquivo"


def criar_app(cfg: Config) -> FastAPI:
    cfg.dados.mkdir(parents=True, exist_ok=True)
    banco = Banco(cfg.dados / "papero.db", cfg.segredo, cfg.planos)
    fila = Fila(cfg, banco)
    freio = Freio()
    com_ocr = cfg.ocr_paginas if ocr.disponivel() else 0
    exemplos = {EXEMPLO + (f"-{n}" if n > 1 else ""): u for n, u in enumerate(cfg.exemplos, 1)}

    @asynccontextmanager
    async def vida(app):
        fila.comecar()
        vigia.comecar()
        for i, endereco in exemplos.items():
            if not banco.analise(i):
                with banco.abre() as b:
                    b.execute("insert into analises(id,nome,criado,iniciada,estado,endereco) values(?,?,?,?,'fila',?)",
                              (i, "Exemplo", time.time(), time.time(), endereco))  # fmt: skip
                fila.por(i)
        yield
        vigia.parar()
        fila.parar()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=vida)
    app.state.banco, app.state.fila = banco, fila
    host_certo = urlparse(cfg.url).hostname
    COOKIE = "__Host-papero" if cfg.https else "papero"

    app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=5)

    @app.middleware("http")
    async def porteiro(req: Request, seguir):
        host = (req.headers.get("host") or "").rsplit(":", 1)[0]
        permitidos = {"127.0.0.1", "localhost"} if cfg.local else {host_certo, "127.0.0.1", "localhost"}  # fmt: skip
        if host not in permitidos:
            r = JSONResponse({"detail": "endereço desconhecido"}, 403)
        # cabeçalho próprio: outro site não consegue mandar sem a nossa permissão
        elif req.method not in ("GET", "HEAD") and req.url.path not in ("/api/pagamento", "/api/zap/webhook") and not req.url.path.startswith("/api/v1/") and req.headers.get("x-papero") != "1":  # fmt: skip
            r = JSONResponse({"detail": "pedido recusado"}, 403)
        else:
            r = await seguir(req)
        r.headers.setdefault("Content-Security-Policy", CSP)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "same-origin"
        r.headers.setdefault("Cache-Control", "no-store")
        if cfg.https:
            r.headers["Strict-Transport-Security"] = "max-age=31536000"
        return r

    def quem(req: Request) -> dict | None:
        s = req.cookies.get(COOKIE)
        u = banco.usuario_local() if cfg.local else banco.usuario(s) if s else None
        return gestao.como_conta(u) if u else None

    def pessoa(req: Request, u: dict | None = Depends(quem)) -> dict:
        """Toda rota da conta passa por aqui: quem só vê não muda nada, nem numa rota que ainda vai ser escrita."""
        if not u:
            raise HTTPException(401, "entre na sua conta")
        if u["papel"] == "ve" and req.method not in ("GET", "HEAD") and not empresa.LIVRES.match(req.url.path):
            raise HTTPException(403, "seu acesso é só para ver; peça a quem administra a conta")
        return u

    def minha(i: str, u: dict = Depends(pessoa)) -> dict:
        a = banco.analise(i)
        if not gestao.pode_ver(a, u):
            raise HTTPException(404, "análise não encontrada")
        return a

    def visivel(i: str, u: dict | None = Depends(quem)) -> dict:
        a = banco.analise(i)
        if not a or not (i in exemplos or (u and gestao.pode_ver(a, u))):
            raise HTTPException(404, "análise não encontrada")
        return a

    def freia(chave: str, n: int, janela: int):
        if not freio.passa(chave, n, janela):
            raise HTTPException(429, "muitas tentativas; espere alguns minutos")

    gestao, vigia = empresa.ligar(app, cfg, banco, fila, pessoa, freia)
    app.state.gestao, app.state.vigia = gestao, vigia
    app.state.quem_e = lambda req: pessoa(req, quem(req))

    # --- conta
    @app.get("/api/eu")
    def eu(u: dict | None = Depends(quem)):
        prontos = [a for a in map(banco.analise, exemplos) if a and a["estado"] == "pronta"]
        return {
            "local": cfg.local,
            "contato": cfg.contato, "responsavel": cfg.responsavel, "exemplos": [{"id": a["id"], "nome": a["nome"], **json.loads(a["resumo"])} for a in prontos],
            "fale": bool(cfg.contato), "whatsapp": cfg.whatsapp, "raiox": bool(vigia.indice),
            "llm": bool(cfg.llm), "ocr": com_ocr, "max_mb": cfg.max_pacote // 1_000_000, "portal": bool(cfg.portal),
            "planos": {k: {"nome": p.nome, "preco": p.preco, "analises": p.analises, "dias": p.dias, "cnpjs": p.cnpjs, "pessoas": p.pessoas, "inclui": p.inclui, "api": p.api, "aberto": bool(p.link), "llm": bool(cfg.llm and p.llm)} for k, p in cfg.planos.items()},
            "usuario": {"email": u["meu_email"], "dono": u["email"], "membro": u["membro"], "papel": u["papel"], "todas": u["so"] is None, "assinante": bool(u["assinatura"]), "piloto_ate": datetime.fromtimestamp(u["plano_ate"], BRASILIA).date().isoformat() if u.get("plano_ate") else None, **banco.uso(u)} if u else None,
        }  # fmt: skip

    @app.post("/api/codigo")
    def codigo(req: Request, d: dict = Body()):
        email = email_valido(str(d.get("email") or ""))
        if not email:
            raise HTTPException(400, "confira o e-mail")
        freia("ip:" + req.client.host, 20, 3600)
        freia("codigo:" + email, 5, 3600)
        try:
            correio.enviar_codigo(cfg, email, banco.novo_codigo(email))
        except OSError as e:
            raise HTTPException(502, "não consegui enviar o e-mail; tente de novo") from e
        return {"ok": True, "enviado": bool(cfg.smtp)}  # sem SMTP o código só sai no terminal: a tela não pode dizer que enviou

    @app.post("/api/entrar")
    def entrar(req: Request, resp: Response, d: dict = Body()):
        email = email_valido(str(d.get("email") or ""))
        freia("entrar:" + req.client.host, 40, 3600)
        s = banco.entrar(email, re.sub(r"\D", "", str(d.get("codigo") or ""))) if email else None
        if not s:
            raise HTTPException(400, "código errado ou vencido")
        resp.set_cookie(COOKIE, s, max_age=30 * 86400, httponly=True, secure=cfg.https, samesite="lax", path="/")  # fmt: skip
        return {"ok": True}

    @app.post("/api/sair")
    def sair(req: Request, resp: Response):
        if s := req.cookies.get(COOKIE):
            banco.sair(s)
        resp.delete_cookie(COOKIE, path="/", secure=cfg.https, httponly=True)
        return {"ok": True}

    @app.delete("/api/conta")
    def apagar_conta(resp: Response, u: dict = Depends(pessoa)):
        if cfg.local:
            raise HTTPException(400, "não há conta neste modo")
        if u["membro"]:
            raise HTTPException(409, "saia da equipe antes de apagar a sua conta")
        if u["assinatura"]:
            raise HTTPException(409, "cancele a assinatura antes de apagar a conta")
        emps = [e["id"] for e in gestao.empresas(u["id"])]
        for i in banco.apagar_conta(u["id"]):
            fila.remover(i)
        vigia.apagar_pdfs(emps)
        resp.delete_cookie(COOKIE, path="/", secure=cfg.https, httponly=True)
        return {"ok": True}

    # --- planos
    @app.get("/api/assinar/{plano}")
    def assinar(plano: str, u: dict = Depends(pessoa)):
        p = cfg.planos.get(plano)
        if not p or not p.link:
            raise HTTPException(404, "plano indisponível")
        if u["membro"]:
            raise HTTPException(403, "só quem criou a conta pode mudar o plano")
        if u["assinatura"]:
            raise HTTPException(409, "você já assina; troque de plano em Conta")
        return {"url": p.link + ("&" if "?" in p.link else "?") + "client_reference_id=" + u["publico"]}

    @app.get("/api/portal")
    def portal(u: dict = Depends(pessoa)):
        if not cfg.portal:
            raise HTTPException(404, "fale com o suporte para mudar a assinatura")
        if u["membro"]:
            raise HTTPException(403, "só quem criou a conta pode mudar o plano")
        return {"url": cfg.portal}

    @app.post("/api/pagamento")
    async def pagamento(req: Request):
        corpo = await req.body()
        if not assinatura_confere(cfg.segredo_pagamento, req.headers.get("stripe-signature", ""), corpo):  # fmt: skip
            raise HTTPException(400, "assinatura inválida")
        e = json.loads(corpo)
        o = e.get("data", {}).get("object", {})
        if e.get("type") in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):  # fmt: skip
            plano = (o.get("metadata") or {}).get("plano", "")
            if o.get("payment_status") in ("paid", "no_payment_required") and plano in cfg.planos:
                ok = await run_in_threadpool(lambda: banco.mudar_plano(
                    plano, publico=o.get("client_reference_id") or "", assinatura=o.get("subscription") or "", cliente=o.get("customer") or ""))  # fmt: skip
                if not ok:  # pago sem conta conhecida: o Stripe mostra a falha no painel
                    raise HTTPException(422, "pagamento sem conta correspondente")
            elif plano not in cfg.planos:
                raise HTTPException(422, "link de pagamento sem metadado plano")
        elif e.get("type") in ("customer.subscription.updated", "customer.subscription.deleted"):
            ativa = e["type"].endswith("updated") and o.get("status") in ("active", "trialing", "past_due")  # fmt: skip
            await run_in_threadpool(banco.situacao_assinatura, o.get("id") or "", ativa)
        return {"ok": True}

    # --- análises
    def ficha(a: dict) -> dict:
        return {"id": a["id"], "nome": a["nome"], "criado": a["criado"], "estado": a["estado"], "erro": a["erro"],
                "resumo": json.loads(a["resumo"]), "marcas": json.loads(a["marcas"])}  # fmt: skip

    @app.get("/api/analises")
    def lista(u: dict = Depends(pessoa)):
        return [ficha(a) for a in banco.lista(u["id"]) if gestao.pode_ver(a, u)]

    @app.post("/api/analises")
    def nova(u: dict = Depends(pessoa), d: dict = Body(default={})):
        emp = d.get("empresa") if d.get("empresa") in {e["id"] for e in gestao.empresas(u["id"], u["so"])} else None
        if u["so"] is not None and not emp:
            raise HTTPException(400, "escolha a empresa desta licitação")
        freia(f"nova:{u['id']}", 60, 3600)
        s = banco.uso(u)
        if s["total"] is not None and s["usadas"] >= s["total"]:
            raise HTTPException(402, "suas análises acabaram")
        for velha in banco.enviando(u["id"])[:-2]:  # envios abandonados não acumulam em disco
            fila.remover(velha)
        i = banco.nova(u["id"], "Análise nova")
        (fila.pasta(i) / "pacote").mkdir(parents=True)
        if emp:
            with banco.abre() as b:
                b.execute("insert or ignore into mesa(analise,empresa) values(?,?)", (i, emp))
        return {"id": i}

    @app.put("/api/analises/{i}/arquivos")
    async def enviar(req: Request, i: str):
        u = await run_in_threadpool(quem, req)
        a = await run_in_threadpool(minha, i, await run_in_threadpool(pessoa, req, u))
        if a["estado"] != "recebendo":
            raise HTTPException(409, "essa análise já começou")
        pacote = fila.pasta(i) / "pacote"
        ja = list(pacote.iterdir())
        if len(ja) >= 100:
            raise HTTPException(413, "no máximo 100 arquivos por análise; junte num ZIP")
        livre = cfg.max_pacote - sum(p.stat().st_size for p in ja)
        destino = pacote / f"{len(ja):02}_{_nome_seguro(unquote(req.headers.get('x-nome') or ''))}"
        try:
            with destino.open("xb") as f:
                async for parte in req.stream():
                    livre -= len(parte)
                    if livre < 0:
                        raise HTTPException(413, f"o pacote passa de {cfg.max_pacote // 1_000_000} MB")
                    f.write(parte)
        except BaseException:
            destino.unlink(missing_ok=True)
            raise
        return {"ok": True}

    @app.post("/api/analises/{i}/iniciar")
    def iniciar(a: dict = Depends(minha), u: dict = Depends(pessoa), d: dict = Body(default={})):
        endereco = str(d.get("pncp") or "")[:300]
        if endereco:
            try:
                pncp.identificar(endereco)
            except ValueError as e:
                raise HTTPException(400, "não reconheci esse endereço do PNCP") from e
        elif not any((fila.pasta(a["id"]) / "pacote").iterdir()):
            raise HTTPException(400, "envie ao menos um arquivo")
        try:
            if not banco.iniciar(a["id"], u, endereco):
                raise HTTPException(409, "essa análise já começou")
        except SemSaldo as e:
            raise HTTPException(402, "suas análises acabaram") from e
        emp = d.get("empresa") if d.get("empresa") in {e["id"] for e in gestao.empresas(u["id"], u["so"])} else None
        with banco.abre() as b:
            b.execute("insert or ignore into mesa(analise,empresa) values(?,?)", (a["id"], emp))
        fila.por(a["id"])
        gestao.anotar(u["id"], u["meu_email"], "mandou analisar " + ("a licitação " + endereco.split("/editais/")[-1] if endereco else "um pacote de arquivos"), emp or "", f"/a/{a['id']}")
        return {"ok": True}

    @app.get("/api/analises/{i}")
    def uma(a: dict = Depends(visivel)):
        return {**ficha(a), **cruzamento(a)}

    def cruzamento(a: dict) -> dict:
        """O que a empresa já tem, na data da sessão, para cada documento pedido."""
        if a["usuario"] is None or a["endereco"].startswith("contrato:"):
            return {}
        x = next((x for x in gestao.licitacoes(a["usuario"]) if x["id"] == a["id"]), None)
        prazo = {"limite_pedido": x["limite_pedido"], "sessao": x["sessao"]} if x else {}
        emps = gestao.empresas(a["usuario"])
        emp = (x or {}).get("empresa") or (emps[0]["id"] if len(emps) == 1 else None)
        if not x or not emp:
            return prazo
        ps, ats = gestao.papeis(emp), gestao.atestados(emp)
        if cruz := vigia.cruzar_atestados(a, ats):
            cruz, nomes = dict(cruz), {x["id"]: x for x in ats}
            cruz["outros"] = [{k: x[k] for k in ("id", "orgao", "objeto", "inicio", "fim", "quantidades", "arquivo")} for x in ats if x["id"] not in {y["id"] for y in cruz["lista"]}][:200]
            cruz["lista"] = [{**x, **{k: nomes[x["id"]].get(k) for k in ("orgao", "objeto", "inicio", "fim", "quantidades", "arquivo", "cat", "profissional", "conselho")}} for x in cruz["lista"]]
        cruzado = empresa.gestao.cruzar(x["tipos"], ps, empresa.gestao.dia(x["sessao"]), empresa.hoje()) if ps else {}
        if cruz and any(a["nivel"] == "parece" for a in cruz["lista"]) and "atestado" in x["tipos"]:
            cruzado["atestado"] = {"situacao": "confira", "validade": None, "nome": "", "direto": False}
        x["cruzado"] = cruzado
        return {**prazo, "sinal": vigia.sinal(x, ps, ats, emp) if x["decisao"] != "nao" else None, "economica": vigia.economica(x, emp), "sessao_informada": x["informada"], "tem_atestados": len(ats), "atestados": cruz, "mesa": {k: x[k] for k in ("empresa", "decisao", "responsavel", "nota", "acompanha", "conferida", "pncp", "lance")} | {"equipe": gestao.pessoas(a["usuario"], emp)},
                "cruzado": cruzado}  # fmt: skip

    @app.delete("/api/analises/{i}")
    def apagar(a: dict = Depends(minha), u: dict = Depends(pessoa)):
        with banco.ler() as b:
            m = b.execute("select empresa from mesa where analise=?", (a["id"],)).fetchone()
        fila.remover(a["id"])
        gestao.anotar(u["id"], u["meu_email"], "apagou a análise “" + empresa.gestao.encurtar(a["nome"], 90) + "”", m and m["empresa"] or "")
        return {"ok": True}

    @app.put("/api/analises/{i}/marcas")
    def marcar(a: dict = Depends(minha), u: dict = Depends(pessoa), d: dict = Body()):
        from ..habilitacao import TIPOS

        velho, novo = json.loads(a["marcas"]), {k: bool(v) for k, v in d.items() if k in TIPOS}
        banco.marcar(a["id"], novo)
        mudou = [("marcou " if novo.get(k) else "desmarcou ") + empresa.rotulo(k) for k in TIPOS if bool(velho.get(k)) != bool(novo.get(k))]
        if mudou:
            with banco.ler() as b:
                m = b.execute("select empresa from mesa where analise=?", (a["id"],)).fetchone()
            gestao.anotar(u["id"], u["meu_email"], f"licitação “{empresa.gestao.encurtar(a['nome'], 80)}”: " + ", ".join(mudou[:8]), m and m["empresa"] or "", f"/a/{a['id']}")
        return {"ok": True}

    def _relatorio(a: dict) -> Path:
        p = fila.pasta(a["id"]) / "relatorio.json"
        if a["estado"] != "pronta" or not p.exists():
            raise HTTPException(404, "ainda não está pronto")
        return p

    @app.get("/api/analises/{i}/relatorio")
    def relatorio(a: dict = Depends(visivel)):
        return FileResponse(_relatorio(a), media_type="application/json")

    def _pdf_pronto(a: dict) -> bytes:
        return montar_pdf(json.loads(_relatorio(a).read_text(encoding="utf-8")), {**{k: True for k, x in cruzamento(a).get("cruzado", {}).items() if x["situacao"] == "ok"}, **json.loads(a["marcas"])})

    @app.get("/api/analises/{i}/relatorio.pdf")
    def relatorio_pdf(req: Request, a: dict = Depends(visivel)):
        freia("relatorio:" + req.client.host, 30, 600)
        return Response(_pdf_pronto(a), media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="relatorio.pdf"'})  # fmt: skip

    @app.get("/api/analises/{i}/marcado")
    def marcado(req: Request, a: dict = Depends(visivel)):
        """Os documentos originais com os trechos destacados."""
        freia("marcado:" + req.client.host, 20, 600)
        _relatorio(a)
        p = fila.marcado(a["id"])
        if not p:
            raise HTTPException(404, "este pacote não tem PDF para marcar")
        nome = "edital-marcado.pdf" if p.suffix == ".pdf" else "documentos-marcados.zip"
        return FileResponse(p, media_type="application/pdf" if p.suffix == ".pdf" else "application/zip", filename=nome)

    @app.post("/api/analises/{i}/email")
    def relatorio_por_email(a: dict = Depends(minha), u: dict = Depends(pessoa)):
        # só para o e-mail da conta, que o código de entrada já confirmou
        if cfg.local:
            raise HTTPException(400, "não há e-mail neste modo")
        freia(f"envio:{u['id']}", 10, 3600)
        try:
            correio.enviar_relatorio(cfg, u["meu_email"], a["nome"], _pdf_pronto(a))
        except OSError as e:
            raise HTTPException(502, "não consegui enviar o e-mail; tente de novo") from e
        return {"email": u["meu_email"]}

    def _pdf(a: dict, nome: str) -> str:
        _relatorio(a)
        indice = json.loads((fila.pasta(a["id"]) / "pdf" / "indice.json").read_text(encoding="utf-8"))
        if nome not in indice:
            raise HTTPException(404, "documento não encontrado")
        return indice[nome]

    @app.get("/api/analises/{i}/pdf")
    def pdf(nome: str, a: dict = Depends(visivel)):
        return FileResponse(fila.pasta(a["id"]) / "pdf" / _pdf(a, nome), media_type="application/pdf",
                            headers={"Content-Disposition": "inline", "Cache-Control": "private, max-age=3600", "Content-Security-Policy": "frame-ancestors 'none'"})  # fmt: skip

    @app.get("/api/analises/{i}/folha")
    def folha(req: Request, nome: str, p: int, caixa: str = "", a: dict = Depends(visivel)):
        freia("folha:" + req.client.host, 900, 600)  # rolar um edital inteiro pede uma imagem por página
        try:
            c = [float(v) for v in caixa.split(",")] if caixa else None
            if c and (len(c) != 4 or not all(math.isfinite(v) and abs(v) < 1e5 for v in c)):
                raise ValueError
        except ValueError as e:
            raise HTTPException(400, "posição inválida") from e
        png = fila.folha(a["id"], _pdf(a, nome), p, c) if 1 <= p <= 100_000 else None
        if not png:
            raise HTTPException(422, "não consegui desenhar esta página")
        return FileResponse(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})  # fmt: skip

    # --- telas
    @app.get("/saude")
    def saude():
        with banco.ler() as b:
            b.execute("select 1")
        return {"ok": True}

    @app.get("/{arquivo:path}")
    def tela(arquivo: str):
        nome = arquivo if arquivo in ("app.js", "app.css", "icone.svg", "logo-claro.svg", "logo-escuro.svg", "empresa.js", "dinheiro.js", "indicadores.js", "site.js", "inter.woff2") else "index.html"
        if arquivo.startswith("api/"):
            raise HTTPException(404, "não existe")
        return FileResponse(TELAS / nome, headers={"Cache-Control": "no-cache"})

    return app
