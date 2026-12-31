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
    "impugnar": ("antes", "Impugnação e esclarecimentos", r"(impugna\w+|pedidos? de esclarecimento|solicitar esclarecimento)[^;]{0,200}(dias?|prazo|ate as|ate o|ate \d)|(dias?|prazo|ate o)[^;]{0,120}(impugna\w+|pedidos? de esclarecimento|esclarecimentos? (sobre|acerca|quanto|relativ\w+|referentes?) (a|ao|d?o)? ?(este |presente )?(edital|instrumento|aviso))|qualquer (cidadao|pessoa|licitante|interessad)[^;]{0,200}esclareciment"),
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
    "impugnar": r"anterior|antes d", "pagamento": r"\d+\W{0,4}o? ?(\([a-z]+\) )?dias?\b|a vista", "comissao": r"%|por cento",
    "retirada": r"dias|prazo", "modo": r"aberto|fechado", "garantia_contrato": r"%|por cento|nao (sera|havera)",
    "visita": r"facultativ|obrigatori|agend|dias?\b", "me_epp": r"exclusiv", "criterio": r"menor preco|maior|tecnica|pontu",
    "recurso": r"dias|minutos|horas", "premio": r"r\$", "reajuste": r"\bindices?\b|\bipca|\bigp|\binpc|irreajust|nao (havera|sera|cabera|cabe) (\w+ )?reajust", "subcontratar": r"vedad|permitid|admitid|nao (sera|e|se) |podera subcontrat", "amostra": r"nao (havera|sera|se)|dias|horas|classificad", "multa": r"atraso|%",
}.items()}  # fmt: skip
DE_OUTRA = {"leilao": re.compile(r"\bleil(ao|oes|oeir\w+)\b"), "concurso": re.compile(r"\bconcurso\b")}
FONTES = ("edital", "termo_referencia", "aviso", "outro", "minuta_contrato")
MANDA = re.compile(r"\b(sera|serao|devera|deverao|podera|poderao|deve|devem|pode|podem|fica|ficam|vedad|permitid|admitid|nao)\b")  # fmt: skip


# trecho que cita o assunto para falar de outra coisa
DESVIA = {k: re.compile(p) for k, p in {
    "pagamento": r"nao pagamento|pagamento (integral )?d[ao]s? multa|\bmultas?\b|protesto|divida ativa|inadimpl|sancao|sancoes",
    "reajuste": r"renuncia|preclu|decad|(atraso ou|nao) (a )?(nao )?divulga|afericoes finais", "criterio": r"\bcaso (seja|o criterio|adotad|o julgamento)|quando adotad", "modo": r"\bcaso (seja|sera|o)\b|quando adotad|\bempate\b", "impugnar": r"\brespostas?\b|nao (serao|sera) conhecid|^(?!.*\bdias?\b).*nao (serao|sera) aceit|feita pel[ao] contratante|avariad|nao suspende|decidi", "inexequivel": r"engenharia", "me_epp": r"nao (for |seja |e |sao |sera )?exclusiv|inabilita|assinalacao", "amostra": r"homologa|aprovad[ao]|devolv|recolh|descartad|falsific|deterior|deixar de|durante a realizacao|termo de referencia\S* exija|em desacordo", "subcontratar": r"^\W*[\d.]*\W*nao subcontratar|salvo[^.;]{0,40}(expressa|autoriza|permiti)|anuencia|sancao|sancoes|rescis|extincao",
}.items()}  # fmt: skip
# a frase que define a regra, e não a que trata de um detalhe dela
DEFINE = {k: re.compile(p) for k, p in {
    "pagamento": r"pagamentos? (sera|serao|devera|dar-se-a|ocorrera|em ate)[^.;]{0,200}\d+[^.;]{0,30}\bdias?\b|prazo (de|para) (o )?pagamento[^.;]{0,60}\d+[^.;]{0,30}\bdias?\b",
    "reajuste": r"reajust(ad|e)\w*[^;]{0,260}(\bindice|\bipca|\bigp|\binpc|\bincc)|irreajustave|nao (havera|sera|cabera) (\w+ )?reajust",
    "subcontratar": r"(vedad[oa]|permitid[oa]|admitid[oa]|nao (sera|e) (admit|permit)\w+|podera)[^.;]{0,50}subcontrat",
    "modo": r"modo de disputa[^.;]{0,40}(aberto|fechado)", "impugnar": r"impugna[^;]{0,220}(dias?|horas?) (uteis )?(antes|anterior|que antece)|(dias?|horas?) (uteis )?(antes|anterior)[^;]{0,120}impugna",
    "criterio": r"criterio de julgamento[^.;]{0,60}(menor|maior|tecnica|melhor)|(tipo|julgamento)[^.;]{0,20}menor preco",
    "me_epp": r"exclusiv\w+[^.;]{0,40}(microempres|pequeno porte|\bme\b|\bepp\b)|(microempres|pequeno porte)[^.;]{0,60}exclusiv",
    "visita": r"facultativ|obrigatori|(sera|e) exigid|optar", "amostra": r"(devera|sera|serao)[^.;]{0,80}(apresent|entreg|envi|convocad|exigid)|nao (havera|sera)",
}.items()}  # fmt: skip
# o título da seção em que o edital trata do assunto
SECAO = {k: re.compile(p) for k, p in {
    "pagamento": r"pagamento", "reajuste": r"reajust", "subcontratar": r"subcontrat", "amostra": r"amostra|prova de conceito",
    "visita": r"visita|vistoria", "garantia_proposta": r"garantia d[ae] proposta", "garantia_contrato": r"garantia (de execucao|contratual|da contratacao|da execucao|do contrato)",
    "recurso": r"recurso", "impugnar": r"impugna|esclarecimento", "consorcio": r"consorcio", "me_epp": r"microempres|\bme\b|pequeno porte",
    "nao_pode": r"participa|vedac", "pode": r"participa", "criterio": r"julgamento|criterio|preambulo",
}.items()}  # fmt: skip
# "Não haverá exigência de amostra": o assunto aparece para dizer que não se aplica
EXIGIVEL = ("amostra", "visita", "garantia_proposta", "garantia_contrato")
NEGA = re.compile(
    r"\bnao (havera|sera|serao|ha|e|sao|se) ?(a |o )?(\w+ ){0,2}?(exig\w+|necessari\w+|necessidade|solicitad\w+|previs\w+|cobrad\w+|requerid\w+|aplica\w*|obrigatori\w+|preve\w*)"
    r"|\bnao (exig|preve|requer)\w*|\b(fica|esta|e|sera) dispensad|\bdispensa(-se)? (a|o)\b|\bsem (a )?(exigencia|necessidade)|\bnao (havera|cabera) (\w+ ){0,2}(amostra|visita|vistoria|garantia|prova)"
)
# quem pede de fato a coisa, em qualquer outro ponto do edital
PEDE = re.compile(r"\b(devera|deverao|deve|devem|sera exigid|serao exigid|exigir-se|sera convocad|sera solicitad|obrigatori|apresentara|prestara|sera de \d|podera (ser )?(exig|solicit))")
RESSALVA = re.compile(r"entretanto|contudo|porem|todavia|no entanto|salvo|exceto|ressalvad|excet[ou]|caso (necessario|haja|a administracao)|podera (ser )?(solicit|exig)|(lote|item|itens|grupo)s? (n\S{0,2} ?)?\d")
DO_PRODUTO = re.compile(r"garantia (contratual )?(do|dos|de) (objeto|produto|equipament|material|bem|bens|servico)|fabricante|garantia legal|8\.?078|defesa do consumidor|assistencia tecnica|manutencao corretiva")


