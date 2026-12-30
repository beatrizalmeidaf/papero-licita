"""A conta por CNPJ existe duas vezes: em Python, no servidor, e em JavaScript, na demonstração. Este programa roda as
duas sobre os mesmos contratos e aditivos reais do índice e aponta qualquer diferença.

python benchmark/confere_raiox.py http://127.0.0.1:8765/papero-licita INDICE [quantos]
"""

import json
import os
import random
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

from papero_licita import gestao, raiox, ramo, reajuste, vendas
from papero_licita.contratos import Indice


def main(url: str, indice: str, quantos: str = "3000") -> None:
    i, sorte = Indice(Path(indice)), random.Random(1)
    with i.abre() as b:
        com = [(dict(r), json.loads(r["termos"])) for r in b.execute("select c.*, t.termos from termos t join contratos c on c.controle=t.controle")]
        sem = [(dict(r), sorte.choice([None, []])) for r in b.execute("select * from contratos where fim>='2026-06-01' and coalesce(receita,0)=0 limit 200000")]
    casos = com + sorte.sample(sem, max(0, int(quantos) - len(com)))
    for c, _ in casos:
        c["mao"] = raiox.mao_de_obra(c)  # na demonstração, o recorte já traz pronto
    with tempfile.TemporaryDirectory() as t:
        series = {k: reajuste.serie(k, Path(t)) for k in reajuste.SERIES}
    ipca = series["IPCA"]
    # cada contrato é visto em três datas, para cair antes, em cima e depois de aniversários e vencimentos
    dias = [date.today() + timedelta(n) for n in (0, -40, -200)]
    with sync_playwright() as p:
        pg = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None).new_page()
        pg.goto(url + "/")
        ruins = anos = numeros = 0
        for dia in dias:
            aqui = [raiox.resumir([c], {c["controle"]: ts}, ipca, dia) for c, ts in casos]
            la = pg.evaluate("([L, I, h]) => L.map(([c, t]) => RX.resumir([c], {[c.controle]: t}, I, h))", [[[c, ts] for c, ts in casos], {k: str(v) for k, v in ipca.items()}, dia.isoformat()])
            for (c, _), a, b in zip(casos, aqui, la):
                anos, numeros = anos + a["fizeram_ano"], numeros + (a["por_mes"] > 0)
                if json.loads(json.dumps(a)) != b and not (abs(a["por_mes"] - b["por_mes"]) <= 0.011 and abs(a["atrasado"] - b["atrasado"]) <= 0.011 * 60 and [x["fim"] for x in a["contratos"]] == [x["fim"] for x in b["contratos"]] and [x["fez_ano"] for x in a["contratos"]] == [x["fez_ano"] for x in b["contratos"]] and [x["reequilibrio"] for x in a["contratos"]] == [x["reequilibrio"] for x in b["contratos"]] and [x["conferir"] for x in a["contratos"]] == [x["conferir"] for x in b["contratos"]]):
                    ruins += 1
                    if ruins <= 5:
                        print(dia, c["controle"], "\n  python:", a, "\n  js:    ", b)
        # o painel do CNPJ: contratos em vigor, história e a parecença com o ramo, sobre fornecedores ao acaso
        with i.abre() as b:
            raizes = sorted({r[0] for r in b.execute("select substr(cnpj,1,8) from contratos where publicado>'2026-11-01' limit 40000")})
            abertas_ = [dict(r) for r in b.execute("select controle, objeto, fim from abertas limit 1500")]
            firmas = [[dict(r) for r in b.execute("select * from contratos where substr(cnpj,1,8)=?", (x,))] for x in sorte.sample(raizes, 400)]
        volta = lambda x: json.loads(json.dumps(x))
        hoje_ = dias[0].isoformat()
        la = pg.evaluate("([F, h]) => F.map(L => [RX.emVigor(L, h).map(c => [c.controle, c.vezes]), RX.historia(L, h)])", [firmas, hoje_])
        for L, (vig, hist) in zip(firmas, la):
            a, h = [[c["controle"], c["vezes"]] for c in raiox.em_vigor(L, dias[0])], volta(vendas.resumir(L, dias[0]))
            ok = a == vig and all(h[k] == hist[k] for k in ("contratos", "orgaos")) and abs(h["valor"] - hist["valor"]) < 0.02 and [x[:2] for x in h["por_ano"]] == [x[:2] for x in hist["por_ano"]]
            if not ok:
                ruins += 1
                print("firma", L[0]["controle"], a[:3], vig[:3], h, hist)
        muitos = [L for L in firmas if len(L) > 3][:25]
        la = pg.evaluate("async ([F, A]) => {const X = await RX.assunto(), o = []; for (const L of F) o.push((await RX.parecidos(A, L, X)).map(x => [x.controle, x.parecida, x.com])); return o}", [muitos, abertas_])
        iguais = 0
        for L, v in zip(muitos, la):
            a = [[x["controle"], x["parecida"], x["com"]] for x in ramo.parecidos(abertas_, L, i.peso())]
            # a palavra que aparece uma vez só no índice vai sem peso próprio: a nota pode mudar na segunda casa
            # e a que está em cima da nota mínima pode entrar numa lista e na outra não
            x_, y_ = {x[0]: x[1] for x in a}, {x[0]: x[1] for x in v}
            if any(abs(x_[k] - y_[k]) > 0.011 if k in x_ and k in y_ else max(x_.get(k, 0), y_.get(k, 0)) > ramo.PARECE + 0.011 for k in x_ | y_):
                ruins += 1
                print("ramo", L[0]["controle"], [x for x in a if x not in v][:3], [x for x in v if x not in a][:3])
            iguais += len(a)
        print(len(firmas), "fornecedores e", iguais, "licitações parecidas conferidas")
        # a conta que se abre em cada contrato: datas e valores ao acaso, nos sete índices
        hoje, contas = date.today(), []
        for _ in range(3000):
            de = date(2019, 1, 31) + timedelta(sorte.randrange(2900))
            contas.append((sorte.choice(list(series)), de, round(sorte.uniform(100, 5e7), 2), de + timedelta(sorte.randrange(1500)) if sorte.random() < 0.5 else None, de + timedelta(sorte.randrange(300, 3000)) if sorte.random() < 0.7 else None))
        aqui = [{**reajuste.conta(series[k], de, v, hoje, f), "contar_de": reajuste.contar_de(de, u).isoformat()} for k, de, v, u, f in contas]
        la = pg.evaluate("([I, h, L]) => L.map(([k, d, v, u, f]) => ({...RX.conta(I[k], d, v, h, f), contar_de: RX.contarDe(d, u)}))", [{k: {m: str(x) for m, x in s.items()} for k, s in series.items()}, hoje.isoformat(), [[k, de.isoformat(), v, u and u.isoformat(), f and f.isoformat()] for k, de, v, u, f in contas]])
        perto = lambda a, b: a.keys() == b.keys() and all(abs(a[k] - b[k]) <= {"percentual": 1e-4}.get(k, 0.011) if isinstance(a[k], float) else a[k] == b[k] for k in a)
        for c, a, b in zip(contas, aqui, la):
            if not perto(a, b):
                ruins += 1
                print(c, "\n  python:", a, "\n  js:    ", b)
        com_resultado = sum("percentual" in a for a in aqui)
        partes = [(round(sorte.uniform(1, 1e6), 2), sorte.randrange(1, 61), date(2023, 1, 1) + timedelta(sorte.randrange(1400)), sorte.choice([None, hoje + timedelta(sorte.randrange(-300, 300))])) for _ in range(3000)]
        aqui = [reajuste.parcelas(d, m, de, hoje, f) for d, m, de, f in partes]
        la = pg.evaluate("([h, L]) => L.map(([d, m, de, f]) => RX.parcelas(d, m, de, h, f))", [hoje.isoformat(), [[d, m, de.isoformat(), f and f.isoformat()] for d, m, de, f in partes]])
        for c, a, b in zip(partes, aqui, la):
            if any(abs(a[k] - b[k]) > 1e-6 if isinstance(a[k], float) else a[k] != b[k] for k in a):
                ruins += 1
                print(c, "\n  python:", a, "\n  js:    ", b)
        # os períodos de cada aniversário, com os termos que prorrogam
        pers = [(k, de, v, sorte.randrange(1, 61), de + timedelta(sorte.randrange(400)) if sorte.random() < 0.5 else None, f, [{"nome": "x", "data": (de + timedelta(sorte.randrange(2000))).isoformat(), "ressalva": False} for _ in range(sorte.randrange(3))]) for k, de, v, _, f in contas]
        aqui = [reajuste.periodos(series[k], de, v, m, i_, hoje, f, ps) for k, de, v, m, i_, f, ps in pers]
        la = pg.evaluate("([I, h, L]) => L.map(([k, d, v, m, i, f, p]) => RX.periodos(I[k], d, v, m, i, h, f, p))", [{k: {m: str(x) for m, x in s.items()} for k, s in series.items()}, hoje.isoformat(), [[k, de.isoformat(), v, m, i_ and i_.isoformat(), f and f.isoformat(), ps] for k, de, v, m, i_, f, ps in pers]])
        for c, a, b in zip(pers, aqui, la):
            # um centavo de arredondamento no mês vira até um centavo por mês no período
            if len(a) != len(b) or any(x.keys() != y.keys() or any(abs(x[k] - y[k]) > {"percentual": 1.01e-4, "acumulado": 1.01e-4, "atrasado": 0.011 * max(1, x["meses"])}.get(k, 0.011) if isinstance(x[k], float) else x[k] != y[k] for k in x) for x, y in zip(a, b)):
                ruins += 1
                print(c, "\n  python:", a, "\n  js:    ", b)
        # o último período é a conta que já aparecia, e as datas de prorrogação batem nos contratos reais
        for (k, de, v, m, i_, f, _), a in zip(pers, aqui):
            r = reajuste.conta(series[k], de, v, hoje, f)
            if a and (a[-1]["acumulado"] != r["percentual"] or r["diferenca"] > 0 and a[-1]["atrasado"] != reajuste.parcelas(r["diferenca"], m, max(date.fromisoformat(r["aniversario"]), i_ or de), hoje, f)["atrasado"]):
                ruins += 1
                print("último período diferente da conta", k, de, v, a[-1], r)
        # os meses que o valor cobre, com os termos reais
        aqui = [list(gestao.meses_do_valor(c, ts)) for c, ts in com]
        la = pg.evaluate("L => L.map(([c, t]) => RX.cobre(c, t))", [[c, ts] for c, ts in com])
        ruins += sum(a != b for a, b in zip(aqui, la))
        print(f"{sum(a[1] for a in aqui)} contratos com dúvida nos meses, de {len(com)}")
        aqui = [gestao.vigencia(c, ts)["prorrogou"] for c, ts in com]
        la = pg.evaluate("L => L.map(([c, t]) => RX.vigencia(c, t).prorrogou)", [[c, ts] for c, ts in com])
        ruins += sum(a != b for a, b in zip(aqui, la))
        print(f"{sum(map(len, aqui))} prorrogações reconhecidas em {len(com)} contratos; {sum(len(reajuste.periodos(series[k], de, v, m, i_, hoje, f)) > 1 for k, de, v, m, i_, f, _ in pers)} contas com mais de um período")
        print(f"{len(contas)} contas de reajuste, {com_resultado} com resultado, e {len(partes)} de atrasado")
        print(f"{len(casos) * len(dias)} contas ({len(com)} contratos com aditivos lidos), {anos} com aniversário sem reajuste, {numeros} com valor por mês: {ruins} diferentes")
        raise SystemExit(bool(ruins))


if __name__ == "__main__":
    main(*sys.argv[1:])
