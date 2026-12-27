"""O relatório em PDF, para imprimir ou mandar ao cliente. Mesmo conteúdo das telas do site."""

from __future__ import annotations

import re
from pathlib import Path

from .habilitacao import TIPOS
from .relatorio import _valor

FONTES = Path(__file__).with_name("fontes")
LOGO = Path(__file__).with_name("web") / "telas" / "logo-claro.svg"
TINTA, FRACO, VERDE, LINHA, FUNDO = (15, 22, 38), (86, 99, 93), (11, 107, 74), (214, 221, 216), (240, 245, 242)
VERMELHO = (161, 44, 34)
GRUPOS = {
    "juridica": "Habilitação jurídica", "fiscal": "Regularidade fiscal e trabalhista",
    "economica": "Situação econômico-financeira", "tecnica": "Capacidade técnica",
    "declaracao": "Declarações", "cadastro": "Cadastro", "outro": "Outros",
}  # fmt: skip
EFEITOS = {
    "numero_data_ou_valor": "Número, data ou valor", "sessao": "Data da sessão", "valor_total": "Valor total",
    "prazo_entrega": "Prazo de entrega", "prazo_pagamento": "Prazo de pagamento", "validade_proposta": "Validade da proposta",
    "vigencia_contrato": "Vigência do contrato", "vigencia_ata": "Vigência da ata", "garantia_execucao": "Garantia de execução",
    "impugnacao": "Prazo para impugnar", "negacao_ou_excecao": "Negação ou exceção", "obrigacao": "Obrigação",
}  # fmt: skip
MOTIVOS = {
    "text_loss": "parte do texto pode ter se perdido", "garbled_text": "texto embaralhado",
    "scanned_no_text": "página digitalizada, sem texto", "sem_texto": "página sem texto",
    "reading_order": "ordem de leitura duvidosa", "unmapped_pages": "página não conferida",
    "lida_por_ocr": "lida por OCR", "desenho": "planta ou desenho",
}  # fmt: skip


def _data(t: str) -> str:
    return re.sub(r"^(\d{4})-(\d\d)-(\d\d).*", r"\3/\2/\1", t)


def _dito(v) -> str:
    if isinstance(v, float):
        return "R$ " + _valor(v)
    if isinstance(v, (list, tuple)) and v and all(isinstance(x, str) for x in v):
        return " ou ".join(dict.fromkeys(map(_data, v)))
    return _data(_valor(v))


def _arquivo(n: str) -> str:
    return re.sub(r"^(\d\d_)+", "", n.split("/")[-1])


def _onde(f: dict) -> str:
    return f"{_arquivo(f['documento'])}, " + (f["local"] or f"página {f['pagina']}") + (f", item {f['item']}" if f["item"] else "")  # fmt: skip


def _efeito(m: dict) -> str:
    af = [a for a in m["afeta"] if ":" in a] or m["afeta"]
    nomes = (a.split(":")[-1].replace(" ", "_") for a in af)
    return ", ".join(dict.fromkeys(EFEITOS.get(k) or (TIPOS[k][1] if k in TIPOS else k.replace("_", " ")) for k in nomes))  # fmt: skip


def _nome(n: str) -> str:
    n = n.removeprefix("Declaração: ")
    return n[:1].upper() + n[1:]


