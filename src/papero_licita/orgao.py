"""O raio-x de um órgão comprador, só com os contratos que ele publicou no PNCP: quando assina, quanto depende de poucos
fornecedores, quanto abre para quem é novo e com que frequência o fornecedor continua depois que o contrato acaba.

`continuidade` procura, para cada contrato de serviço que acabou, o contrato novo do mesmo órgão com objeto parecido. A
prorrogação por aditivo não entra, porque nela o contrato não chega a acabar. Sem sucessor publicado, o caso fica de fora."""

from __future__ import annotations

import math
import re
import statistics
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date, timedelta

from . import gestao, raiox
from .modelo import dobrar
from .reajuste import mais_meses

MINIMO = 5  # casos, para mostrar uma proporção
PARECE = 0.7
_PALAVRA = re.compile(r"[a-z]{4,}")
_COMUM = set("contratacao empresa empresas especializada especializado especializadas prestacao servico servicos para pela pelo pelos pelas atender atendimento necessidades necessidade demanda demandas municipal municipio secretaria secretarias fornecimento aquisicao objeto contrato presente termo referencia conforme condicoes edital anexo anexos pessoa juridica futura eventual registro precos preco visando destinado destinados destinada junto sobre como entre outros demais bem incluindo incluso prefeitura estado federal estadual dispensa pregao eletronico licitacao processo administrativo lote item itens quantidades exigencias estabelecidas instrumento constitui execucao tecnicos tecnica unidade unidades orgao meio atraves mediante especificacoes descritas especificacao quantitativos regime periodo meses continuos continuado continuada continuo natureza forma sendo este esta deste desta cada".split())


def palavras(objeto: str | None) -> frozenset[str]:
    """As palavras que dizem o que é o serviço, sem a fórmula que todo contrato repete e sem o plural."""
    return frozenset(p.rstrip("s")[:9] for p in _PALAVRA.findall(dobrar(objeto or "")[:400]) if p not in _COMUM)


def pesos(textos: list[frozenset[str]]) -> dict[str, float]:
    """Palavra que o órgão põe em quase todo contrato (o próprio nome, a cidade) pesa pouco; "elevadores" pesa muito."""
    n = Counter(p for ps in textos for p in ps)
    return {p: math.log((len(textos) + 1) / k) for p, k in n.items()}


def parecidos(a: frozenset, b: frozenset, peso: dict[str, float]) -> float:
    soma = lambda ps: sum(peso[p] for p in ps)
    return soma(a & b) / (soma(a | b) or 1) if len(a & b) >= 2 else 0.0


# credenciamento contrata todos os que se habilitam, e compra de material não tem um "próximo contrato": só serviço conta
_FORA = re.compile(r"credenciamento|chamamento|chamada publica|reempenh|\baquisic|\bcompra d|leilao|patrocinio|inscric|show\b|artistic|apresentacao (?:musical|artistica)|estagi|bolsa|plantao|plantoes|plantonista|\baditivo\b")


def _vale(c: dict) -> float:
    return c["valor"] if 0 < (c["valor"] or 0) <= raiox.VALOR_MAXIMO else 0


def continuidade(contratos: list[dict], hoje: date) -> dict:
    """Dos contratos que acabaram e tiveram um sucessor, em quantos o fornecedor é o mesmo."""
    fichas = []
    for c in contratos:
        ini, fim = gestao.dia(c["inicio"]) or gestao.dia(c["assinatura"]), gestao.dia(c["fim"])
        if ini and fim and (fim - ini).days >= 150 and dobrar(c["categoria"] or "").startswith("servicos") and not _FORA.search(dobrar(c["objeto"] or "")):
            fichas.append((ini, fim, palavras(c["objeto"]), c))
    fichas.sort(key=lambda f: (f[0], f[3]["controle"]))
    peso, inicios, pares = pesos([f[2] for f in fichas]), [f[0] for f in fichas], []
    iguais: dict[frozenset, list] = {}
    for ini, _, ps, c in fichas:
        iguais.setdefault(ps, []).append((ini, c["cnpj"][:8]))
    for ini, fim, ps, c in fichas:
        if fim > hoje - timedelta(days=90) or len(ps) < 2:
            continue
        # vários fornecedores para o mesmo objeto (lotes, rateio): não há um sucessor só
        if any(q != c["cnpj"][:8] and abs((i2 - ini).days) <= 60 for i2, q in iguais[ps]):
            continue
        de, ate = max(fim - timedelta(days=45), ini + timedelta(days=91)), fim + timedelta(days=120)
        melhor = None
        for ini2, _, ps2, d in fichas[bisect_left(inicios, de) : bisect_right(inicios, ate)]:
            if (p := parecidos(ps, ps2, peso)) >= PARECE:
                nota = (p, c["unidade"] == d["unidade"], -abs((ini2 - fim).days))
                if melhor is None or nota > melhor[0]:
                    melhor = nota, d
        if melhor:
            pares.append((c, melhor[1]))
    return {"casos": len(pares), "ficou": sum(a["cnpj"][:8] == b["cnpj"][:8] for a, b in pares), "pares": pares}


