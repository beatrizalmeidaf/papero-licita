"""O relatório: um dicionário (JSON) e a mesma coisa em Markdown."""

from __future__ import annotations

import re
import textwrap

from . import atestados, balanco, fatos, regras, retificacao
from .habilitacao import TIPOS, Resultado, analisar
from .modelo import Documento

AVISO = (
    "Este relatório aponta onde olhar. Não diz que a empresa está apta nem substitui a leitura do edital. "
    "Na medição cega (16 editais, 251 exigências, anotação ainda sem revisão humana), 5% das exigências não foram "
    "identificadas. Página não lida com segurança precisa ser conferida no original."
)


def contratacao(pncp: dict | None) -> dict:
    """O que identifica a licitação, do registro publicado no PNCP."""
    c = (pncp or {}).get("contratacao", pncp or {})
    if not c:
        return {}
    return {
        "objeto": textwrap.shorten(str(c.get("objetoCompra") or ""), 300, placeholder="…"),
        "orgao": (c.get("orgaoEntidade") or {}).get("razaoSocial") or "",
        "local": "/".join(filter(None, ((c.get("unidadeOrgao") or {}).get(k) for k in ("municipioNome", "ufSigla")))),
        "numero": c.get("numeroCompra") or "", "modalidade": c.get("modalidadeNome") or "",
        "encerramento": str(c.get("dataEncerramentoProposta") or "")[:16], "valor": c.get("valorTotalEstimado"),
    }  # fmt: skip


def fatos_principais(docs: list[Documento]) -> dict:
    """De cada fato, o valor que o edital traz (se traz mais de um, o que mais aparece), com a fonte.
    O edital vem antes da contagem: anexo de versão antiga pode repetir mais vezes o valor velho."""
    grupos: dict[str, dict] = {}
    for f in fatos.extrair(docs):
        grupos.setdefault(f.fato, {}).setdefault(f.valor, []).append(f)
    out = {}
    for k, vs in grupos.items():
        v, fl = max(vs.items(), key=lambda x: (sum(f.tipo_doc == "edital" for f in x[1]), len(x[1])))
        fl = sorted(fl, key=lambda f: f.tipo_doc != "edital")
        out[k] = {"nome": fatos.FATOS[k][0], "valor": v, "outros": len(vs) - 1, "fonte": fl[0].clausula.citar(fl[0].janela(300))}  # fmt: skip
    return out


def montar(
    docs: list[Documento], pncp: dict | None = None, resultado: Resultado | None = None
) -> dict:
    velhas = retificacao.substituidas(docs)
    atuais = [d for d in docs if d.nome not in velhas]
    r = resultado or analisar(atuais)
    comp = [retificacao.comparar(a, b) for a, b in retificacao.versoes(docs)]
    for c in comp:
        for m in c["mudancas"]:
            m.pop("_ab", None)
    alertas = fatos.contradicoes(docs, pncp)
    for c in alertas:  # número lido de imagem pode ser erro de leitura: não vai para os principais
        if any(f.get("imagem") for v in c["valores"] for f in v["fontes"]):
            c["nivel"] = "conferir"
    do_pncp = contratacao(pncp)
    return {
        "aviso": AVISO,
        "contratacao": do_pncp,
        **({"objeto": o} if not do_pncp.get("objeto") and (o := fatos.objeto(atuais)) else {}),
        "fatos": fatos_principais(atuais),
        "documentos": [
            {"nome": d.nome, "tipo": d.tipo, "paginas": d.paginas, "clausulas": len(d.clausulas), "erro": d.erro,
             "igual_a": d.igual_a, "versao_antiga": d.nome in velhas}
            for d in docs
        ],
        "nao_lido_com_seguranca": [{"documento": n, "pagina": p or None, "motivo": m} for n, p, m in r.paginas_inseguras],
        "contradicoes": alertas,
        "regras": regras.achar(atuais, contratacao(pncp).get("modalidade", "")),
        "atestado": atestados.exigido(atuais),
        "economica": balanco.exigido(atuais),
        "anexos_nao_encontrados": fatos.anexos_ausentes(atuais),
        "campos_em_branco": fatos.campos_em_branco(atuais),
        "retificacoes": comp,
        "exigencias": [e.to_dict() for e in r.exigencias],
        "nao_encontrados": [{"tipo": k, "nome": TIPOS[k][1]} for k in r.nao_encontrados],
        "dispensas": [c.citar() for c in r.dispensas],
        "cobertura": {"clausulas_com_obrigacao": len(r.destinos), "sem_destino": [c.citar() for c in r.sem_destino],
                      "proporcao": round(r.cobertura, 3)},
    }  # fmt: skip


