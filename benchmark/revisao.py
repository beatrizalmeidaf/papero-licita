"""Revisão do gabarito por um especialista em licitações, e o recálculo dos números com o que ele respondeu.

python revisao.py montar CACHE_DEZ revisao.html       página única, abre sem internet; as respostas ficam no navegador e saem num arquivo
python revisao.py calcular CACHE_DEZ respostas.json   concordância com a anotação da IA e acerto do programa pela resposta do especialista
python revisao.py calcular CACHE_DEZ a.json b.json    com dois especialistas, também a concordância entre eles

A página não mostra a anotação da IA nem o que o programa respondeu, para a resposta não ser influenciada.
"""

import hashlib
import json
import pickle
import random
import sys
from pathlib import Path

from avaliar import AQUI, DIV, docs, ic, principal

from papero_licita import fatos, habilitacao
from papero_licita.habilitacao import TIPOS

LOTE = "cego4"
GRUPOS = {"juridica": "Jurídica", "fiscal": "Fiscal e trabalhista", "economica": "Econômico-financeira", "tecnica": "Técnica", "declaracao": "Declarações", "outro": "Outros", "cadastro": "Outros"}


def editais(cache) -> list[dict]:
    G = [g for g in json.loads((AQUI / "anotacao_habilitacao.json").read_text())["editais"] if g.get("lote") == LOTE]
    random.Random(2026).shuffle(G)  # quem parar no meio terá revisto uma amostra, não os primeiros do sorteio
    out = []
    for g in G:
        pid, nome = DIV[LOTE][g["n"]][:2]
        d, (a, b) = principal(docs(cache, pid), nome), g["janela"]
        cnpj, _, resto = pid.partition("_1_")
        seq, ano = resto.split("_")
        out.append({"n": g["n"], "nome": Path(nome).name, "link": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{int(seq)}",
                    "clausulas": [{"i": i, "p": d.clausulas[i].pagina, "item": d.clausulas[i].numero, "t": d.clausulas[i].texto} for i in range(a, b + 1)]})  # fmt: skip
    return out


def alertas(cache) -> list[dict]:
    """Os que o programa aponta hoje nos processos de dezembro, em ordem sorteada."""
    out = []
    for f in sorted(Path(cache).glob("*.pkl")):
        with open(f, "rb") as h:
            ds = pickle.load(h)
        pncp = f.with_suffix(".json")
        for a in fatos.contradicoes(ds, json.loads(pncp.read_text(encoding="utf-8")) if pncp.exists() else None):
            x = {"pid": f.stem, "nome": a["nome"], "valores": [{"valor": v["valor"], "fontes": [{"onde": Path(s["documento"]).name + (f", p. {s['pagina']}" if s.get("pagina") else ""), "trecho": s["trecho"]} for s in v["fontes"][:3]]} for v in a["valores"]]}
            if a.get("pncp") is not None:
                x["valores"].append({"valor": a["pncp"], "fontes": [{"onde": "publicação no PNCP", "trecho": "Informado pelo órgão na página da licitação."}]})
            out.append({"id": hashlib.sha256(json.dumps(x, default=str, sort_keys=True).encode()).hexdigest()[:10], **x})
    random.Random(2026).shuffle(out)
    return out