NO_PAIS = {"casos": 8816, "ficou": 64, "medido": "2026-12-29"}  # % em 7.381 órgãos com 30 contratos ou mais; em 40 pares lidos, 36 certos
GRANDE = 20000  # contratos: acima disso a continuidade olha só os mais recentes


def raio(linhas: list[dict], hoje: date) -> dict:
    """O retrato do órgão nos doze meses fechados mais recentes."""
    unicos: dict[tuple, dict] = {}
    for c in sorted(linhas, key=lambda c: c["controle"]):
        if gestao.eh_contrato(c) and not c.get("receita"):
            unicos.setdefault(raiox.chave(c), c)
    cs = list(unicos.values())
    fecha = hoje.replace(day=1)
    abre = mais_meses(fecha, -12)
    ano = [c for c in cs if (a := gestao.dia(c["assinatura"])) and abre <= a < fecha]
    meses = [{"m": f"{(x := mais_meses(abre, k)).year}-{x.month:02}", "n": 0, "valor": 0.0} for k in range(12)]
    de = {x["m"]: x for x in meses}
    donos: dict[str, list[dict]] = {}
    for c in ano:
        x = de[c["assinatura"][:7]]
        x["n"] += 1
        x["valor"] = round(x["valor"] + _vale(c), 2)
        donos.setdefault(c["cnpj"][:8], []).append(c)
    total = sum(map(_vale, ano))
    soma = lambda ls: round(sum(map(_vale, ls)), 2)
    # há órgão que quase não publica valor: a fatia por valor diria que um só fornecedor tem tudo
    por_valor = bool(ano) and sum(_vale(c) > 0 for c in ano) >= 0.8 * len(ano)
    maiores = sorted(donos.items(), key=(lambda x: (-soma(x[1]), -len(x[1]), x[0])) if por_valor else (lambda x: (-len(x[1]), -soma(x[1]), x[0])))
    fatia = lambda ls: round(100 * soma(ls) / total, 1) if por_valor else round(100 * len(ls) / len(ano), 1)
    datas: dict[str, list[date]] = {}
    for c in cs:
        if a := gestao.dia(c["assinatura"]):
            datas.setdefault(c["cnpj"][:8], []).append(a)
    # novo: quem não tinha assinado nada com o órgão nos doze meses anteriores ao primeiro contrato do período
    novos = sum(not any(mais_meses(p, -12) <= a < p for a in datas[r]) for r, ls in donos.items() for p in [min(gestao.dia(c["assinatura"]) for c in ls)])
    x = continuidade(sorted(cs, key=lambda c: c["assinatura"] or "", reverse=True)[:GRANDE], hoje)
    ate = (hoje + timedelta(180)).isoformat()
    acaba = sorted((c for c in cs if hoje.isoformat() <= (c["fim"] or "") <= ate), key=lambda c: (-_vale(c), c["controle"]))
    prazos = [round((b - a).days / 30.4375) for c in ano if (a := gestao.dia(c["inicio"])) and (b := gestao.dia(c["fim"])) and b > a]
    resumo = lambda c: {**{k: c[k] for k in ("controle", "objeto", "valor", "inicio", "fim", "nome")}, "raiz": c["cnpj"][:8]}
    nome = max(cs, key=lambda c: c["publicado"] or "") if cs else {}
    onde = Counter((c["municipio"], c["uf"]) for c in cs if c["municipio"]).most_common(1)
    lugar = onde[0][0] if onde and onde[0][1] >= 0.6 * len(cs) else (None, None)  # órgão nacional publica de várias cidades
    return {"orgao": nome.get("orgao"), "municipio": lugar[0], "uf": lugar[1], "de": abre.isoformat(), "ate": (fecha - timedelta(1)).isoformat(), "contratos": len(ano), "valor": round(total, 2), "mediana": statistics.median(v) if (v := [_vale(c) for c in ano if _vale(c)]) else None,
            "prazo": round(statistics.median(prazos)) if prazos else None, "meses": meses, "n_fornecedores": len(donos), "novos": novos, "por_valor": por_valor,
            "fornecedores": [{"nome": max(ls, key=_vale)["nome"], "raiz": r, "contratos": len(ls), "valor": soma(ls), "parte": fatia(ls)} for r, ls in maiores[:5]],
            "continuidade": {"casos": x["casos"], "ficou": x["ficou"], "minimo": MINIMO, "pais": NO_PAIS, "exemplos": [{"antes": resumo(a), "depois": resumo(b), "ficou": a["cnpj"][:8] == b["cnpj"][:8]} for a, b in sorted(x["pares"], key=lambda p: p[0]["fim"], reverse=True)[:6]]},
            "acabando": [resumo(c) for c in acaba[:12]], "n_acabando": len(acaba)}  # fmt: skip