def _linha(t: str, n: int = 260) -> str:
    t = re.sub(r"\s+", " ", t).replace("|", "¦").replace("<", "&lt;")
    return t if len(t) <= n else t[:n].rstrip() + "…"


def _onde(f: dict) -> str:
    doc = f["documento"].split("/")[-1]
    return (
        f"{doc}, "
        + (f["local"] or f"p. {f['pagina']}")
        + (f", item {f['item']}" if f["item"] else "")
    )


def _valor(v) -> str:
    if isinstance(v, (tuple, list)) and len(v) == 2 and not isinstance(v[0], str):
        return f"{v[0]} {v[1]}"
    if isinstance(v, float):
        return f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if isinstance(v, list):
        return " ou ".join(map(str, v))
    return str(v)


def markdown(rel: dict) -> str:
    o = ["# Auditoria do edital", "", f"> {rel['aviso']}", ""]
    ruins = rel["nao_lido_com_seguranca"]
    o += ["## 1. O que não foi lido com segurança", ""]
    por: dict[tuple, list] = {}
    for x in ruins:
        por.setdefault((x["documento"], x["motivo"]), []).append(x["pagina"])
    o += [
        f"- **{d}**" + (f", p. {', '.join(str(p) for p in ps if p)}" if any(ps) else "") + f": {m}"
        for (d, m), ps in por.items()
    ] or ["Nada a apontar."]
    fora = [d["nome"] for d in rel["documentos"] if d["versao_antiga"]]
    o += [
        f"- **{n}** ficou fora das seções 3 e 5 a 8: há versão mais nova quase igual (ver seção 4)."
        for n in fora
    ]
    o += [
        "",
        "## 2. Possíveis contradições",
        "",
        "Compara só a versão mais nova de cada documento e os dados do PNCP. Pode ser contradição ou itens com condições próprias.",
        "",
    ]
    outros = False
    for c in rel["contradicoes"]:
        if c["nivel"] != "principal" and not outros:
            outros = True
            o += [
                "",
                "**A conferir** (prazos e datas; na maioria das vezes são de coisas diferentes):",
                "",
            ]
        o.append(
            f"- **{c['nome']}**"
            + (f" (publicado no PNCP: {_valor(c['pncp'])})" if c["pncp"] else "")
            + (" (o modelo acha que é ruído)" if c.get("provavel_ruido") else "")
            + (
                " (diferença abaixo de 0,1%: deve ser arredondamento)"
                if c["gravidade"] == "baixa"
                else ""
            )
        )
        o += [
            f"  - **{_valor(v['valor'])}**: {_onde(v['fontes'][0])}: “{_linha(v['fontes'][0]['trecho'], 180)}”"
            for v in c["valores"]
        ]
    o += [] if rel["contradicoes"] else ["Nenhuma encontrada nos fatos verificados."]
    o += ["", "## 3. Anexos citados e não encontrados; campos em branco", ""]
    o += [
        f"- Anexo {a['anexo']} ({a['titulo']}): citado em {_onde(a['citado_em'])}"
        for a in rel["anexos_nao_encontrados"]
    ]
    o += [
        f"- Campo não preenchido `{_linha(c['campo'], 80)}`: {_onde(c['fonte'])}"
        for c in rel["campos_em_branco"]
    ]
    o += [] if rel["anexos_nao_encontrados"] or rel["campos_em_branco"] else ["Nada a apontar."]
    o += ["", "## 4. O que mudou entre versões", ""]
    for r in rel["retificacoes"]:
        o += [f"### {r['antes'].split('/')[-1]} → {r['depois'].split('/')[-1]}", "",
              f"{len(r['mudancas'])} mudanças, {r['relevantes']} com efeito provável. Confira qual é a mais nova.", ""]  # fmt: skip
        for m in sorted(r["mudancas"], key=lambda m: not m["afeta"]):
            if not m["afeta"]:
                continue
            efeito = ", ".join(
                retificacao.nome_fato(a).replace("habilitacao:", "habilitação: ").replace("_", " ")
                for a in m["afeta"]
            )
            o.append(f"- **{m['mudanca']}** ({efeito}), {_onde(m['depois'] or m['antes'])}")
            o += [f"  - {k}: “{_linha(m[k]['trecho'])}”" for k in ("antes", "depois") if m[k]]
        o.append("")
    o += [] if rel["retificacoes"] else ["Só uma versão de cada documento no pacote."]
    for sit, titulo in (
        ("exigido", "## 5. Exigências de habilitação"),
        ("revisar", "## 6. Revisar"),
    ):
        o += [
            "",
            titulo,
            "",
            "| Documento | Onde | Trecho |" + (" Motivo |" if sit == "revisar" else ""),
            "|---|---|---|" + ("---|" if sit == "revisar" else ""),
        ]
        for e in sorted(
            (e for e in rel["exigencias"] if e["situacao"] == sit),
            key=lambda e: list(TIPOS).index(e["tipo"]),
        ):
            o.append(
                f"| {e['nome']} | {_onde(e['fonte'])} | {_linha(e['fonte']['trecho'], 170)} |"
                + (f" {e['motivo']} |" if sit == "revisar" else "")
            )
    o += ["", "## 7. Não encontrado", "", "Não quer dizer que não seja exigido.", ""] + [
        f"- {x['nome']}" for x in rel["nao_encontrados"]
    ]
    c = rel["cobertura"]
    o += ["", "## 8. Obrigações sem classificação", "",
          f"{len(c['sem_destino'])} de {c['clausulas_com_obrigacao']} cláusulas com obrigação não entraram em nenhum tema. Leia:", ""]  # fmt: skip
    o += [f"- {_onde(x)}: {_linha(x['trecho'], 200)}" for x in c["sem_destino"]]
    if rel.get("regras"):
        o += ["", "## 9. Regras da disputa", "", "Onde o edital trata de cada assunto; o trecho não foi interpretado.", ""]
        o += [f"- **{x['nome']}** ({_onde(x['fontes'][0])}): {_linha(x['fontes'][0]['trecho'])}" for x in rel["regras"]]
    return "\n".join(o) + "\n"


