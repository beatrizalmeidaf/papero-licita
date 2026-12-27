"""Mede o auditor. python avaliar.py CACHE [habilitacao|final|retificacao|contradicao|cego|comparar]

cego usa o cache dos processos de dezembro; os outros, o de novembro.

habilitacao: contra a anotação, na janela anotada. Omissão = exigência que não aparece nem
como "exigido" nem como "revisar".
retificacao/contradicao: mudanças injetadas em editais reais; o gabarito é a própria injeção.
"""
import copy, json, pickle, random, re, sys
from pathlib import Path

from papero_licita import fatos, habilitacao, retificacao
from papero_licita.modelo import Clausula, Documento, dobrar

AQUI = Path(__file__).parent
DIV = json.loads((AQUI / "divisao.json").read_text())


def docs(cache, pid): return pickle.load(open(Path(cache) / f"{pid}.pkl", "rb"))
def principal(ds, nome): return next(d for d in ds if d.nome == nome)


def ic(pares, B=4000):
    """IC 95% por reamostragem de editais (os itens de um edital não são independentes)."""
    rnd = random.Random(0); v = []
    for _ in range(B):
        a = [rnd.choice(pares) for _ in pares]
        t = sum(x[1] for x in a)
        if t: v.append(sum(x[0] for x in a) / t)
    v.sort(); return round(v[int(.025 * len(v))], 3), round(v[int(.975 * len(v)) - 1], 3)


NOVOS = {"procuracao", "identidade", "cooperativa"}


def hab(cache, detalhe=True, lote="teste"):
    G = json.loads((AQUI / "anotacao_habilitacao.json").read_text())["editais"]
    lotes = (lote,) if isinstance(lote, str) else lote
    G = [g for g in G if g.get("lote", "teste") in lotes]
    ach, exi, prec, tipos, por_clausula = [], [], [], [], []
    for g in G:
        lote = g.get("lote", "teste")
        pid, nome = DIV[lote][g["n"]][:2]; d = principal(docs(cache, pid), nome)
        ix = {c.id: i for i, c in enumerate(d.clausulas)}; a, b = g["janela"]
        ouro = {(int(i), t) for i, ts in g["exige"].items() for t in ts}
        anot = set(ouro)
        todas = {i for i, _ in ouro}  # inclui documentos fora da lista de tipos
        ouro = {k for k in ouro if k[1] != "outro_documento"}
        r = habilitacao.analisar([d])
        pred = {(ix[e.clausula.id], e.tipo): e.situacao for e in r.exigencias if a <= ix[e.clausula.id] <= b and ix[e.clausula.id] not in g.get("ignora", ()) and e.tipo != "sicaf"}
        if not lote.startswith(("cego", "modalidades")):  # tipos criados depois desta anotação, que os chama de outro_documento
            pred = {k: s for k, s in pred.items() if not (k[1] in NOVOS and (k[0], "outro_documento") in anot)}
        ex = {k for k, s in pred.items() if s == "exigido"}
        ach.append((len(ouro & set(pred)), len(ouro))); exi.append((len(ouro & ex), len(ouro))); prec.append((len(ouro & ex), len(ex)))
        T = {t for _, t in ouro}; tipos.append((len(T & {t for _, t in pred}), len(T)))
        if detalhe:
            for i, t in sorted(ouro - set(pred)): print("  OMITIDA", g["n"], i, t, "|", d.clausulas[i].texto[:140])
            for i, t in sorted(ex - ouro): print("  A MAIS ", g["n"], i, t, "|", d.clausulas[i].texto[:140])
        por_clausula.append((len(todas & {i for i, _ in pred}), len(todas)))
        if detalhe:
            for i in sorted(todas - {i for i, _ in pred}): print("  NÃO CHEGA", g["n"], i, "|", d.clausulas[i].texto[:140])
    for n, p in (("cláusula com exigência chega à pessoa (qualquer tipo)", por_clausula), ("recall (exigido ou revisar), por cláusula", ach), ("recall só exigido", exi), ("precisão do exigido", prec), ("recall por tipo de documento", tipos)):
        print(f"{n}: {sum(x for x,_ in p)}/{sum(y for _,y in p)} = {sum(x for x,_ in p)/sum(y for _,y in p):.3f}  IC95 {ic(p)}")


