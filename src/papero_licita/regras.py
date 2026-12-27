"""Regras da disputa: onde o edital trata de cada assunto que muda a decisão de participar. Serve a
qualquer modalidade, também às que não têm lista de habilitação, como leilão e concurso. Só mostra o
trecho; não conclui nada."""

from __future__ import annotations

import re

from .modelo import Clausula, Documento, dobrar

G = {"quem": "Quem pode disputar", "como": "Como é a disputa", "antes": "Antes da sessão",
     "depois": "Se ganhar", "leilao": "Leilão", "concurso": "Concurso"}  # fmt: skip
REGRAS = {k: (g, nome, re.compile(p)) for k, (g, nome, p) in {
    "pode": ("quem", "Quem pode participar", r"(?<!nao )poder(a|ao) (participar (?!da sessao)|concorrer|se inscrever|inscrever-se)|(aberta|permitida) (a participacao )?(a|as|aos) (todos|pessoas|interessad)|(?<!nao )podem (participar|concorrer|se inscrever)"),
    "nao_pode": ("quem", "Quem não pode participar", r"nao poder(a|ao) (disputar|participar|concorrer)|nao podem (participar|concorrer)|vedad[ao] a participacao|(fica|ficam|estao|estarao|serao)( ainda)? impedid[oa]s? de"),
    "me_epp": ("quem", "Preferência ou exclusividade para ME e EPP", r"(exclusiv\w+|reservad\w+|cota)[^.;]{0,90}(microempres|pequeno porte|\bme\b|\bepp\b)|participacao exclusiva|empate ficto|(microempres|pequeno porte)[^.;]{0,120}(preferencia|desempate)"),
    "consorcio": ("quem", "Consórcio", r"consorci(o|os|ad\w+)\b[^.;]{0,120}(permit|vedad|admit|poder|nao ser)|(permit|vedad|admit|nao poder)[^.;]{0,120}\bconsorcio"),
    "criterio": ("como", "Critério de julgamento", r"criterio de julgamento|(julgamento|tipo|criterio)[^.;]{0,40}(menor preco|maior lance|maior oferta|maior desconto|tecnica e preco|melhor tecnica|maior retorno)|criterios? de (avaliacao|selecao)[^.;]{0,60}(pontu|not|sera|serao)"),
    "modo": ("como", "Modo de disputa", r"modo de disputa|disputa (aberta|fechada)"),
    "inexequivel": ("como", "Preço inexequível", r"inexequi(vel|veis|bilidade)"),
    "impugnar": ("antes", "Impugnação e esclarecimentos", r"(impugna\w+|pedidos? de esclarecimento|solicitar esclarecimento)[^;]{0,200}(dias?|prazo|ate as|ate o)|(dias?|prazo|ate o)[^;]{0,120}(impugna\w+|esclarecimento)"),
    "visita": ("antes", "Visita ou vistoria", r"visita(cao)? tecnica|vistoria (previa|tecnica|ao|a[os]? local|d[oae]s? (local|bens|lotes))|(visita|vistoria)[^.;]{0,60}(facultativ|obrigatori|agendad)|visitacao"),
    "amostra": ("antes", "Amostra ou prova de conceito", r"(apresent|solicit|exig|entreg|envi|dever)[^.;]{0,80}\bamostras?\b(?! em desacordo)|\bamostras?\b[^.;]{0,60}(dever|sera|prazo)|prova de conceito"),
    "garantia_proposta": ("antes", "Garantia da proposta", r"(?<!perda da )garantia (de|da) proposta"),
    "recurso": ("como", "Recurso", r"intencao de (recorrer|interpor)|razoes (do|de|dos) recurso|recurso[^.;]{0,80}\d+ ?\([a-z]+\) (dias|horas|minutos)|prazo recursal"),
    "garantia_contrato": ("depois", "Garantia do contrato", r"garantia (de execucao|contratual|da contratacao|da execucao|do contrato)|seguro-garantia"),
    "subcontratar": ("depois", "Subcontratação", r"subcontrat\w+"),
    "reajuste": ("depois", "Reajuste", r"\breajust(e|es|ad\w+|ament\w+)\b"),
    "multa": ("depois", "Multas", r"multa[^.;]{0,120}(%|por cento)"),
    "pagamento": ("depois", "Pagamento", r"pagamentos? (sera|serao|devera|ocorrera|em favor|do valor|do bem|do lote|a vista)|prazo (de|para) (o )?pagamento"),
    "comissao": ("leilao", "Comissão do leiloeiro", r"(comissao|remuneracao|taxa)[^.;]{0,80}leiloeir|leiloeir[^.;]{0,120}(comissao|5 ?%|cinco por cento)"),
    "lance_minimo": ("leilao", "Lance mínimo", r"(lance|valor|preco|oferta) (inicial|minim[oa])|valor de avaliacao"),
    "retirada": ("leilao", "Retirada dos bens", r"retirada? (do|dos|da|das|de) (bem|bens|lote|lotes|veicul\w+|materia\w+)|(bens?|lotes?|veiculos?)[^.;]{0,60}(retirad[oa]s|ser retirad)"),
    "estado": ("leilao", "Estado dos bens", r"no estado (em que|de conservacao|fisico)|estado de conservacao"),
    "inscricao": ("concurso", "Inscrição", r"inscric(ao|oes) (sera|serao|devera|deverao|podera|poderao|estar|gratuit|e gratuit|sao gratuit|no periodo|online)|periodo de inscric|inscrever"),
    "premio": ("concurso", "Prêmio", r"premi(o|os|acao)[^.;]{0,80}(r\$|no valor|valor (total|bruto)|sera|serao|1º|primeiro)"),
}.items()}  # fmt: skip
# o que o trecho mais útil do assunto costuma trazer
MELHOR = {k: re.compile(p) for k, p in {
    "impugnar": r"anterior|antes d", "pagamento": r"\d+ ?(\([a-z]+\) )?dias|a vista", "comissao": r"%|por cento",
    "retirada": r"dias|prazo", "modo": r"aberto|fechado", "garantia_contrato": r"%|por cento|nao (sera|havera)",
    "visita": r"facultativ|obrigatori|agend|dias?\b", "me_epp": r"exclusiv", "criterio": r"menor preco|maior|tecnica|pontu",
    "recurso": r"dias|minutos|horas", "premio": r"r\$", "reajuste": r"indice|ipca|igp|12 \(|doze|nao ", "multa": r"atraso|%",
}.items()}  # fmt: skip
DE_OUTRA = {"leilao": re.compile(r"\bleil(ao|oes|oeir\w+)\b"), "concurso": re.compile(r"\bconcurso\b")}
FONTES = ("edital", "termo_referencia", "aviso", "outro", "minuta_contrato")
MANDA = re.compile(r"\b(sera|serao|devera|deverao|podera|poderao|deve|devem|pode|podem|fica|ficam|vedad|permitid|admitid|nao)\b")  # fmt: skip


