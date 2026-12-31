"""Teste em massa sem gabarito feito à mão: sorteia contratos e editais do PNCP, lê cada um com as regras e compara com o que o
órgão cadastrou no PNCP. Baixa um de cada vez, guarda uma linha de resultado e apaga os arquivos.

Quando não bate, a própria máquina separa a causa provável: se o valor do PNCP está escrito no arquivo e nós demos outro, o erro
deve ser nosso; se nem aparece no arquivo, o cadastro do PNCP é que difere (ou o arquivo publicado é outro).

Metade do sorteio é de "acerto" (dá para olhar e corrigir as regras) e metade é "cega": dela só se lê o placar.

python benchmark/massa.py rodar PASTA [quantos] [fila] [filas]   # continua de onde parou; no máximo 4 filas
python benchmark/massa.py placar PASTA
python benchmark/massa.py ver PASTA campo causa [quantos]     # só a metade de acerto
"""

import fcntl
import hashlib
import json
import multiprocessing as mp
import os
import random
import re
import shutil
import signal
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from papero_licita import pncp
from papero_licita.capa import soma_dos_itens
from papero_licita.contrato_lido import ficha
from papero_licita.modelo import dobrar
from papero_licita.pacote import abrir
from papero_licita.rede import RITMOS
from papero_licita.relatorio import fatos_principais

TETO, TEMPO, LIVRE = 25_000_000, 150, 50e9  # bytes por contratação, segundos por leitura, espaço livre mínimo no disco
MESES = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
CENTAVOS = "diferença de arredondamento (até 0,1%)"
SOMA = "a soma dos itens dá o nosso"
SIGILO = "o edital diz que o orçamento é sigiloso"
CPF = re.compile(r"\d{3}\.?\d{3}\.?\d{3}-\d\d")


def sortear(quantos: int, semente: int) -> list[dict]:
    b = sqlite3.connect(f"file:{os.environ['PAPERO_INDICE']}?mode=ro", uri=True)
    b.row_factory = sqlite3.Row
    campos = "controle,cnpj,orgao_cnpj,numero,valor,parcelas,assinatura,inicio,fim,compra,categoria,uf"
    q = [dict(x) for x in b.execute(f"select {campos} from contratos where publicado>='2024-06' and tipo like 'Contrato%' and valor>1000 and abs(random())%25=0")]
    q.sort(key=lambda x: x["controle"])
    random.Random(semente).shuffle(q)
    por, out = Counter(), []
    for x in q:  # no máximo 3 por órgão: senão um modelo de contrato domina o placar
        if por[x["orgao_cnpj"]] < 3 and len(out) < quantos:
            por[x["orgao_cnpj"]] += 1
            out.append(x)
    vistas = set()
    for i, x in enumerate(out):  # a cada quatro, uma é o edital da compra que gerou o contrato
        if i % 4 == 3 and x["compra"] and x["compra"] not in vistas:
            vistas.add(x["compra"])
            x["edital"] = True
    return out


def parte(chave: str) -> str:
    return "cega" if hashlib.sha256(chave.encode()).digest()[0] % 2 else "acerto"


def escritas(v) -> list[str]:
    """As formas em que esse valor ou essa data podem estar escritos no arquivo."""
    if isinstance(v, (int, float)):
        t = f"{v:,.2f}"
        return [t.translate(str.maketrans(",.", ".,")), t.replace(",", "").replace(".", ","), t]
    a, m, d = (int(x) for x in v[:10].split("-"))
    dias = [f"{d:02}", str(d)] + (["1o", "1º"] if d == 1 else [])
    return [f"{x}{s}{y}{s}{z}" for x in dias for y in {f"{m:02}", str(m)} for z in (a, a % 100) for s in "/.-"] + [f"{x} de {MESES[m - 1]} de {a}" for x in dias]


def acha(t: str, v) -> int:
    for e in escritas(v):
        if m := re.search(r"(?<![\d.,/])" + re.escape(dobrar(e)) + r"(?![\d/]|[.,]\d)", t):
            return m.start()
    return -1


def trecho(t: str, v) -> str:
    p = acha(t, v)
    return CPF.sub("***", t[max(0, p - 130) : p + 90]) if p >= 0 else ""


def comparar(t: str, nosso, deles, igual) -> dict:
    if deles in (None, "", 0):
        return {"r": "pncp vazio"}
    if nosso and igual(nosso, deles):
        return {"r": "certo"}
    esta = acha(t, deles) >= 0
    r = ("vazio" if not nosso else "diferente") + (", está no arquivo" if esta else ", não está no arquivo")
    return {"r": r, "nosso": nosso, "pncp": deles, "la": trecho(t, deles), "aqui": trecho(t, nosso) if nosso else ""}


