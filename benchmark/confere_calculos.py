"""Refaz, com outro método e em frações exatas, as contas que viram dinheiro ou prazo, e aponta qualquer diferença: reajuste,
períodos, atrasado, correção de nota, preço mínimo, limite de aditivo, prazo de impugnação e os dois meses da nota.

Nada aqui chama as funções auxiliares do programa: datas em número de meses, percentual em fração. Metade dos casos é de
fronteira: dia 29, 30 e 31, véspera e dia do aniversário, meio centavo, índice negativo, mês que falta.

python benchmark/confere_calculos.py [quantos]
"""

import calendar
import random
import sys
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction as F

from papero_licita import aditivo, lance, pagamentos, reajuste

UM = timedelta(days=1)


def ano_mais(d: date, n: int) -> date:
    return date(d.year + n, 2, 28) if (d.month, d.day) == (2, 29) and not calendar.isleap(d.year + n) else d.replace(year=d.year + n)


def mes_mais(d: date, n: int) -> date:
    a, m = d.year, d.month + n
    while m > 12:
        a, m = a + 1, m - 12
    x = d.day
    while True:
        try:
            return date(a, m, x)
        except ValueError:
            x -= 1


def sobe(x: F, casas: int) -> F:
    """Meio para cima, longe do zero, como o arredondamento comercial."""
    k = 10**casas
    n = abs(x) * k
    n = n.numerator // n.denominator + (n - n.numerator // n.denominator >= F(1, 2))
    return F(n, k) * (1 if x >= 0 else -1)


def perto(a, b, c=1e-9):
    return a == b or a is not None and b is not None and abs(float(a) - float(b)) <= c


def sorteia_serie(r: random.Random) -> dict[str, Decimal]:
    s = {f"{a}-{m:02}": Decimal(r.randint(-90, 180)) / 100 for a in range(2018, 2027) for m in range(1, 13)}
    s.pop("2026-12")
    if r.random() < 0.3:
        s.pop("2026-11")
    if r.random() < 0.03:
        s.pop(f"{r.randint(2020, 2025)}-{r.randint(1, 12):02}")
    return s


def dia(r: random.Random, a: int, b: int) -> date:
    d = date(a, 1, 1) + r.randrange((date(b, 12, 31) - date(a, 1, 1)).days) * UM
    return r.choice([d, d, d.replace(day=calendar.monthrange(d.year, d.month)[1]), d.replace(day=1), date(2024, 2, 29), date(2020, 2, 29)])


def conta(s, de, v, hoje, fim):
    limite = fim - 30 * UM if fim else None
    ref = min(hoje, limite) if limite and ano_mais(de, 1) <= limite else hoje
    n = sum(ano_mais(de, k) <= ref for k in range(1, 30))
    if not n:
        return {"motivo": "cedo"}
    ms = []
    for k in range(1, 12 * n + 1):
        x = de.year * 12 + de.month - 1 + k
        ms.append(f"{x // 12}-{x % 12 + 1:02}")
    tem = [m for m in ms if m in s]
    if len(ms) - len(tem) > 2 or tem != ms[: len(tem)]:
        return {"motivo": "falta"}
    f = F(1)
    for m in tem:
        f *= 1 + F(s[m]) / 100
    pct = sobe((f - 1) * 100, 4)
    novo = sobe(F(Decimal(str(v))) * (1 + pct / 100), 2)
    return {"n": n, "aniversario": ano_mais(de, n), "pct": pct, "novo": novo, "dif": novo - F(Decimal(str(v)))}


def meses_inteiros(desde, ate):
    return max([k for k in range(0, 400) if mes_mais(desde, k) <= ate], default=0) if ate >= desde else 0