def _nota(k: str, c: Clausula, t: str, m: re.Match, d: Documento) -> float:
    n = 4.0 - FONTES.index(d.tipo)
    n += 2.0 * bool(k in MELHOR and MELHOR[k].search(t))
    n += 1.5 * bool(MANDA.search(t)) + 1.5 * bool(re.search(r"\d", t[c.texto[:12].count(".") * 3 :]))
    n += 2.0 * (m.start() < 90) + 1.0 * (60 <= len(t) <= 700)
    n -= 3.0 * (len(t) < 35) + 2.0 * (not c.confiavel) + 3.0 * bool(re.search(r"\.{5}|…{2}", t))
    n -= 1.5 * bool(re.search(r"\blei n|nos termos d[ao] (lei|art)|art\. ?\d", t[: m.end()]))
    return n - 1.0 * (len(t) > 1500)


def achar(docs: list[Documento], modalidade: str = "") -> list[dict]:
    """De cada assunto, os três melhores trechos, com a fonte."""
    vivos = [d for d in docs if not d.igual_a and not d.erro and d.tipo in FONTES]
    abre = dobrar(modalidade + " " + " ".join(c.texto for d in vivos if d.tipo == "edital" for c in d.clausulas[:40]))
    vale = {g for g, p in DE_OUTRA.items() if (p.search(dobrar(modalidade)) if modalidade else len(p.findall(abre)) >= 2)}
    achados: dict[str, list] = {}
    for d in vivos:
        for c in d.clausulas:
            t = dobrar(c.texto)
            if len(t) < 25 or " | " in c.texto and len(t) > 600:
                continue
            for k, (g, _, p) in REGRAS.items():
                if g in DE_OUTRA and g not in vale:
                    continue
                if m := p.search(t):
                    achados.setdefault(k, []).append((_nota(k, c, t, m, d), c))
    out = []
    for k, (g, nome, _) in REGRAS.items():
        vistos: dict[str, Clausula] = {}
        for _, c in sorted(achados.get(k, []), key=lambda x: -x[0]):
            vistos.setdefault(dobrar(c.texto)[:120], c)
        if vistos:
            fs = list(vistos.values())[:3]
            out.append({"assunto": k, "grupo": G[g], "nome": nome, "fontes": [c.citar() for c in fs], "total": len(vistos)})  # fmt: skip
    return out