def montar(cache, saida) -> None:
    dados = {"lote": LOTE, "tipos": [[k, GRUPOS.get(g, g), n] for k, (g, n, *_) in TIPOS.items()], "editais": editais(cache), "alertas": alertas(cache)}
    pagina = (AQUI / "revisao.modelo.html").read_text(encoding="utf-8")
    assert pagina.count("/*DADOS*/") == 1
    texto = json.dumps(dados, ensure_ascii=False, default=str).replace("<", "\\u003c")
    Path(saida).write_text(pagina.replace("/*DADOS*/", texto), encoding="utf-8")
    print(len(dados["editais"]), "editais,", sum(len(e["clausulas"]) for e in dados["editais"]), "trechos,", len(dados["alertas"]), "alertas,", Path(saida).stat().st_size // 1000, "kB")


def kappa(pares: list[tuple[bool, bool]]) -> float:
    n = len(pares)
    igual, a, b = sum(x == y for x, y in pares) / n, sum(x for x, _ in pares) / n, sum(y for _, y in pares) / n
    acaso = a * b + (1 - a) * (1 - b)
    return 1.0 if acaso == 1 else (igual - acaso) / (1 - acaso)


def linha(nome: str, ps: list[tuple[int, int]]) -> None:
    a, b = map(sum, zip(*ps))
    print(f"  {nome}: {a}/{b}" + (f" = {a / b:.3f}  IC95 {ic(ps)}" if b else ""))


def calcular(cache, *arquivos) -> None:
    rs = [json.loads(Path(a).read_text(encoding="utf-8")) for a in arquivos]
    ouro_ia = {g["n"]: g for g in json.loads((AQUI / "anotacao_habilitacao.json").read_text())["editais"] if g.get("lote") == LOTE}
    todos, todos_alertas = {e["n"]: e for e in editais(cache)}, alertas(cache)
    vistos = []
    for r in rs:
        if r.get("lote") != LOTE:
            raise SystemExit("esse arquivo é de outra revisão")
        q = r.get("quem") or {}
        print(f"== {q.get('nome') or 'sem nome'}, {q.get('experiencia') or 'experiência não informada'}")
        prontos = [int(n) for n, e in r["editais"].items() if e.get("pronto") and int(n) in todos]
        if not prontos:
            print("  nenhum edital terminado")
        itens, clausulas, ia_acha, ia_mais, prog_acha, prog_exi, prog_mais, duvidas, diferem = {}, [], [], [], [], [], [], 0, []
        for n in sorted(prontos):
            resp, d = r["editais"][str(n)]["trechos"], principal(docs(cache, DIV[LOTE][n][0]), DIV[LOTE][n][1])
            fora = {int(i) for i, x in resp.items() if x.get("fora") or x.get("duvida")}
            duvidas += sum(bool(x.get("duvida")) for x in resp.values())
            fora_ia = fora | set(ouro_ia[n].get("ignora", ()))
            conta = lambda S, fora: {(i, t) for i, t in S if i not in fora and t not in ("outro_documento", "sicaf")}
            esp = {(int(i), t) for i, x in resp.items() for t in x.get("docs", ())}
            ia = {(int(i), t) for i, ts in ouro_ia[n]["exige"].items() for t in ts}
            ix = {c.id: i for i, c in enumerate(d.clausulas)}
            a, b = ouro_ia[n]["janela"]
            prog = [(ix[e.clausula.id], e.tipo, e.situacao) for e in habilitacao.analisar([d]).exigencias if a <= ix[e.clausula.id] <= b]
            exi, tudo = conta({(i, t) for i, t, s in prog if s == "exigido"}, fora), conta({(i, t) for i, t, _ in prog}, fora)
            E, E2, I = conta(esp, fora), conta(esp, fora_ia), conta(ia, fora_ia)
            itens[n] = E
            clausulas += [(any(k[0] == i for k in E2), any(k[0] == i for k in I)) for i in range(a, b + 1) if i not in fora_ia]
            ia_acha.append((len(E2 & I), len(E2)))
            ia_mais.append((len(E2 & I), len(I)))
            prog_acha.append((len(E & tudo), len(E)))
            prog_exi.append((len(E & exi), len(E)))
            prog_mais.append((len(E & exi), len(exi)))
            diferem += [(n, i, "só especialista", t) for i, t in E2 - I] + [(n, i, "só IA", t) for i, t in I - E2]
        if prontos:
            print(f"  {len(prontos)} de {len(todos)} editais terminados, {duvidas} trechos em dúvida, fora da conta")
            print("  -- a anotação da IA, pela resposta do especialista")
            linha("documentos do especialista que a IA também anotou", ia_acha)
            linha("documentos da IA que o especialista confirma", ia_mais)
            print(f"  concordância sobre qual trecho pede documento: kappa {kappa(clausulas):.2f}")
            print("  -- o programa, pela resposta do especialista (é este o número para publicar)")
            linha("exigências encontradas (exigido ou revisar)", prog_acha)
            linha("exigências encontradas só como exigido", prog_exi)
            linha("das que o programa diz exigidas, corretas", prog_mais)
            if diferem:
                print(f"  -- {len(diferem)} diferenças entre especialista e IA, para conferir")
                for n, i, q_, t in sorted(diferem):
                    texto = next(c["t"] for c in todos[n]["clausulas"] if c["i"] == i)
                    print(f"     edital {n}, trecho {i}, {q_}: {t} | {texto[:110]}")
        al, ps = r.get("alertas", {}), {}
        for x in todos_alertas:
            if al.get(x["id"]) in ("sim", "nao"):
                ps.setdefault(x["pid"], []).append(al[x["id"]] == "sim")
        if ps:
            linha("alertas que procedem", [(sum(v), len(v)) for v in ps.values()])
            print(f"  {sum(map(len, ps.values()))} de {len(todos_alertas)} alertas julgados; {sum(v == 'nao_sei' for v in al.values())} em dúvida")
        vistos.append(itens)
    if len(vistos) == 2 and (comuns := sorted(vistos[0].keys() & vistos[1].keys())):
        print("== os dois especialistas, nos mesmos editais")
        a = [(i in {k[0] for k in vistos[0][n]}, i in {k[0] for k in vistos[1][n]}) for n in comuns for i in (c["i"] for c in todos[n]["clausulas"])]
        print(f"  {len(comuns)} editais; kappa {kappa(a):.2f} sobre qual trecho pede documento")
        linha("documentos do primeiro que o segundo também marcou", [(len(vistos[0][n] & vistos[1][n]), len(vistos[0][n])) for n in comuns])


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] not in ("montar", "calcular"):
        raise SystemExit(__doc__)
    (montar if sys.argv[1] == "montar" else calcular)(*sys.argv[2:])