def outros(cache):
    """Um edital por processo, fora os de desenvolvimento."""
    dev = {p for p, _ in DIV["dev"]}
    return [(p, principal(docs(cache, p), n)) for k in ("teste", "reserva") for p, n in DIV[k] if p not in dev]


def troca_numero(t, rnd):
    ms = [m for m in re.finditer(r"\d+", t) if m.start() > 12]
    if not ms: return None
    m = rnd.choice(ms); n = str(int(m.group()) + rnd.choice([1, 2, 5, 10]))
    return t[: m.start()] + n + t[m.end():]


def retif(cache):
    rnd = random.Random(7); res = {k: [] for k in ("numero", "removida", "incluida", "negacao")}; falsos = []; relev = [0, 0]
    todos = outros(cache)
    for n, (pid, d) in enumerate(todos):
        assert not retificacao.comparar(d, copy.deepcopy(d))["mudancas"]
        cs = copy.deepcopy(d.clausulas); alvo = {}
        bons = [i for i, c in enumerate(cs) if 60 < len(c.texto) < 900]
        esc = rnd.sample(bons, 20)
        for i in esc[:8]:
            t = troca_numero(cs[i].texto, rnd)
            if t: cs[i].texto = t; alvo[cs[i].id] = "numero"
        for i in esc[8:12]:
            t = re.sub(r"\b(será|serão|deverá|deverão|poderá|poderão)\b", r"não \1", cs[i].texto, count=1)
            if t != cs[i].texto: cs[i].texto = t; alvo[cs[i].id] = "negacao"
        txt = " ".join(dobrar(c.texto) for c in cs); rem = {cs[i].id for i in esc[12:16] if txt.count(dobrar(cs[i].texto)[8:]) == 1}; alvo |= {i: "removida" for i in rem}
        outra = todos[(n + 1) % len(todos)][1].clausulas
        velhas = {dobrar(c.texto) for c in cs}
        novas = [copy.deepcopy(c) for c in rnd.sample([c for c in outra if len(c.texto) > 80 and not c.texto[:1].isdigit() and dobrar(c.texto) not in velhas] or [c for c in outra if len(c.texto) > 80], 4)]
        for k, c in enumerate(novas): c.id = f"novo{k}"; alvo[c.id] = "incluida"
        dep = [c for c in cs if c.id not in rem]
        for c in novas: dep.insert(rnd.randrange(len(dep)), c)
        r = retificacao.comparar(d, Documento("v2", d.tipo, dep)); vis = set()
        for m in r["mudancas"]: vis |= {x for x in m["_ab"] if x}
        if "-v" in sys.argv:
            for i, a in alvo.items():
                if i not in vis: print("   perdida", a, next((c.texto[:150] for c in [*d.clausulas, *novas] if c.id == i)))
        for k in res: res[k].append((sum(i in vis for i, a in alvo.items() if a == k), sum(a == k for a in alvo.values())))
        falsos.append(sum(not any(x in alvo for x in m["_ab"] if x) for m in r["mudancas"]))
        for m in r["mudancas"]:
            if alvo.get(m["_ab"][1]) == "numero": relev[1] += 1; relev[0] += bool(m["afeta"])
    print("editais", len(falsos), "| alarmes falsos", sum(falsos))
    for k, p in res.items(): print(f"  {k}: {sum(x for x,_ in p)}/{sum(y for _,y in p)}  IC95 {ic(p)}")
    print("  números trocados com efeito indicado:", relev)


# localizador próprio, mais frouxo que o do detector, para a injeção não escolher só o que ele lê
LOC = {
    "validade_proposta": r"validade.{0,40}proposta|proposta.{0,40}validade", "prazo_pagamento": r"pagamento.{0,80}\d+.{0,30}dias",
    "valor_total": r"valor (total|global|estimado|m.ximo).{0,80}r\$ ?\d", "vigencia_contrato": r"vig.ncia.{0,60}(contrat).{0,60}\d+", "sessao": r"(sess.o|abertura).{0,60}\d{1,2}/\d{1,2}/\d{4}",
    "prazo_entrega": r"prazo.{0,20}entrega.{0,60}\d+", "vigencia_ata": r"(vig.ncia|validade).{0,20}ata.{0,60}\d+",
}