def main(quantos: int) -> None:
    r, ruins, feitas = random.Random(29), [], {}

    def ve(nome, certo, *dados):
        feitas[nome] = feitas.get(nome, 0) + 1
        if not certo:
            ruins.append((nome, *dados))

    for _ in range(quantos):
        s, de = sorteia_serie(r), dia(r, 2018, 2026)
        hoje = r.choice([date(2026, 12, 29), dia(r, 2022, 2026), ano_mais(de, 1), ano_mais(de, 1) - UM, ano_mais(de, 2)])
        hoje = max(min(hoje, date(2026, 12, 31)), de)
        v = r.choice([round(r.uniform(100, 9e7), 2), 0.05, 1e6, 33.33])
        fim = r.choice([None, dia(r, 2024, 2030), ano_mais(de, 1) + 30 * UM, ano_mais(de, 1) + 29 * UM, ano_mais(de, 2) - UM])
        a, b = reajuste.conta(s, de, v, hoje, fim), conta(s, de, v, hoje, fim)
        if "motivo" in b:
            ve("reajuste", a.get("motivo") == b["motivo"], de, v, hoje, fim, a, b)
            continue
        ve("reajuste", a.get("anos") == b["n"] and a["aniversario"] == b["aniversario"].isoformat() and perto(a["percentual"], b["pct"]) and perto(a["novo"], b["novo"], 1e-6) and perto(a["diferenca"], b["dif"], 1e-6), de, v, hoje, fim, a, b)
        cobre, ini = r.choice([1, 7, 12, 24, 36, 60]), r.choice([None, de, de + r.randrange(60) * UM])
        desde = max(b["aniversario"], ini or de)
        p = reajuste.parcelas(a["diferenca"], cobre, desde, hoje, fim)
        por_mes = F(sobe(b["dif"] / cobre, 2)) if b["dif"] >= 0 else None  # negativo não vira pedido
        if por_mes is not None:
            n = meses_inteiros(desde, min(hoje, fim + UM) if fim else hoje)
            ve("atrasado", perto(p["mes"], por_mes) and p["meses_atraso"] == n and perto(p["atrasado"], por_mes * n, 1e-6) and (not fim or perto(p["ate_fim"], por_mes * meses_inteiros(desde, fim + UM), 1e-6)), desde, cobre, hoje, fim, p, por_mes, n)
        # cada período conta seus meses uma vez só, e a soma é o que se deve
        total, passo = F(0), reajuste.periodos(s, de, v, cobre, ini, hoje, fim)
        for k in range(1, b["n"] + 1):
            x = conta(s, de, v, ano_mais(de, k), None)
            if "motivo" in x or x["dif"] <= 0:
                continue
            i, f_ = max(ano_mais(de, k), ini or de), min(hoje, fim + UM) if fim else hoje
            if k < b["n"]:
                f_ = min(f_, ano_mais(de, k + 1))
            total += sobe(x["dif"] / cobre, 2) * meses_inteiros(i, f_)
        ve("períodos", len(passo) == b["n"] and perto(sum(x["atrasado"] for x in passo), total, 1e-4) and perto(passo[-1]["acumulado"], b["pct"]), de, v, hoje, fim, cobre, ini, passo, float(total))

    for _ in range(quantos):  # nota em atraso
        s, vence = sorteia_serie(r), dia(r, 2020, 2026)
        ate = min(vence + r.choice([0, 1, 30, 31, r.randrange(900)]) * UM, date(2026, 12, 31))
        vence, valor, juros, multa = min(vence, ate), Decimal(r.randint(1, 10**9)) / 100, r.choice([0, 1, 0.5, 0.033]), r.choice([0, 2, 10])
        c = pagamentos.correcao(valor, vence, ate, s, juros, multa)
        f, faltam, por = 1.0, set(), {}
        for k in range(1, (ate - vence).days + 1):  # dia a dia, e não mês a mês
            d = vence + k * UM
            por[(d.year, d.month)] = por.get((d.year, d.month), 0) + 1
        for (a, m), n in por.items():
            x = s.get(f"{a}-{m:02}")
            if x is None:
                faltam.add(f"{a}-{m:02}")
            else:
                f *= (1 + float(x) / 100) ** (n / calendar.monthrange(a, m)[1])
        n = (ate - vence).days
        ve("correção de nota", c["dias"] == n and set(c["faltam"]) == faltam and perto(c["atualizacao"], max(0, float(valor) * (f - 1)), 0.0051 + float(valor) * 1e-12) and perto(c["juros"], sobe(F(valor) * F(Decimal(str(juros))) * n / 3000, 2)) and perto(c["multa"], sobe(F(valor) * F(Decimal(str(multa))) / 100, 2) if n else 0), valor, vence, ate, juros, multa, c, f)
        em = dia(r, 2024, 2026)
        x = pagamentos.situacao({"valor": 10, "vencimento": em.isoformat(), "emissao": em.isoformat()}, hj := em + r.randrange(58, 66) * UM)
        ve("dois meses da nota", x["passou"] == (hj > mes_mais(em, 2)), em, hj, x)

    for _ in range(quantos):  # lance e aditivo
        custo, ind, imp, mar = round(r.uniform(1, 1e7), 2), round(r.uniform(0, 40), 2), round(r.uniform(0, 30), 2), round(r.uniform(0, 30), 2)
        q = lambda x: F(Decimal(str(x)))
        m, exato = lance.minimo(custo, ind, imp, mar), q(custo) * (1 + q(ind) / 100) / (1 - (q(imp) + q(mar)) / 100)
        ve("preço mínimo", exato <= q(m) < exato + F(1, 100), custo, ind, imp, mar, m)
        z, res = lance.sobra(m, custo, ind, imp), q(m) * (1 - q(imp) / 100) - q(custo) * (1 + q(ind) / 100)
        ve("sobra do lance", perto(z["reais"], sobe(res, 2)) and perto(z["percentual"], sobe(100 * res / q(m), 2)), custo, ind, imp, mar, z, float(res))
        orc = round(r.uniform(100, 1e7), 2)
        lan = r.choice([round(orc * r.uniform(0.3, 1), 2), round(orc * 0.75, 2), round(orc * 0.85, 2), round(orc * 0.5, 2)])
        for regra in ("obra", "servico"):
            e, pc = lance.exequivel(lan, orc, regra), q(lan) / q(orc)
            quer = "suspeito" if pc < (F(3, 4) if regra == "obra" else F(1, 2)) else "garantia" if regra == "obra" and pc < F(17, 20) else "ok"
            ve("inexequível", e["nivel"] == quer and perto(e["garantia"], q(orc) - q(lan) if regra == "obra" and quer != "ok" else 0, 1e-6), lan, orc, regra, e)
        base, ts = round(r.uniform(1000, 1e7), 2), []
        for k in range(r.randrange(4)):
            ts.append({"tipoTermoContratoNome": "Termo Aditivo", "numeroTermoContrato": str(k), "dataAssinatura": f"2026-0{k + 1}-10", "qualificacaoAcrescimoSupressao": True, "valorAcrescido": round(base * r.choice([0.05, 0.1, 0.125, 0.25]), 2), "objetoTermoContrato": r.choice(["acréscimo de quantitativo", "supressão de itens"])})
        l = aditivo.limite({"valor": base, "objeto": "serviço de apoio"}, ts)
        mais = sum(q(t["valorAcrescido"]) for t in ts if "acr" in t["objetoTermoContrato"])
        ve("limite de aditivo", perto(l["acrescimo"]["usado"], mais, 0.006) and perto(l["acrescimo"]["percentual"], 100 * mais / q(base), 0.0051) and l["acrescimo"]["passou"] == (mais > F(-((-q(base) * 25) // 1), 100)), base, l)

    # três dias úteis antes da sessão, contados um a um contra o calendário de feriados nacionais, escrito à mão
    feriados = {date(2026, *x) for x in ((1, 1), (2, 16), (2, 17), (4, 3), (4, 21), (5, 1), (6, 4), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25))} | {date(2025, *x) for x in ((1, 1), (3, 3), (3, 4), (4, 18), (4, 21), (5, 1), (6, 19), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25))}
    d = date(2025, 1, 15)
    while d < date(2026, 12, 31):
        x, n = d, 0
        while n < 3:
            x -= UM
            n += x.weekday() < 5 and x not in feriados
        p = reajuste.limite_pedido(d)
        # o programa também deixa de fora ponto facultativo: pode avisar antes, e nunca depois
        ve("prazo para impugnar", p <= x and (x - p).days <= 7, d, p, x)
        d += UM
    for n, k in feitas.items():
        print(f"{n}: {k} contas, {sum(x[0] == n for x in ruins)} diferentes")
    for x in ruins[:8]:
        print("  DIFERENTE", *x)
    raise SystemExit(bool(ruins))


main(int(sys.argv[1]) if len(sys.argv) > 1 else 4000)