def titulo(rel: dict) -> str:
    if objeto := (rel.get("contratacao") or {}).get("objeto") or rel.get("objeto"):
        return re.sub(r"^\[[^\]]*\]\s*-\s*", "", objeto)  # "[Portal de Compras Públicas] - "
    ds = sorted(rel["documentos"], key=lambda d: (d["tipo"] != "edital", d["versao_antiga"]))
    nome = re.sub(r"^(\d\d_)+|\.\w{3,4}$", "", ds[0]["nome"].split("/")[-1]) if ds else ""
    return " ".join(nome.replace("_", " ").split()) or "Pacote sem nome"


def resumir(rel: dict) -> dict:
    if rel.get("contrato"):  # os dados curtos que o painel mostra
        out = {r["assunto"]: r["dado"] for r in rel["regras"] if r["dado"]}
        base = next((r.get("data_base") for r in rel["regras"] if r["assunto"] == "reajuste"), "")
        return {"lido": True, **out, **({"data_base": base} if base else {})}
    exig = {e["tipo"] for e in rel["exigencias"] if e["situacao"] == "exigido"}
    c = rel.get("contratacao") or {}
    return {
        "tipos": sorted(exig - {"outro_documento", "sicaf"}), "pontos": sorted({r["assunto"] for r in rel.get("regras") or []} & {"visita", "amostra", "garantia_proposta", "garantia_contrato", "me_epp"}),
        "valor": (rel.get("fatos") or {}).get("valor_total", {}).get("valor") or c.get("valor"), "documentos": len(exig), "orgao": c.get("orgao", ""), "local": c.get("local", ""), "modalidade": c.get("modalidade", ""),
        "paginas": sum(d["paginas"] or 0 for d in rel["documentos"]), "sessao": (rel.get("fatos") or {}).get("sessao", {}).get("valor") or c.get("encerramento", ""),
        "propostas": str(c.get("encerramento") or "")[:10], "data_do_edital": bool((rel.get("fatos") or {}).get("sessao")),
        "divergencias": sum(x["nivel"] == "principal" and not x.get("provavel_ruido") for x in rel["contradicoes"]),
        "mudancas": sum(r["relevantes"] for r in rel["retificacoes"]),
    }  # fmt: skip