def _pl(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def pdf(rel: dict, marcas: dict | None = None) -> bytes:
    from fpdf import FPDF

    marcas = marcas or {}

    class Folha(FPDF):
        def header(self):
            if self.page_no() > 1:
                self.image(LOGO, 18, 9, h=6)
                self.set_draw_color(*LINHA)
                self.line(18, 18, 192, 18)
                self.set_y(24)

        def footer(self):
            self.set_y(-14)
            self.set_font("inter", size=7.5)
            self.set_text_color(*FRACO)
            self.cell(120, 5, "Apoio à leitura. Confira no original antes de decidir.")
            self.cell(0, 5, f"{self.page_no()} de {{nb}}", align="R")

    p = Folha()
    p.add_font("inter", "", FONTES / "Inter-normal.ttf")
    p.add_font("inter", "B", FONTES / "Inter-forte.ttf")
    p.set_margins(18, 24, 18)
    p.set_auto_page_break(True, 20)
    p.set_title("Relatório da licitação")
    p.set_creator("Papero Licita")

    def t(texto, tam=9.5, cor=TINTA, forte=False, alt=None, recuo=0.0, antes=0.0, n=0):
        # caractere que a fonte não tem sairia como quadrado
        texto = "".join(c if ord(c) in p.fonts["inter"].cmap else " " for c in " ".join(str(texto).split()))
        if n and len(texto) > n:
            texto = texto[:n].rstrip() + "…"
        if antes:
            p.ln(antes)
        p.set_font("inter", "B" if forte else "", tam)
        p.set_text_color(*cor)
        p.set_x(18 + recuo)
        p.multi_cell(174 - recuo, alt or tam * 0.5, texto, align="L", new_x="LMARGIN", new_y="NEXT")

    def cabe(mm):
        if p.get_y() + mm > p.h - 20:
            p.add_page()

    def secao(titulo, sub=""):
        cabe(58)
        p.ln(7)
        t(titulo, 14, forte=True)
        if sub:
            t(sub, 8.5, FRACO, antes=0.8)
        p.ln(2)

    def alto(*fs, n=420):  # altura aproximada dos trechos, para não partir um item entre páginas
        return sum(5 * (min(len(f["trecho"]), n) // 90 + 1) + 6 for f in fs if f)

    def fonte(f, recuo=0.0, n=420):
        t(f["trecho"], recuo=recuo, n=n)
        t(_onde(f), 7.8, VERDE, recuo=recuo, antes=0.4)

    def risco():
        p.ln(2)
        p.set_draw_color(*LINHA)
        p.line(18, p.get_y(), 192, p.get_y())
        p.ln(2.4)

    p.add_page()
    p.image(LOGO, 18, 16, h=11)
    p.set_y(36)
    c, fatos = rel.get("contratacao") or {}, rel.get("fatos") or {}
    objeto = re.sub(r"^\[[^\]]*\]\s*-\s*", "", c.get("objeto") or "") or "Relatório da licitação"
    t(objeto, 15, forte=True, n=300)
    if linha := ", ".join(filter(None, (c.get("orgao"), c.get("local"), c.get("numero") and f"nº {c['numero']}"))):
        t(linha, 9.5, FRACO, antes=1)

    # o quadro de fatos
    quadro = []
    if "sessao" in fatos:
        quadro.append(("Sessão pública", _dito(fatos["sessao"]["valor"]), fatos["sessao"]))
    elif c.get("encerramento"):
        quadro.append(("Propostas até", _data(c["encerramento"]), None))
    if "valor_total" in fatos:
        quadro.append(("Valor estimado", _dito(fatos["valor_total"]["valor"]), fatos["valor_total"]))
    elif c.get("valor"):
        quadro.append(("Valor estimado (PNCP)", _dito(float(c["valor"])), None))
    quadro += [(fatos[k]["nome"], _dito(fatos[k]["valor"]), fatos[k]) for k in
               ("prazo_entrega", "prazo_pagamento", "validade_proposta", "vigencia_contrato") if k in fatos]  # fmt: skip
    p.ln(5)
    for i in range(0, len(quadro), 3):
        y = p.get_y()
        for j, (nome, v, f) in enumerate(quadro[i : i + 3]):
            x = 18 + j * 58.5
            p.set_fill_color(*FUNDO)
            p.rect(x, y, 57, 18, "F")
            for dy, tam, cor, estilo, s in (
                (2.2, 7.8, FRACO, "", nome),
                (7, 10.5, TINTA, "B", v),
                (12.4, 7.2, FRACO, "", (f"página {f['fonte']['pagina']}" if f["fonte"].get("pagina") else f["fonte"]["local"]) + (", há outros valores" if f["outros"] else "") if f else ""),
            ):  # fmt: skip
                p.set_xy(x + 3, y + dy)
                p.set_font("inter", estilo, tam)
                p.set_text_color(*cor)
                while p.get_string_width(s) > 51 and len(s) > 4:
                    s = s[:-2].rstrip() + "…"
                p.cell(51, 4, s)
        p.set_y(y + 19.5)

    tipos: dict[str, dict] = {}
    for e in sorted(rel["exigencias"], key=lambda e: list(TIPOS).index(e["tipo"])):
        d = tipos.setdefault(e["tipo"], {"nome": _nome(e["nome"]), "grupo": e["grupo"], "ex": [], "rv": []})
        d["ex" if e["situacao"] == "exigido" else "rv"].append(e)
    exigidos = {k: d for k, d in tipos.items() if d["ex"]}

    sep = f"{sum(k in marcas for k in exigidos)} de {len(exigidos)} já separados. " if marcas else ""
    secao("Documentos exigidos", f"{sep}{_pl(len(exigidos), 'documento', 'documentos')}, com o primeiro trecho em que aparece.")
    if not exigidos:
        t("Nenhum documento foi identificado. Leia o edital.")
    for g in [*GRUPOS, *sorted({d["grupo"] for d in exigidos.values()} - GRUPOS.keys())]:
        do_grupo = {k: d for k, d in exigidos.items() if d["grupo"] == g}
        if not do_grupo:
            continue
        cabe(40)
        t(GRUPOS.get(g, g), 10.5, VERDE, True, antes=2)
        p.ln(1.5)
        for k, d in do_grupo.items():
            cabe(12 + alto(d["ex"][0]["fonte"]))
            y = p.get_y()
            p.set_draw_color(*FRACO)
            p.rect(18, y + 0.4, 3.6, 3.6)
            if k in marcas:
                p.set_draw_color(*VERDE)
                p.set_line_width(0.6)
                p.polyline([(18.7, y + 2.2), (19.6, y + 3.2), (21.1, y + 1.2)])
                p.set_line_width(0.2)
            t(d["nome"], 9.8, forte=True, recuo=6)
            fonte(d["ex"][0]["fonte"], 6)
            if len(d["ex"]) > 1:
                outros = dict.fromkeys(_onde(e["fonte"]).split(", ", 1)[1] for e in d["ex"][1:])
                t("Também em: " + "; ".join(list(outros)[:8]) + ("…" if len(outros) > 8 else ""), 7.8, FRACO, recuo=6, antes=0.4)
            p.ln(3)

    com = [(r, [m for m in r["mudancas"] if m["afeta"]]) for r in rel["retificacoes"]]
    secao("O que mudou entre versões")
    if not com:
        t("O pacote só tem uma versão de cada documento.")
    for r, ms in com:
        t(f"{_arquivo(r['antes'])} → {_arquivo(r['depois'])}", 10, forte=True)
        t(f"{_pl(len(r['mudancas']), 'trecho mudou', 'trechos mudaram')}; {len(ms)} com efeito provável. Confira qual versão é a mais nova.", 8.5, FRACO)
        p.ln(2)
        for m in sorted(ms, key=lambda m: -max(2 * a.startswith("habilitacao:") + a.startswith("fato:") for a in m["afeta"])):
            cabe(14 + alto(m["antes"], m["depois"]))
            t(_efeito(m), 9.8, forte=True)
            for k, rot, cor in (("antes", "Antes", VERMELHO), ("depois", "Depois", VERDE)):
                if m[k]:
                    t(rot, 8, cor, True, antes=0.6)
                    fonte(m[k])
                else:
                    t("Não existia antes." if k == "antes" else "Foi retirado.", 8.5, FRACO, antes=0.6)
            risco()

    secao("Valores que não batem", "Pode ser divergência ou itens com condições próprias.")
    cs = sorted(rel["contradicoes"], key=lambda c: (bool(c.get("provavel_ruido")), c["nivel"] != "principal"))
    if not cs:
        t("Nenhuma divergência nos valores e prazos verificados.")
    for x in cs:
        cabe(28)
        notas = [n for n, sim in (("a conferir", x["nivel"] != "principal"), ("a revisão por IA acha que não procede", x.get("provavel_ruido")), ("deve ser arredondamento", x["gravidade"] == "baixa")) if sim]  # fmt: skip
        t(x["nome"] + (f" ({'; '.join(notas)})" if notas else ""), 9.8, forte=True)
        if x["pncp"] is not None:
            t("No PNCP: " + _dito(x["pncp"]))
        for v in x["valores"]:
            t(_dito(v["valor"]), forte=True, antes=0.8)
            fonte(v["fontes"][0], n=260)
        risco()

    talvez = {k: d for k, d in tipos.items() if not d["ex"]}
    secao("Talvez exigidos", "O programa não teve certeza. Leia estes trechos.")
    if not talvez:
        t("Nenhum.")
    for d in talvez.values():
        cabe(12 + alto(d["rv"][0]["fonte"]))
        t(d["nome"], 9.8, forte=True)
        t(d["rv"][0]["motivo"], 8.5, FRACO)
        fonte(d["rv"][0]["fonte"])
        p.ln(3)
    if rel["nao_encontrados"]:
        t("Não encontrados no edital, o que não quer dizer que não sejam exigidos: " + "; ".join(x["nome"] for x in rel["nao_encontrados"]) + ".", 8.5, FRACO, antes=1)  # fmt: skip

    secao("Ler no original", "O que não foi lido com segurança ou não teve classificação.")
    por: dict[tuple, list] = {}
    for x in rel["nao_lido_com_seguranca"]:
        por.setdefault((x["documento"], x["motivo"]), []).append(x["pagina"])
    linhas = [
        f"{_arquivo(d)}" + (f", página {', '.join(str(n) for n in ps if n)}" if any(ps) else "") + f": {MOTIVOS.get(m, m)}"
        for (d, m), ps in por.items()
    ]
    linhas += [f"Anexo {a['anexo']} ({a['titulo']}) é citado e não está no pacote: {_onde(a['citado_em'])}" for a in rel["anexos_nao_encontrados"]]  # fmt: skip
    linhas += [f"Campo em branco “{x['campo'][:80]}”: {_onde(x['fonte'])}" for x in rel["campos_em_branco"]]
    for s in linhas or ["Todas as páginas foram lidas com segurança."]:
        t(s)
        p.ln(1)
    if soltas := rel["cobertura"]["sem_destino"]:
        t("Outras obrigações, sem tema definido", 9.8, forte=True, antes=2)
        p.ln(1)
        for x in soltas:
            cabe(alto(x, n=220))
            fonte(x, n=220)
            p.ln(1.6)
    t(rel["aviso"], 8.5, FRACO, antes=6)
    return bytes(p.output())