# o número trocado tem de ser o do fato (dia da data, centavos do valor, quantidade do prazo)
UNI = {k: r"\d+(?= ?(\([^)]*\) ?)?(dias|dia|meses|m.s|anos?|horas))" for k in LOC} | {"sessao": r"\d{1,2}(?=/\d{1,2}/\d{4})", "valor_total": r"(?<=,)\d{2}\b"}


def contra(cache):
    rnd = random.Random(7); res = {k: [] for k in LOC}
    for pid, d in outros(cache):
        for k, p in LOC.items():
            c = next((c for c in d.clausulas if re.search(p, c.texto, re.I) and len(c.texto) < 900), None)
            if not c: continue
            m = re.search(p, c.texto, re.I); alvo = [x for x in re.finditer(UNI[k], c.texto, re.I) if m.start() <= x.start() <= m.end() + 60]
            if not alvo: continue
            x = alvo[0]
            novo = str(int(x.group()) % 27 + 1) if k == "sessao" else str(int(x.group()[-1] or 0) + 1 + int(x.group()[:-1] or 0) * 10)
            t = c.texto[: x.start()] + novo.zfill(len(x.group())) + c.texto[x.end():]
            base = {(q["fato"], str(v["valor"])) for q in fatos.contradicoes([d]) for v in q["valores"]}
            outro = Documento("TR alterado", "termo_referencia", [Clausula("tr#1", "TR alterado", t)])
            nov = {(q["fato"], str(v["valor"])) for q in fatos.contradicoes([d, outro]) for v in q["valores"]
                   if any(f["documento"] == "TR alterado" for f in v["fontes"])} - base
            res[k].append((int(bool(nov)), 1, pid, c.texto[:200], x.group(), novo))
    tot = [x for v in res.values() for x in v]
    for k, v in res.items(): print(f"  {k}: {sum(x[0] for x in v)}/{len(v)}")
    print(f"total {sum(x[0] for x in tot)}/{len(tot)}")
    if "-v" in sys.argv:
        for k, v in res.items():
            for x in v:
                if not x[0]: print("   perdida", k, x[2][:8], x[4], "->", x[5], "|", x[3])


# o que daria um Ctrl+F: uma ou duas palavras óbvias por documento, sem olhar contexto
PALAVRAS = {
    "ato_constitutivo": r"contrato social|ato constitutivo|estatuto|registro comercial", "procuracao": r"procuracao", "identidade": r"identidade",
    "cooperativa": r"cooperativa", "cnpj": r"cnpj|cadastro nacional d[ea] pessoas? juridicas?", "inscricao_contribuinte": r"cadastro de contribuintes",
    "fazenda_federal": r"fazenda (nacional|federal)|tributos federais", "fazenda_estadual": r"fazenda estadual|tributos estaduais", "fazenda_municipal": r"fazenda municipal|tributos municipais",
    "fgts": r"\bfgts\b", "cndt": r"\bcndt\b|justica do trabalho|debitos trabalhistas", "falencia": r"falencia|insolvencia", "balanco": r"balancos? patrimonia", "indices": r"liquidez",
    "capital_minimo": r"patrimonio liquido|capital minimo|capital social minimo", "garantia_proposta": r"garantia de proposta", "atestado": r"atestado|aptidao", "conselho": r"\bcrea\b|\bcau\b|\bcra\b|conselho (regional|profissional)",
    "responsavel_tecnico": r"responsavel tecnico|acervo tecnico", "licenca": r"alvara|licenca|autorizacao de funcionamento", "vistoria": r"vistoria|visita tecnica|condicoes locais", "certificacao": r"certificacao|inmetro|\biso\b",
    "menor": r"menor de (18|16|dezoito|dezesseis)|xxxiii", "reserva_cargos": r"reserva de cargos", "custos_trabalhistas": r"integralidade dos custos", "me_epp": r"microempresa|pequeno porte|\bepp\b",
    "idoneidade": r"impeditiv|inidone", "proposta_independente": r"proposta independente|independente de proposta", "trabalho_forcado": r"trabalho (forcado|degradante)", "parentesco": r"parente|nepotismo", "atende_requisitos": r"requisitos (de|para) habilitacao",
}


