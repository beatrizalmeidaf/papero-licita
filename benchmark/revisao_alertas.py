"""Revisão dos alertas em concorrência por um especialista, e o recálculo dos números com o que ele respondeu.

python revisao_alertas.py montar ALERTAS.json pagina.html        página única, abre sem internet
python revisao_alertas.py calcular ALERTAS.json respostas.json   acerto pela resposta do especialista e concordância com a IA
python revisao_alertas.py calcular ALERTAS.json a.json b.json    com dois especialistas, também a concordância entre eles

ALERTAS.json: [{lote, num, pid, pasta, alerta}], com o alerta como sai de fatos.contradicoes e o número dele em
julgamento_alertas_concorrencia.json. A página não mostra o julgamento da IA nem o mês, para não influenciar.
"""

import base64
import hashlib
import io
import json
import random
import re
import sys
from pathlib import Path

from avaliar import AQUI, ic
from revisao import kappa

LOTE = "alertas-nov-jan"
PERGUNTA = {
    "sessao": "A data da sessão é diferente?", "valor_total": "O valor da contratação é diferente?", "vigencia_contrato": "A vigência do contrato é diferente?",
    "validade_proposta": "A validade da proposta é diferente?", "prazo_pagamento": "O prazo de pagamento é diferente?", "prazo_entrega": "O prazo de entrega é diferente?", "prazo_execucao": "O prazo de execução é diferente?",
}  # fmt: skip


def chave(x: dict) -> str:
    return hashlib.sha256(f"{x['lote']}|{x['num']}|{x['pid']}".encode()).hexdigest()[:10]


def escritas(v) -> list[str]:
    """Como o valor pode estar escrito na página."""
    if isinstance(v, list):
        return [f"{v[0]} (", f"{v[0]:02} (", f"{v[0]} {v[1]}", f"{v[0]:02} {v[1]}"]
    if isinstance(v, (int, float)):
        return [f"{v:,.2f}".translate(str.maketrans(",.", ".,"))]
    a, m, d = v[:10].split("-")
    return [f"{d}/{m}/{a}", f"{d}.{m}.{a}", f"{int(d)}/{int(m)}/{a}"]


def recorte(pdf: bytes, pagina: int, caixa: list[float], valor, margem: float) -> str:
    """A faixa da página em volta do trecho, com ele destacado. Trecho que é uma tabela ou página inteira: só a linha do valor."""
    import pypdfium2 as pdfium
    from PIL import Image, ImageChops, ImageDraw

    p = pdfium.PdfDocument(pdf)[pagina - 1]
    larg, alt = p.get_size()
    e = min(1.7, 1200 / larg)
    img = p.render(scale=e).to_pil().convert("RGB")
    x0, y0, x1, y1 = caixa
    if y1 - y0 > 110:
        tp = p.get_textpage()
        linhas = []
        for busca in escritas(valor):
            achado = tp.search(busca)
            while o := achado.get_next():
                _, b, _, c = tp.get_charbox(o[0])
                if y0 - 2 <= alt - c and alt - b <= y1 + 2:
                    linhas.append((alt - c, alt - b))
        if linhas:
            y0, y1 = min(linhas)
    marca = Image.new("RGB", img.size, "white")
    ImageDraw.Draw(marca).rectangle((x0 * e - 4, y0 * e - 3, x1 * e + 4, y1 * e + 3), fill=(255, 230, 92))
    img = ImageChops.multiply(img, marca).crop((0, int(max(0, y0 - margem) * e), img.width, int(min(alt, y1 + margem) * e)))
    b = io.BytesIO()
    img.save(b, "WEBP", quality=55, method=6)
    return "data:image/webp;base64," + base64.b64encode(b.getvalue()).decode()


