"""A leitura de edital dentro do navegador, na demonstração: roda em Pyodide, chamada por motor.js.

É o mesmo código do servidor. O que falta lá: OCR (página escaneada), RAR e 7Z, que dependem de programas do sistema."""

import json
import math
import shutil
import sys
import types
from datetime import date
from pathlib import Path

if "requests" not in sys.modules:
    try:
        import requests  # noqa: F401
    except ImportError:  # no navegador quem baixa é o JavaScript
        sys.modules["requests"] = types.ModuleType("requests")
        sys.modules["requests"].RequestException = type("RequestException", (Exception,), {})

from papero_licita import atestados, balanco, gestao, pacote, reajuste
from papero_licita.habilitacao import analisar, rotulo
from papero_licita.relatorio import montar, resumir, titulo
from papero_licita.retificacao import substituidas

RAIZ = Path("/analises")
_ler = pacote.ler
_repetidas: set[str] = set()


class FaltaBiblioteca(Exception):
    """Uma biblioteca ainda não foi baixada: motor.js traz as que faltam e lê de novo."""


def ler(i: str, avisa=lambda *a: None) -> str:
    """Lê o pacote em RAIZ/i/pacote. Devolve o que a tela precisa e os PDFs, na ordem do índice."""
    pasta = RAIZ / i / "pacote"
    feitos = [0]

    def conta(nome, dados, *a):
        feitos[0] += 1
        avisa(feitos[0], nome.split("/")[-1])
        return _ler(nome, dados, *a)

    pacote.ler = conta
    try:
        docs = pacote.abrir(pasta, processos=1)
    finally:
        pacote.ler = _ler
    if any("No module named" in (d.erro or "") and "libarchive" not in d.erro for d in docs) and i not in _repetidas:
        _repetidas.add(i)
        raise FaltaBiblioteca
    if not any(d.clausulas for d in docs):
        nomes = [d.nome.lower() for d in docs]
        if any(n.endswith((".rar", ".7z")) for n in nomes):
            raise ValueError("RAR e 7Z só abrem na versão completa. Envie em ZIP ou os arquivos soltos")
        if any(d.paginas for d in docs):
            raise ValueError("o arquivo é escaneado, sem texto. A leitura de imagem só funciona na versão completa")
        raise ValueError("nenhum arquivo tinha texto legível")
    proc = pasta / "processo.json"
    dados = json.loads(proc.read_text(encoding="utf-8")) if proc.exists() else {}
    rel = montar(docs, dados, analisar([d for d in docs if d.nome not in substituidas(docs)]))
    rel = json.loads(json.dumps(rel, ensure_ascii=False, default=str))
    (RAIZ / i / "relatorio.json").write_text(json.dumps(rel, ensure_ascii=False), encoding="utf-8")
    from papero_licita.web.folha import separar

    indice = separar(pasta, RAIZ / i / "pdf")
    shutil.rmtree(pasta)
    return json.dumps({"nome": titulo(rel), "resumo": resumir(rel), "relatorio": rel, "indice": indice}, ensure_ascii=False)


def comparar(rel: str, nome: str, exemplo: str, hoje: str, informada: str = "") -> str:
    """O que o servidor junta ao relatório: prazo, documentos da empresa, atestados, balanço e o sinal."""
    r, e, dia = json.loads(rel), json.loads(exemplo), date.fromisoformat(hoje)
    resumo = resumir(r)
    sessao, o_que, outra = (informada, "Sessão em", None) if informada else gestao.data_da_disputa(resumo, dia)
    limite = reajuste.limite_pedido(sessao)
    x = {"estado": "pronta", "resumo": resumo, "sessao": sessao, "tipos": resumo.get("tipos") or [], "limite_pedido": limite.isoformat() if limite else None}
    so_edital = gestao.sinal(x, None, 0, 0, dia, rotulo)
    pesos = e["pesos"]
    peso = lambda k: math.log((pesos["n"] + 1) / (1 + pesos["vezes"].get(k, 1))) + 0.1
    ps, ats = e["papeis"], e["atestados"]
    cruz = atestados.do_relatorio(r, nome, ats, dia, peso)
    cruzado = gestao.cruzar(x["tipos"], ps, gestao.dia(sessao), dia)
    exige, valor = balanco.do_relatorio(r)
    eco = balanco.cruzar(exige, e["balanco"], valor, round(e["carteira"], 2) if exige and exige["doze_avos"] else 0) if exige else None
    sinal = gestao.sinal({**x, "cruzado": cruzado}, cruz and cruz["contas"], len(ps), len(ats), dia, rotulo, cruz, eco)
    if cruz:
        meus = {a["id"]: a for a in ats}
        leva = ("orgao", "objeto", "inicio", "fim", "quantidades", "arquivo", "cat", "profissional", "conselho")
        dentro = {y["id"] for y in cruz["lista"]}
        cruz = {**cruz, "outros": [{k: a.get(k) for k in ("id", *leva[:6])} for a in ats if a["id"] not in dentro]}
        cruz["lista"] = [{**y, **{k: meus[y["id"]].get(k) for k in leva}} for y in cruz["lista"]]
        if any(a["nivel"] == "parece" for a in cruz["lista"]) and "atestado" in x["tipos"]:
            cruzado["atestado"] = {"situacao": "confira", "validade": None, "nome": "", "direto": False}
    x |= {"o_que": o_que, "outra_data": outra}
    return json.dumps({"item": x, "so_edital": so_edital, "com_empresa": {"cruzado": cruzado, "sinal": sinal, "atestados": cruz, "tem_atestados": len(ats), "economica": eco}}, ensure_ascii=False, default=str)


def folha(i: str, n: str, pagina: int, caixa: str) -> bytes:
    from papero_licita.web.folha import imagem

    saida = RAIZ / i / "folha.png"
    imagem(RAIZ / i / "pdf" / n, pagina, saida, [float(v) for v in caixa.split(",")] if caixa else None)
    return saida.read_bytes()


def relatorio(rel: str, marcas: str) -> bytes:
    from papero_licita.relatorio_pdf import pdf

    return bytes(pdf(json.loads(rel), json.loads(marcas)))


def marcado(i: str, rel: str) -> tuple[str, bytes] | None:
    from papero_licita.web.folha import marcar

    (RAIZ / i / "relatorio.json").write_text(rel, encoding="utf-8")
    p = marcar(RAIZ / i / "pdf", RAIZ / i / "relatorio.json", RAIZ / i)
    return (p.suffix, p.read_bytes()) if p else None
