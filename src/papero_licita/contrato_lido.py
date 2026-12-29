"""Lê o contrato assinado e mostra onde ele trata do que a empresa precisa acompanhar.

Mostra o trecho e a página. Só afirma um dado curto (índice de reajuste, percentual da garantia, prazo de
pagamento) quando todos os trechos do assunto dizem o mesmo; se divergem, a pessoa lê."""

from __future__ import annotations

import re
from datetime import date

from .modelo import Clausula, Documento, dobrar

TEMAS = {k: (g, nome, re.compile(p), re.compile(m)) for k, (g, nome, p, m) in {
    "vigencia": ("Prazo", "Vigência e prorrogação", r"\bvigencia\b[^.;]{0,160}(contrat|meses|dias|ano|prorrog|inici|ate)|prazo (de|da) (vigencia|execucao)|prorrog(ad[oa]|acao|avel)", r"\d+ ?(\([^)]+\) ?)?(meses|dias|anos?)|prorrog"),
    "reajuste": ("Dinheiro", "Reajuste e repactuação", r"\b(ir)?reajust(e|es|ad\w+|ament\w+|ave\w+)\b|repactua\w+|data[- ]base", r"\bipca|\binpc|\bigp|\bincc|\bicti|indice|data do orcamento|orcamento estimado|um ano|12 \(doze\)|convencao"),
    "pagamento": ("Dinheiro", "Pagamento", r"pagamentos?[^.;]{0,120}(sera|serao|dias|prazo|mediante|devera)|prazo (de|para) (o )?pagamento", r"\d+ ?(\([^)]+\) ?)?dias"),
    "atraso": ("Dinheiro", "Se o órgão atrasar o pagamento", r"(atraso|mora)[^.;]{0,120}(pagamento|contratante|administracao)[^.;]{0,200}(corre|juros|atualiz|indice|encargos)|(atualizacao|correcao) (monetaria|financeira)[^.;]{0,160}(atraso|pagamento)|atraso superior a 2", r"%|indice|\bipca|juros|2 \(dois\) meses"),
    "garantia": ("Dinheiro", "Garantia do contrato", r"garantia (de|da) execucao|garantia contratual|garantia (do contrato|da contratacao)|seguro-garantia|(nao havera|dispensad\w+|sem) (a )?(exigencia de )?garantia", r"%|por cento|nao (havera|sera)|dispens"),
    "aditivo": ("Prazo", "Acréscimos e supressões", r"(acrescimos?|supress(ao|oes))[^.;]{0,160}(%|por cento|limite|quantitativ)", r"25|vinte e cinco|%"),
    "multa": ("Risco", "Multas", r"\bmultas?\b[^.;]{0,160}(%|por cento)", r"%|dia de atraso"),
    "extincao": ("Risco", "Quando o contrato pode acabar antes", r"(extincao|rescisao|extinto|rescindid\w+)[^.;]{0,160}(contrat|podera|motiv|sera|hipotes)", r"podera|sera|dias"),
    "recebimento": ("Execução", "Recebimento e medição", r"recebimento (provisorio|definitivo)|recebid[oa]s? (provisoria|definitiva)|medic(ao|oes)", r"\d+ ?(\([^)]+\) ?)?dias"),
    "fiscal": ("Execução", "Quem fiscaliza", r"(fiscal|gestor)(es)? (d[oe] |tecnico |administrativo )?contrato|fiscalizacao[^.;]{0,80}(sera|exercida|servidor)", r"servidor|matricula|designad"),
    "documentos": ("Execução", "O que manter em dia", r"(manter|manutencao)[^.;]{0,120}(habilitacao|regularidade)|(regularidade fiscal|certidoes?)[^.;]{0,160}(pagamento|vigencia|durante)", r"manter|pagamento"),
    "subcontratar": ("Execução", "Subcontratação", r"subcontrat\w+", r"vedad|permit|admit|nao (sera|e)"),
}.items()}  # fmt: skip
INDICES = {"IPCA-E": r"\bipca-?e\b", "IPCA": r"\bipca\b(?!-?e\b)", "INPC": r"\binpc\b", "IGP-M": r"\bigp-?m\b", "IGP-DI": r"\bigp-?di\b", "INCC-DI": r"\bincc ?[-/]? ?di\b", "INCC-M": r"\bincc ?[-/]? ?m\b", "INCC": r"\bincc\b(?! ?[-/]? ?(?:di|m)\b)", "ICTI": r"\bicti\b", "SINAPI": r"\bsinapi\b"}  # fmt: skip
_INDICE = {k: re.compile(p) for k, p in INDICES.items()}
_PCT = re.compile(r"(\d{1,2}(?:,\d+)?) ?%")
_PAGA = re.compile(r"pagamentos?[^.;]{0,110}?(?:efetuad|realizad|feit|prazo)[^.;]{0,90}?(?:em ate|no prazo|ate o?|maximo de|sera de|prazo de)[^.;\d]{0,30}(\d{1,3}) ?(?:\([^)]+\) ?)?dias?( uteis| corridos)?")
_BASE = re.compile(r"(?:orcamento(?: estimado| estimativo| de referencia)?|data-? ?base)[^.;\d]{0,60}(\d{1,2})o?(?:[/.](\d{1,2})[/.]| de ([a-z]{4,9}) de )(\d{4})")
_MES = ("janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
# trecho melhor para mostrar primeiro, e o que costuma ser só título ou caso particular
SOBE = {"vigencia": r"(vigencia|prazo)[^.;]{0,80}(e|sera|tera|de)[^.;]{0,30}\d+ ?(\([^)]+\) ?)?(meses|dias|anos?)", "reajuste": r"orcamento|fixos e irreajustaveis|\bipca|\binpc|\bigp|\bincc|\bicti", "pagamento": _PAGA.pattern, "garantia": r"\d ?%|nao havera"}  # fmt: skip
_SOBE = {k: re.compile(p) for k, p in SOBE.items()}
_DESCE = re.compile(r"subsequentes|automaticamente prorrogad|encontram-se|definid[oa]s? no termo|reposicao|vantajosidade|salarios?\b|decimo terceiro|empregados alocados|facultada a defesa")


def _nota(k: str, c: Clausula, t: str, m: re.Match, melhor: re.Pattern, assinado: bool) -> float:
    n = 3.0 * bool(melhor.search(t)) + 2.0 * (m.start() < 80) + 1.0 * (60 <= len(t) <= 900) + 3.0 * bool(k in _SOBE and _SOBE[k].search(t))
    n += 1.0 * bool(re.search(r"\b(sera|serao|devera|podera|fica|vedad|nao)\b", t)) + 3.0 * assinado - 2.0 * bool(_DESCE.search(t))
    n -= 6.0 * (len(t) < 110 and (c.texto.isupper() or bool(re.match(r"[\d. ]*clausula|[\d. ]+[a-z ]+$", t))))  # título
    return n - 3.0 * (len(t) < 40) - 2.0 * (not c.confiavel) - 3.0 * bool(re.search(r"\.{5}|…{2}|_{4}", t)) - 1.0 * (len(t) > 1800)


def _dado(k: str, trechos: list[str]) -> str:
    if k == "reajuste":
        falas = [t for t in trechos if re.search(r"reajust|repactu", t) and not re.search(r"atraso|moratori", t)]
        v = {n for t in falas for n, p in _INDICE.items() if p.search(t)}
        return v.pop() if len(v) == 1 else ""
    if k == "garantia":
        if any(re.search(r"\[ ?ou\b|\[ou:|percentual de x ?%", t) for t in trechos):
            return ""  # modelo com as duas opções, sem escolha
        if any(re.search(r"nao (havera|sera exigid[ao]|se exig\w+|sera necessaria)( a)?( (exigencia|prestacao|apresentacao) d[ea])*( prestacao de)? garantia (contratual|da contratacao|d[ea] execucao|do contrato)", t) for t in trechos):
            return "" if any(re.search(r"garantia[^.;]{0,120}\d ?%", t) for t in trechos) else "não exigida"
        v = {m[1] for t in trechos for m in _PCT.finditer(t) if re.search(r"garantia (de execucao|contratual|da contratacao|do contrato|de)[^;]{0,220}$", t[: m.start()]) and "multa" not in t[: m.end()]}
        return v.pop() + "%" if len(v) == 1 else ""
    if k == "pagamento":
        v = {(int(m[1]), m[2] or "") for t in trechos if not re.search(r"garantia|reposicao|nao realize|suspens|decimo terceiro|salario", t) for m in _PAGA.finditer(t)}
        if len(v) == 1:
            n, q = v.pop()
            return f"{n} dias{q.replace('uteis', 'úteis')}"
    return ""


def data_base(trechos: list[str]) -> str:
    """A data do orçamento, de onde a lei conta o ano do reajuste. Vazio se não há ou se há mais de uma."""
    v = set()
    for t in trechos:
        if not re.search(r"reajust|irreajust|repactu|interregno", t):
            continue
        for m in _BASE.finditer(t):
            try:
                v.add(date(int(m[4]), int(m[2]) if m[2] else _MES.index(m[3]) + 1, int(m[1])))
            except ValueError:
                return ""
    return v.pop().isoformat() if len(v) == 1 else ""


def ler(docs: list[Documento]) -> list[dict]:
    achados: dict[str, list] = {}
    for d in docs:
        if d.igual_a or d.erro:
            continue
        assinado = bool(re.search(r"contrat", dobrar(d.nome)) or re.search(r"contratante[^$]{0,600}contratad", dobrar(" ".join(c.texto for c in d.clausulas[:25]))))
        for c in d.clausulas:
            t = dobrar(c.texto)
            if len(t) < 25:
                continue
            for k, (_, _, p, melhor) in TEMAS.items():
                if m := p.search(t):
                    achados.setdefault(k, []).append((_nota(k, c, t, m, melhor, assinado), t, c, assinado))
    out = []
    for k, (g, nome, _, _) in TEMAS.items():
        vistos: dict[str, Clausula] = {}
        for _, t, c, _ in sorted(achados.get(k, []), key=lambda x: -x[0]):
            vistos.setdefault(t[:120], c)
        if vistos:
            fs = list(vistos.values())[:3]
            # o dado curto sai só do contrato: edital e proposta anexos podem dizer outra coisa
            certos = [t for _, t, c, a in achados[k] if a and c.confiavel]
            x = {"data_base": data_base(certos)} if k == "reajuste" else {}
            out.append({"assunto": k, "grupo": g, "nome": nome, "dado": _dado(k, certos), **x, "fontes": [c.citar() for c in fs], "total": len(vistos)})
    return out


def montar(docs: list[Documento], meta: dict | None = None) -> dict:
    """O mesmo formato do relatório do edital, com só o que faz sentido num contrato assinado."""
    ruins = [{"documento": d.nome, "pagina": p or None, "motivo": m} for d in docs for p, m in sorted(d.inseguras.items())]
    ruins += [{"documento": d.nome, "pagina": None, "motivo": d.erro} for d in docs if d.erro]
    return {
        "contrato": True, "aviso": "Este resumo mostra onde o contrato trata de cada assunto. Leia o trecho antes de decidir. Aditivo que não foi publicado no PNCP não aparece aqui.",
        "contratacao": meta or {}, "fatos": {}, "regras": ler(docs), "nao_lido_com_seguranca": ruins,
        "documentos": [{"nome": d.nome, "tipo": d.tipo, "paginas": d.paginas, "clausulas": len(d.clausulas), "erro": d.erro, "igual_a": d.igual_a, "versao_antiga": False} for d in docs],
        "contradicoes": [], "anexos_nao_encontrados": [], "campos_em_branco": [], "retificacoes": [], "exigencias": [], "nao_encontrados": [], "dispensas": [],
        "cobertura": {"clausulas_com_obrigacao": 0, "sem_destino": [], "proporcao": 1},
    }  # fmt: skip