def dias(a: str, b: str) -> int:
    return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)


def ler_contrato(x: dict, docs, t: str) -> dict:
    f = ficha(docs)
    # em contrato de muitas parcelas o PNCP às vezes guarda o valor de uma só; aqui isso conta como diferença, para não esconder erro
    c = {"valor": comparar(t, f["valor"], x["valor"], lambda a, b: abs(a - b) < 0.02)}
    for k in ("assinatura", "inicio", "fim"):
        c[k] = comparar(t, f[k], (x[k] or "")[:10], lambda a, b: dias(a, b) <= 1)
    c["fornecedor"] = {"r": "certo" if x["cnpj"] in f["cnpjs"] else "vazio, não está no arquivo" if x["cnpj"] not in re.sub(r"[./-]", "", t) else "vazio, está no arquivo"} if len(x["cnpj"] or "") == 14 else {"r": "pncp vazio"}
    # contas do próprio rascunho: fim depois do início, e o prazo dito bate com as datas
    if f["inicio"] and f["fim"]:
        c["ordem das datas"] = {"r": "certo" if f["fim"] > f["inicio"] else "diferente, está no arquivo", "nosso": [f["inicio"], f["fim"]]}
    for k, v in c.items():  # a tela pede para conferir este campo?
        if k in f["duvidas"]:
            v["conferir"] = True
    return {"campos": c, "avisos": f["avisos"]}


def ler_edital(meta: dict, docs, t: str) -> dict:
    c, fs = {}, fatos_principais(docs)
    d = meta["contratacao"]
    sessao = (fs.get("sessao") or {}).get("valor")
    sessao = str(sessao)[:10] if sessao else None
    # a data que decide é a do fim do envio das propostas; a sessão costuma ser no mesmo dia ou no seguinte
    c["sessão"] = comparar(t, sessao, str(d.get("dataEncerramentoProposta") or "")[:10], lambda a, b: dias(a, b) <= 1)
    v = (fs.get("valor_total") or {}).get("valor")
    c["valor estimado"] = comparar(t, v, d.get("valorTotalEstimado") if (d.get("valorTotalEstimado") or 0) > 1 else None, lambda a, b: abs(a - b) < 0.02)
    # quem difere é o cadastro: as linhas da tabela de itens do edital, somadas, dão o que lemos
    if c["valor estimado"]["r"].startswith("diferente") and any(abs(soma_dos_itens(" ".join(" ".join(dobrar(y.texto).split()) for y in d_.clausulas))[0] - v) < 0.02 for d_ in docs):
        c["valor estimado"]["r"] = SOMA
    # o portal soma os itens já arredondados e o edital traz o total sem arredondar: a conta sai centavos ou poucos reais diferente
    elif c["valor estimado"]["r"].startswith("diferente") and abs(v - d["valorTotalEstimado"]) <= 0.001 * v:
        c["valor estimado"]["r"] = CENTAVOS
    # quem está em branco é o edital: ele mesmo diz que o orçamento é sigiloso
    elif c["valor estimado"]["r"].startswith("vazio") and "valor_sigiloso" in fs:
        c["valor estimado"]["r"] = SIGILO
    for k, f in (("sessão", "sessao"), ("valor estimado", "valor_total")):
        if (fs.get(f) or {}).get("conferir"):
            c[k]["conferir"] = True
    return {"campos": c, "avisos": [], "modalidade": d.get("modalidadeNome")}


def _ler(x: dict, pasta: Path, fila) -> None:
    os.setsid()  # o que travar é encerrado junto com os filhos
    try:
        meta = json.loads((pasta / "processo.json").read_text()) if x.get("edital") else None
        docs = abrir(pasta, processos=1)
        letras = sum(len(c.texto) for d in docs for c in d.clausulas)
        paginas = sum(d.paginas for d in docs)
        base = {"paginas": paginas, "letras": letras, "erros": sorted({d.erro[:80] for d in docs if d.erro})}
        if letras < 400 * max(1, min(paginas, 3)):
            return fila.put(base | {"situacao": "sem texto (imagem)"})
        t = " ".join(dobrar(c.texto) for d in docs for c in d.clausulas)
        t = re.sub(r"\s+", " ", t)
        fila.put(base | {"situacao": "lido"} | (ler_edital(meta, docs, t) if meta else ler_contrato(x, docs, t)))
    except Exception as e:  # noqa: BLE001 - uma quebra é um achado do teste
        import traceback

        fila.put({"situacao": "quebrou", "erro": repr(e)[:200], "onde": traceback.format_exc()[-500:]})