def comparar(cache, pasta_llm=AQUI.parent / "dados" / "llm"):
    """Regras, busca por palavra e LLMs, nas mesmas cláusulas e com o mesmo gabarito.

    LLM: só vale item com trecho que existe na cláusula citada (senão é invenção). O par
    regras+LLM usa o modelo só como segunda leitura: o que ele acha a mais vai para "revisar"."""
    from papero_licita.modelo import citacao_valida

    G = [g for g in json.loads((AQUI / "anotacao_habilitacao.json").read_text())["editais"] if g.get("lote", "").startswith("cego")]
    llms = {}
    for f in sorted(Path(pasta_llm).glob("*.json")):
        j = json.loads(f.read_text())
        if "respostas" in j: llms[f.stem] = j
    linhas = {}
    inval = {k: [0, 0] for k in llms}
    for g in G:
        pid, nome = DIV[g["lote"]][g["n"]][:2]; d = principal(docs(cache, pid), nome); a, b = g["janela"]
        ouro = {(int(i), t) for i, ts in g["exige"].items() for t in ts if t != "outro_documento"}; fora = set(g.get("ignora", ()))
        vale = lambda S: {(i, t) for i, t in S if a <= i <= b and i not in fora and t not in ("sicaf", "outro_documento")}
        ix = {c.id: i for i, c in enumerate(d.clausulas)}
        r = habilitacao.analisar([d]).exigencias
        ex = vale((ix[e.clausula.id], e.tipo) for e in r if e.situacao == "exigido"); todos = vale((ix[e.clausula.id], e.tipo) for e in r)
        sis = {"regras (exigido)": ex, "regras (exigido+revisar)": todos,
               "busca por palavra": vale((i, t) for i in range(a, b + 1) for t, p in PALAVRAS.items() if re.search(p, dobrar(d.clausulas[i].texto)))}
        for k, j in llms.items():
            it = [x for q in j["respostas"] if (q["lote"], q["n"]) == (g["lote"], g["n"]) for x in q["itens"]]
            bons = set()
            for x in it:
                m = re.fullmatch(r"c(\d+)", str(x.get("id")))
                ok = m and a <= int(m[1]) <= b and x.get("tipo") in habilitacao.TIPOS and citacao_valida(str(x.get("trecho") or ""), d.clausulas[int(m[1])], 5)
                inval[k][0] += not ok; inval[k][1] += 1
                if ok: bons.add((int(m[1]), x["tipo"]))
            sis[k] = vale(bons); sis["regras + " + k] = todos | sis[k]
        for k, S in sis.items():
            linhas.setdefault(k, {}).setdefault(g["lote"], []).append((len(ouro & S), len(ouro), len(S)))
    for lotes in (("cego4",), ("cego2", "cego3", "cego4")):
        print("==", "+".join(lotes), "(só o cego4 é cego para as regras atuais)" if len(lotes) > 1 else "")
        for k, v in linhas.items():
            p = [x for l in lotes for x in v[l]]; h, o, n = map(sum, zip(*p))
            R, P = h / o, h / max(n, 1)
            print(f"{k:34} recall {h}/{o} {R:.3f} {ic([(x[0], x[1]) for x in p])}  precisão {h}/{n} {P:.3f} {ic([(x[0], x[2]) for x in p])}  F1 {2*R*P/(R+P):.3f}")
    for k, j in llms.items():
        q = j["respostas"]; so = j["sozinho"]
        print(f"{k}: {len(q)} pedidos; itens rejeitados (id, tipo ou trecho inexistente) {inval[k][0]}/{inval[k][1]}; tokens por pedido: entrada {sum(x['entrada'] for x in q)/len(q):.0f}, saída {sum(x['saida'] for x in q)/len(q):.0f}; um pedido sozinho: {[x['segundos'] for x in so]} s")


def cego(cache, detalhe=True):
    """Os lotes de dezembro. As regras atuais só não viram o cego4; os outros serviram para ajuste."""
    for lote in ("cego2", "cego3", "cego4"):
        print("== habilitacao, lote", lote)
        hab(cache, detalhe, lote)


if __name__ == "__main__":
    q = sys.argv[2] if len(sys.argv) > 2 else "tudo"
    for n, f in (("habilitacao", hab), ("retificacao", retif), ("contradicao", contra)):
        if q in (n, "tudo"): print("==", n); f(sys.argv[1])
    if q in ("final", "tudo"): print("== habilitacao, lote final"); hab(sys.argv[1], lote="reserva")
    if q == "cego": cego(sys.argv[1])
    if q == "modalidades": hab(sys.argv[1], True, "modalidades")
    if q == "comparar": comparar(sys.argv[1])
