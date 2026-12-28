"""Por quanto contratações parecidas foram fechadas: preço unitário vencedor, publicado no PNCP, e o desconto sobre o estimado.

Compara só preços da mesma unidade de medida. "Unidade" em serviço não diz o que se compra (pode ser um mês, um posto
ou o contrato todo), então ali fica só o desconto."""

from __future__ import annotations

import re
import statistics
from datetime import date, timedelta

from .atestados import UNIDADES
from .contratos import PNCP, Indice
from .modelo import dobrar

COMPRAS, ITENS = 36, 5  # contratações lidas por busca e itens lidos em cada uma
MAXIMO = 80  # a busca para aqui: bastam as mais novas
VALE = 30 * 24 * 3600
_MES = re.compile(r"posto.{0,3}mes|mes(?:es)?|mensal|sv mes")
_GENERICA = re.compile(r"^(?:un|und|unid|unidades?|sv|svc?|servicos?|srv|global|conjunto|cj|kit|lote|diversos|verba|vb|item|outros?)\b")


def procurar(indice: Indice, casos: list[re.Pattern], evita: list[re.Pattern], ufs: list[str], hoje: date) -> list[dict]:
    """Contratações do último ano e meio com o assunto no objeto, das mais novas para as mais velhas."""
    marcas = ",".join("?" * len(ufs))
    with indice.abre() as b:
        rs = b.execute(f"select controle, compra, orgao, municipio, uf, objeto, publicado, assinatura from contratos where compra<>'' and coalesce(receita,0)=0 and publicado>=? {f'and uf in ({marcas})' if ufs else ''} order by publicado desc",
                       ((hoje - timedelta(550)).isoformat(), *ufs))  # fmt: skip
        out: dict[str, dict] = {}
        for r in rs:
            t = dobrar(r["objeto"] or "")
            if r["compra"] not in out and any(p.match(t) for p in casos) and not any(p.match(t) for p in evita):
                out[r["compra"]] = dict(r)
                if len(out) >= MAXIMO:
                    break
    return list(out.values())


def ler_compra(indice: Indice, compra: str, casos: list[re.Pattern]) -> list[dict] | None:
    """Os itens do assunto que já têm vencedor. None se o PNCP não respondeu."""
    m = re.fullmatch(r"(\d{14})-1-(\d{1,6})/(\d{4})", compra)
    if not m:
        return []
    url = f"{PNCP}/orgaos/{m[1]}/compras/{m[3]}/{int(m[2])}/itens"
    ls = indice.guardado("itens:" + compra, lambda pega: [{"n": i.get("numeroItem"), "o_que": " ".join(str(i.get("descricao") or "").split())[:300], "un": str(i.get("unidadeMedida") or "")[:40], "qtd": i.get("quantidade"), "est": i.get("valorUnitarioEstimado"),
                          "tipo": i.get("materialOuServico"), "tem": bool(i.get("temResultado"))} for i in pega(url, {"pagina": 1, "tamanhoPagina": 200}) or []], VALE)  # fmt: skip
    if ls is None:
        return None
    meus = [i for i in ls if i["tem"] and any(p.match(dobrar(i["o_que"])) for p in casos)]
    if not meus and len(ls) <= 2:  # item único costuma repetir o objeto com outras palavras
        meus = [i for i in ls if i["tem"]]
    out = []
    for i in sorted(meus, key=lambda i: -((i["est"] or 0) * (i["qtd"] or 0)))[:ITENS]:
        r = indice.guardado(f"venceu:{compra}:{i['n']}", lambda pega, i=i: [{"preco": x.get("valorUnitarioHomologado"), "qtd": x.get("quantidadeHomologada"), "quem": str(x.get("nomeRazaoSocialFornecedor") or "")[:120], "ordem": x.get("ordemClassificacaoSrp") or x.get("sequencialResultado"),
                             "quando": str(x.get("dataResultado") or "")[:10], "fim": bool(x.get("dataCancelamento"))} for x in pega(f"{url}/{i['n']}/resultados", {}) or []], VALE)  # fmt: skip
        if r is None:
            return None
        vale = [x for x in r if x["preco"] and not x["fim"]]
        if vale:
            v = min(vale, key=lambda x: x["preco"])
            out.append({**i, "preco": v["preco"], "quem": v["quem"], "quando": v["quando"], "qtd": v["qtd"] or i["qtd"]})
    return out


def medida(un: str, servico: bool) -> tuple[str, bool]:
    """O nome comum da unidade e se dá para comparar preço por ela."""
    t = " ".join(re.sub(r"[^a-z0-9²³/ ]", " ", dobrar(un)).split())
    if re.search(r"posto", t):
        return "posto por mês" if "mes" in t else "posto", "mes" in t
    if _GENERICA.match(t):
        return "unidade", not servico
    if _MES.fullmatch(t):
        return "mês", False
    for nome, p in UNIDADES.items():
        if re.fullmatch(p, t):
            return nome, True
    return un.strip().lower() or "não informada", not servico


def resumo(linhas: list[dict]) -> dict:
    """Por unidade de medida: quantos, mediana e a faixa do meio. E o desconto típico sobre o estimado."""
    grupos: dict[str, list[dict]] = {}
    for x in linhas:
        if (x["qtd"] or 0) > 1:  # "1 m²" pelo preço do contrato todo não é preço por m²
            grupos.setdefault(x["medida"], []).append(x)
    out = []
    for k, g in grupos.items():
        ps = sorted(x["preco"] for x in g)
        if len({x["compra"] for x in g}) >= 3 and g[0]["compara"]:
            q = statistics.quantiles(ps, n=4, method="inclusive")
            if q[2] > 5 * q[0]:
                continue  # itens diferentes demais: a mediana não diria nada
            out.append({"medida": k, "n": len(ps), "compras": len({x["compra"] for x in g}), "mediana": round(statistics.median(ps), 2), "de": round(q[0], 2), "ate": round(q[2], 2)})
    # um item por contratação pesa igual: contratação com 5 itens não conta 5 vezes
    por: dict[str, list[float]] = {}
    for x in linhas:
        if x["desconto"] is not None:
            por.setdefault(x["compra"], []).append(x["desconto"])
    ds = sorted(statistics.median(v) for v in por.values())
    return {"medidas": sorted(out, key=lambda x: -x["n"])[:4], "desconto": round(statistics.median(ds), 1) if len(ds) >= 3 else None, "n_desconto": len(ds)}


def linha(c: dict, i: dict) -> dict:
    nome, compara = medida(i["un"], i["tipo"] == "S")
    est = i["est"]
    # estimado mil vezes maior ou menor que o preço é erro de digitação do órgão
    desc = round(100 * (1 - i["preco"] / est), 1) if est and 0.05 < i["preco"] / est <= 1.0001 else None
    return {"compra": c["compra"], "controle": c["controle"], "orgao": c["orgao"], "municipio": c["municipio"], "uf": c["uf"], "o_que": i["o_que"], "un": i["un"], "medida": nome, "compara": compara,
            "qtd": i["qtd"], "estimado": est or None, "preco": i["preco"], "desconto": desc, "quem": i["quem"], "quando": i["quando"] or c["publicado"]}  # fmt: skip