def montar(entrada, saida) -> None:
    from papero_licita.pacote import listar

    todos, out, abertos, sem = json.loads(Path(entrada).read_text(encoding="utf-8")), [], {}, 0
    for x in todos:
        a, valores = x["alerta"], []
        if x["pid"] not in abertos:
            abertos = {x["pid"]: dict(listar(Path(x["pasta"]))[0])}  # um processo por vez na memória
        for v in a["valores"]:
            fontes = []
            for f in v["fontes"][:3]:
                nome = f["documento"]
                foto = None
                if f.get("pagina") and f.get("bbox") and not f.get("sem_imagem"):
                    foto = recorte(abertos[x["pid"]][nome], f["pagina"], f["bbox"], v["valor"], f.get("margem", 110))
                sem += foto is None
                fontes.append({"doc": re.sub(r"^\d\d_", "", nome.split("/")[-1]), "onde": f"página {f['pagina']}" if f.get("pagina") else f.get("local") or "", "trecho": f["trecho"], "foto": foto, "fora": bool(f.get("sem_imagem"))})
            valores.append({"valor": v["valor"], "fontes": fontes})
        cnpj, _, seq, ano = x["pid"].split("_")
        out.append({"id": chave(x), "nome": a["nome"], "pergunta": PERGUNTA[a["fato"]], "valores": valores, "pncp": a.get("pncp"), "link": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{int(seq)}"})
    random.Random(2026).shuffle(out)  # quem parar no meio terá revisto uma amostra dos três meses
    pagina = (AQUI / "revisao_alertas.modelo.html").read_text(encoding="utf-8")
    assert pagina.count("/*DADOS*/") == 1
    texto = json.dumps({"lote": LOTE, "alertas": out}, ensure_ascii=False).replace("<", "\\u003c")
    Path(saida).write_text(pagina.replace("/*DADOS*/", texto), encoding="utf-8")
    print(len(out), "alertas,", sum(len(v["fontes"]) for x in out for v in x["valores"]), "trechos,", sem, "sem imagem,", Path(saida).stat().st_size // 1000, "kB")


def calcular(entrada, *arquivos) -> None:
    todos = json.loads(Path(entrada).read_text(encoding="utf-8"))
    ia = {b["lote"]: b for b in json.loads((AQUI / "julgamento_alertas_concorrencia.json").read_text(encoding="utf-8"))["lotes"]}
    vistos = []
    for arq in arquivos:
        r = json.loads(Path(arq).read_text(encoding="utf-8"))
        if r.get("lote") != LOTE:
            raise SystemExit("esse arquivo é de outra revisão")
        q, resp = r.get("quem") or {}, r.get("alertas") or {}
        print(f"== {q.get('nome') or 'sem nome'}, {q.get('experiencia') or 'experiência não informada'}")
        ps, com, pares, difere, importa, reais_mantidos = {}, {}, [], [], [], []
        for x in todos:
            y = resp.get(chave(x)) or {}
            if y.get("r") not in ("sim", "nao"):
                continue
            esp, b = y["r"] == "sim", ia[x["lote"]]
            da_ia = x["num"] in b["procedem"]
            ps.setdefault(x["pid"], []).append(esp)
            if x["num"] not in b["filtro_qwen3_14b_retirou"]:
                com.setdefault(x["pid"], []).append(esp)
            if esp:
                reais_mantidos.append(x["num"] not in b["filtro_qwen3_14b_retirou"])
                importa.append(y.get("importa"))
            pares.append((esp, da_ia))
            if esp != da_ia:
                difere.append(f"{x['lote']}, alerta {x['num']}, {x['alerta']['nome']}: especialista {'sim' if esp else 'não'}, IA {'sim' if da_ia else 'não'}" + (f" | {y['obs']}" if y.get("obs") else ""))
        vistos.append({k: y["r"] == "sim" for k, y in resp.items() if y.get("r") in ("sim", "nao")})
        if not pares:
            print("  nenhum alerta julgado")
            continue
        print(f"  {len(pares)} de {len(todos)} alertas julgados, {sum(y.get('r') == 'nao_sei' for y in resp.values())} em dúvida, fora da conta")
        for nome, g in (("alertas que procedem, só com as regras", ps), ("com o filtro Qwen3-14B", com)):
            n, k = sum(map(len, g.values())), sum(map(sum, g.values()))
            if n:
                print(f"  {nome}: {k}/{n} = {k / n:.0%}  IC95 {ic([(sum(v), len(v)) for v in g.values()])}")
        print(f"  divergências reais que o filtro mantém: {sum(reais_mantidos)}/{len(reais_mantidos)}")
        print(f"  das reais, importam para quem participa: {importa.count('sim')} sim, {importa.count('nao')} não, {len(importa) - importa.count('sim') - importa.count('nao')} sem resposta")
        print(f"  concordância com a IA: {sum(a == b for a, b in pares)}/{len(pares)}, kappa {kappa(pares):.2f}")
        for t in difere:
            print("    ", t)
    if len(vistos) == 2 and (comuns := vistos[0].keys() & vistos[1].keys()):
        ps = [(vistos[0][k], vistos[1][k]) for k in comuns]
        print(f"== os dois especialistas: {sum(a == b for a, b in ps)}/{len(ps)} iguais, kappa {kappa(ps):.2f}")


if __name__ == "__main__":
    if len(sys.argv) < 4 or sys.argv[1] not in ("montar", "calcular"):
        raise SystemExit(__doc__)
    (montar if sys.argv[1] == "montar" else calcular)(*sys.argv[2:])