# frases fixas dos modelos de edital, que aparecem mesmo quando a compra não pede amostra
SO_MODELO = re.compile(
    r"(deixar de|nao) (apresentar|entregar|enviar)[^.;]{0,20} amostra|amostra[^.;]{0,20}(falsific|deteriorad)|(caso|quando|se) o (termo de referencia|projeto basico|edital|instrumento)[^.;]{0,60}exi(ja|gir)[^;]{0,60}(amostra|prova de conceito)"
    r"|avaliacao das amostras, cuja presenca|nao haver entrega d[ae]s?\W?s?\W* amostra|amostra\S* apresentada\S* pelo primeiro classificado|apresentar proposta ou amostra"
)


def _negado(k: str, clausulas: list[str]) -> bool:
    """O edital diz que não exige, e nenhum outro trecho exige. Na dúvida, não é negado."""
    if k not in EXIGIVEL:
        return False
    if k == "garantia_contrato":
        clausulas = [t for t in clausulas if not DO_PRODUTO.search(t)]
    nega = [t for t in clausulas if len(t) < 400 and NEGA.search(t)]
    if any(RESSALVA.search(t) for t in nega):
        return False
    return bool(nega) and not any(PEDE.search(t) for t in clausulas if t not in nega)


def _nota(k: str, c: Clausula, t: str, m: re.Match, d: Documento) -> float:
    n = 4.0 - FONTES.index(d.tipo)
    n += 2.0 * bool(k in MELHOR and MELHOR[k].search(t))
    n += 1.5 * bool(MANDA.search(t)) + 1.5 * bool(re.search(r"\d", t[c.texto[:12].count(".") * 3 :]))
    n += 2.0 * (m.start() < 90) + 1.0 * (60 <= len(t) <= 700)
    n += 3.0 * bool(k in DEFINE and DEFINE[k].search(t))
    n += 1.5 * bool(k in SECAO and SECAO[k].search(dobrar(c.secao)))
    n -= 4.0 * bool(k in DESVIA and DESVIA[k].search(t)) + 2.0 * (k == "garantia_contrato" and bool(DO_PRODUTO.search(t)))
    n += 2.0 * bool(k in EXIGIVEL and len(t) < 400 and NEGA.search(t))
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
        textos = [dobrar(c.texto) for _, c in achados.get(k, [])]
        for _, c in sorted(achados.get(k, []), key=lambda x: -x[0]):
            vistos.setdefault(dobrar(c.texto)[:120], c)
        if k in DESVIA:  # havendo trecho do assunto, os que só o citam ficam de fora
            vistos = {t: c for t, c in vistos.items() if not DESVIA[k].search(dobrar(c.texto))} or vistos
        if k == "amostra" and not any(REGRAS[k][2].search(SO_MODELO.sub(" ", t)) for t in textos):
            continue
        if k == "garantia_contrato" and all(DO_PRODUTO.search(t) and not re.search(r"seguro-garantia|caucao|garantia de execucao", t) for t in textos):
            continue
        if vistos:
            fs = list(vistos.values())[:3]
            out.append({"assunto": k, "grupo": G[g], "nome": nome, "fontes": [c.citar() for c in fs], "total": len(vistos),
                        **({"nega": True} if _negado(k, textos) else {})})  # fmt: skip
    return out