def um(x: dict, pasta: Path) -> dict:
    shutil.rmtree(pasta, ignore_errors=True)
    ini = time.time()
    try:
        (pncp.baixar if x.get("edital") else pncp.baixar_contrato)(x["compra"] if x.get("edital") else x["controle"], pasta, TETO)
    except Exception as e:  # noqa: BLE001
        return {"situacao": "não baixou", "erro": str(e)[:120]}
    baixou = time.time()
    fila = mp.Queue()
    p = mp.Process(target=_ler, args=(x, pasta, fila))
    p.start()
    try:
        r = fila.get(timeout=TEMPO)
        p.join(10)
    except Exception:  # noqa: BLE001
        r = {"situacao": "passou do tempo ou travou"}
    if p.is_alive():
        os.killpg(p.pid, signal.SIGKILL)
        p.join()
    return r | {"s_baixar": round(baixou - ini, 1), "s_ler": round(time.time() - baixou, 1)}


def rodar(pasta: Path, quantos: int = 2000, fila: int = 0, filas: int = 1, semente: int = 31) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    f, saida, tmp = pasta / "sorteio.json", pasta / f"resultado{fila}.jsonl", pasta / f"agora{fila}"
    trava = (pasta / f"trava{fila}").open("w")  # duas cópias da mesma fila misturariam os arquivos uma da outra
    try:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(f"a fila {fila} já está rodando em {pasta}")
    RITMOS[""].intervalo = 0.25 * filas  # as filas juntas pedem no ritmo de uma só
    if not f.exists():
        f.write_text(json.dumps(sortear(quantos, semente), ensure_ascii=False))
    feitos = {r["controle"] for r in linhas(pasta)}
    for x in json.loads(f.read_text())[fila:quantos:filas]:
        if x["controle"] in feitos:
            continue
        if (pasta / "parar").exists() or shutil.disk_usage(pasta).free < LIVRE:
            break
        r = um(x, tmp)
        shutil.rmtree(tmp, ignore_errors=True)
        with saida.open("a") as g:
            g.write(json.dumps({"controle": x["controle"], "edital": x["compra"] if x.get("edital") else None, "parte": parte(x["orgao_cnpj"]), "categoria": x["categoria"], "uf": x["uf"]} | r, ensure_ascii=False) + "\n")


def linhas(pasta: Path) -> list[dict]:
    return [json.loads(x) for f in sorted(pasta.glob("resultado*.jsonl")) for x in f.open()]


def placar(pasta: Path) -> None:
    rs = linhas(pasta)
    for nome in ("acerto", "cega"):
        ps = [r for r in rs if r["parte"] == nome]
        print(f"\n== metade {nome}: {len(ps)} sorteados,", ", ".join(f"{k} {n}" for k, n in Counter(r["situacao"] for r in ps).most_common()))
        t = defaultdict(Counter)
        for r in ps:
            for k, c in r.get("campos", {}).items():
                t[k][c["r"]] += 1
        for k, c in t.items():
            n = sum(c.values()) - c["pncp vazio"]
            print(f"{k:16} {c['certo']:4}/{n:<4} {c['certo'] / max(n, 1):4.0%}  | erro provável nosso: vazio {c['vazio, está no arquivo']}, outro valor {c['diferente, está no arquivo']} | PNCP não está no arquivo: vazio {c['vazio, não está no arquivo']}, outro valor {c['diferente, não está no arquivo']}" + (f" | {SOMA}: {c[SOMA]}" if c[SOMA] else "") + (f" | {CENTAVOS}: {c[CENTAVOS]}" if c[CENTAVOS] else "") + (f" | {SIGILO}: {c[SIGILO]}" if c[SIGILO] else ""))
    s = sorted(r["s_ler"] for r in rs if "s_ler" in r)
    if s:
        print(f"\nleitura: metade em até {s[len(s) // 2]} s, 95% em até {s[int(len(s) * 0.95)]} s")


def ver(pasta: Path, campo: str, causa: str, quantos: int = 10) -> None:
    n = 0
    for r in linhas(pasta):
        c = r.get("campos", {}).get(campo)
        if r["parte"] == "acerto" and c and c["r"].startswith(causa) and n < quantos:
            n += 1
            print(f"\n{r['edital'] or r['controle']}  nosso {c.get('nosso')}  pncp {c.get('pncp')}\n  pncp no arquivo: {c.get('la')}\n  nosso no arquivo: {c.get('aqui')}")


if __name__ == "__main__":
    fazer, pasta, *resto = sys.argv[1:]
    {"rodar": rodar, "placar": placar, "ver": ver}[fazer](Path(pasta), *[int(a) if a.isdigit() else a for a in resto])
