"""As contas do painel da empresa: vigência com aditivos, reajuste, certidões e a agenda.

Tudo aqui é função pura, sem rede nem banco, para poder ser testado caso a caso. Regra geral: o que
não dá para afirmar vira "conferir", com o motivo, e o aviso usa sempre a data mais cedo.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from . import balanco
from .modelo import dobrar

PRORROGA = re.compile(r"prorrog|vigencia|prazo (do contrato|contratual|de execucao)|renova(cao|r)\b|dilacao")
REAJUSTA = re.compile(r"reajust|repactua|\bipca\b|\binpc\b|\bigp-?m\b")
REEQUILIBRA = re.compile(r"reequilibrio|revisao (?:dos? |de )?(?:preco|valor)")  # muda o preço por fato imprevisto; não é o reajuste anual
RESSALVA = re.compile(r"ressalv|sem prejuizo d[oe][^.;]{0,40}reajust")
RESCINDE = re.compile(r"rescis|extincao|distrato")
_DATAS = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
AVISAR_CONTRATO, AVISAR_PAPEL, AVISAR_REAJUSTE = 120, 30, 45  # dias de antecedência


def dia(v) -> date | None:
    """A data, ou None. Ano como 9999 ou 0202, que alguns órgãos publicam, não é data de contrato."""
    try:
        d = date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None
    return d if 1950 <= d.year <= 2150 else None


def br(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "sem data"


def encurtar(t: str, n: int = 140) -> str:
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(" ,.;") + "…"


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".translate(str.maketrans(",.", ".,"))


def br_pc(v: float) -> str:
    return f"{v:.1f}".replace(".", ",").removesuffix(",0") + "%"


def quanto(v: float, unidade: str) -> str:
    if unidade == "meses":
        return f"{v // 12:.0f} ano{'s' * (v >= 24)}" if v >= 12 and v % 12 == 0 else f"{v:.0f} {'mês' if v == 1 else 'meses'}"
    return f"{round(v, 2):,.2f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,")) + " " + unidade


def mais_anos(d: date, n: int) -> date:
    a = d.year + n
    return date(a, d.month, min(d.day, calendar.monthrange(a, d.month)[1]))


def _fim_no_texto(texto: str, novo: date, assinado: date | None) -> date | None:
    """A última data que o texto do termo cita, se parecer o fim da vigência e não bater com o campo."""
    ds = []
    for a, m, y in _DATAS.findall(texto):
        try:
            ds.append(date(int(y), int(m), int(a)))
        except ValueError:
            continue
    d = max(ds, default=None)
    perto = d and abs((d - novo).days)
    return d if d and 3 < perto <= 200 and d > (assinado or date.min) + timedelta(days=60) else None


def vigencia(contrato: dict, termos: list[dict] | None, ajustes: dict | None = None) -> dict:
    """Até quando o contrato vale, pelo contrato e pelos termos publicados.

    `termos` None quer dizer que ainda não foram consultados. Devolve `fim`, `alerta` (a data mais cedo
    entre as possíveis, usada nos avisos), `fonte`, `conferir` (motivos) e `rescindido`."""
    ajustes = ajustes or {}
    fim = base = dia(contrato.get("fim"))
    inicio = dia(contrato.get("inicio"))
    fonte, rescindido, pendente = "contrato no PNCP", None, None
    duvidas: list[tuple[str, date | None]] = []  # o motivo e a data que ele sugere
    prorrogou: list[dict] = []  # termos que prorrogam: quem assina sem ressalvar o reajuste pode perder o direito
    if not base:
        duvidas.append(("o PNCP não traz o fim da vigência", None))
    elif inicio and base < inicio:
        duvidas.append(("no PNCP, o fim da vigência vem antes do início", None))
    ordem = lambda t: (str(t.get("dataAssinatura") or t.get("dataPublicacaoPncp") or "")[:10], t.get("sequencialTermoContrato") or 0)
    for t in sorted(termos or [], key=ordem):
        nome = f"{t.get('tipoTermoContratoNome') or 'termo'} {t.get('numeroTermoContrato') or t.get('sequencialTermoContrato') or ''}".strip()
        texto = dobrar(" ".join(str(t.get(k) or "") for k in ("objetoTermoContrato", "informativoObservacao", "informacaoComplementar")))
        novo, assinado = dia(t.get("dataVigenciaFim")), dia(t.get("dataAssinatura"))
        if RESCINDE.search(dobrar(t.get("tipoTermoContratoNome") or "")):
            rescindido = novo or assinado or dia(t.get("dataPublicacaoPncp"))
            continue
        diz_prazo = bool(t.get("qualificacaoVigencia"))
        if assinado and (diz_prazo or novo and PRORROGA.search(texto)) and not (novo and base and novo < base):
            prorrogou.append({"nome": nome, "data": assinado.isoformat(), "ressalva": bool(RESSALVA.search(texto))})
        if novo and (fim is None or novo >= fim):
            if diz_prazo or PRORROGA.search(texto):
                # o órgão às vezes já atualiza o contrato: data igual também confirma, e encerra as dúvidas de termos anteriores
                fim, fonte, duvidas, pendente = novo, nome, [], None
                if d := _fim_no_texto(texto, novo, assinado):
                    duvidas.append((f"o {nome} tem {br(novo)} no campo da data, mas {br(d)} no texto", d))
            elif novo != fim:
                duvidas.append((f"o {nome} traz a data {br(novo)}, mas não diz que prorroga", novo))
        elif novo and diz_prazo:
            duvidas.append((f"o {nome} traz uma data anterior, {br(novo)}", novo))
        elif not novo and diz_prazo:
            duvidas.append((f"o {nome} muda o prazo, mas o PNCP não traz a nova data", None))
            pendente = assinado or fim
        elif not novo and fim and assinado and -30 <= (fim - assinado).days <= 90 and not t.get("qualificacaoAcrescimoSupressao") and "aditivo" in dobrar(nome):
            duvidas.append((f"o {nome} foi assinado perto do fim e não traz data: pode ser prorrogação", None))
            pendente = assinado or fim
    if a := dia(ajustes.get("fim")):
        fim, fonte, duvidas, pendente = a, "informado por você", [], None
        if rescindido and ajustes.get("vigente"):
            rescindido = None
    cedo = min([d for d in [fim, *(d for _, d in duvidas)] if d], default=None)
    return {"fim": fim, "alerta": cedo, "original": base, "fonte": fonte, "conferir": [m for m, _ in duvidas], "talvez": max([d for _, d in duvidas if d], default=None), "pendente": pendente, "rescindido": rescindido,
            "prorrogou": prorrogou, "termos_lidos": termos is not None}  # fmt: skip


def contar_de(base: date, ultimo: date | None) -> date:
    """O aniversário de onde a conta parte: a data-base, ou o do último reajuste publicado."""
    n = 0
    while ultimo and mais_anos(base, n + 1) - timedelta(days=120) <= ultimo:
        n += 1
    return mais_anos(base, n)


def valor_atual(contrato: dict, termos: list[dict] | None, ultimo: date | None, hoje: date) -> float | None:
    """O valor do contrato depois do último reajuste publicado, como o PNCP o traz no termo. O campo é livre: há órgão que
    põe nele só a diferença, ou a soma de vários anos. Só vale o que fica perto do valor do contrato; senão, None."""
    v, achado = contrato.get("valor") or 0, None
    for t in sorted(termos or [], key=lambda t: (str(t.get("dataAssinatura") or "")[:10], t.get("sequencialTermoContrato") or 0)):
        d, novo = dia(t.get("dataAssinatura")), t.get("valorGlobal") or 0
        if ultimo and d and ultimo <= d <= hoje and v > 0 and 0.7 * v <= novo <= 1.3 * v:
            achado = novo
    return achado if achado != v else None


def meses_do_valor(contrato: dict, termos: list[dict] | None) -> tuple[int, bool]:
    """Quantos meses o valor do contrato cobre, e se há dúvida. O órgão costuma trocar o fim da vigência a cada
    prorrogação sem somar o valor: em 36 meses de contrato, o valor pode ser só o dos 12 primeiros. Quem mostra é o primeiro
    termo que prorroga: se o valor por mês dele é parecido com o do primeiro período, o valor do contrato é o desse período.
    Sem valor no termo não dá para saber: vale o prazo todo, que nunca infla a conta, e a dúvida aparece."""
    a, b = dia(contrato.get("inicio")) or dia(contrato.get("assinatura")), dia(contrato.get("fim"))
    if not a or not b or b <= a:
        return 0, False
    meses = lambda x, y: (y - x).days / 30.4375
    todo, valor = max(1, round(meses(a, b))), contrato.get("valor") or 0
    for t in sorted(termos or [], key=lambda t: (str(t.get("dataAssinatura") or "")[:10], t.get("sequencialTermoContrato") or 0)):
        de, ate, assinado = dia(t.get("dataVigenciaInicio")), dia(t.get("dataVigenciaFim")), dia(t.get("dataAssinatura"))
        if not ate or not (t.get("qualificacaoVigencia") or PRORROGA.search(dobrar(str(t.get("objetoTermoContrato") or "")))):
            continue
        if ate > b + timedelta(days=5):  # o contrato ainda traz o fim anterior a este termo
            return todo, False
        corte = de if de and meses(a, de) >= 1 else None
        if not corte or meses(corte, ate) < 1:
            # sem o começo do período novo: só há dúvida se o termo veio bem depois do começo
            if todo > 12 and assinado and meses(a, assinado) >= 5:
                return todo, True
            continue
        novo = t.get("valorGlobal") or 0
        if valor > 0 and novo > 0 and 0.7 <= (novo / meses(corte, ate)) / (valor / meses(a, corte)) <= 1.5:
            return max(1, round(meses(a, corte))), False
        inteiro = valor > 0 and novo > 0 and 0.7 <= novo / valor <= 1.5  # o termo repete o valor do prazo todo
        return todo, todo > 12 and not inteiro
    return todo, False


def reajuste(contrato: dict, termos: list[dict] | None, v: dict, ajustes: dict | None, hoje: date) -> dict | None:
    """Os aniversários que pedem conferir reajuste. Só para contrato que passa de um ano.

    A lei conta o ano a partir do orçamento estimado, que o PNCP não informa. Por isso a data daqui é a
    da assinatura (ou a que a pessoa informou) e o aviso sai antes. `data` é o próximo aniversário, ou
    None se não há outro com ao menos um mês de contrato pela frente. `passado` é o último aniversário
    que já ficou para trás sem reajuste publicado. `de` é de onde a conta parte: a data-base, ou o
    aniversário do último reajuste publicado."""
    ajustes = ajustes or {}
    informado = dia(ajustes.get("reajuste"))
    base = informado or dia(contrato.get("assinatura")) or dia(contrato.get("inicio"))
    fim = v["fim"]
    folga = timedelta(days=30)
    if not base or not fim or v["rescindido"] or fim < mais_anos(base, 1) + folga:
        return None
    ultimo = reeq = None
    for t in termos or []:
        texto = dobrar(" ".join(str(t.get(k) or "") for k in ("objetoTermoContrato", "informativoObservacao")))
        d = dia(t.get("dataAssinatura"))
        if not d or d > hoje:
            continue
        # o PNCP marca reequilíbrio no mesmo campo do reajuste, mas um não substitui o outro
        if REAJUSTA.search(texto) or t.get("qualificacaoReajuste") and not REEQUILIBRA.search(texto):
            ultimo = max(ultimo or d, d)
        elif REEQUILIBRA.search(texto):
            reeq = max(reeq or d, d)
    n = 1
    while mais_anos(base, n) < hoje - timedelta(days=60):
        n += 1
    prox, passado = mais_anos(base, n), mais_anos(base, n - 1) if n > 1 else None
    tratado = lambda a: bool(ultimo) and ultimo >= a - timedelta(days=120)
    if prox <= hoje + timedelta(days=120) and tratado(prox):  # reajuste publicado perto deste aniversário
        prox, passado = mais_anos(base, n + 1), None
    if passado and tratado(passado):
        passado = None
    data = prox if prox + folga <= fim else None
    ano = data if data and data <= hoje else passado
    return {"data": data, "de": contar_de(base, ultimo), "ultimo": ultimo, "valor": valor_atual(contrato, termos, ultimo, hoje), "passado": passado, "reequilibrio": reeq if ano and reeq and reeq > mais_anos(ano, -1) else None, "base": "informada por você" if informado else "assinatura do contrato"}


def eh_contrato(c: dict) -> bool:
    """Empenho e nota de compra única não têm vigência a acompanhar."""
    return not dobrar(c.get("tipo") or "").startswith(("empenho", "nota"))


def situacao(contrato: dict, termos: list[dict] | None, ajustes: dict | None, hoje: date) -> dict:
    v = vigencia(contrato, termos, ajustes)
    if v["rescindido"] and v["rescindido"] <= hoje:
        estado = "rescindido"
    elif not v["fim"]:
        estado = "sem_data"
    elif v["fim"] < hoje:  # acabou, a não ser que um termo com data maior tenha prorrogado sem dizer
        estado = "incerto" if v["talvez"] and v["talvez"] >= hoje or v["pendente"] and (hoje - max(v["pendente"], v["fim"])).days <= 365 else "encerrado"
    elif (ini := dia(contrato.get("inicio"))) and ini > hoje:
        estado = "a_iniciar"
    else:
        estado = "vigente"
    r = reajuste(contrato, termos, v, ajustes, hoje) if estado in ("vigente", "a_iniciar") else None
    cobre, duvida = meses_do_valor(contrato, termos)
    return {**v, "cobre": cobre, "cobre_duvida": duvida, "estado": estado, "dias": (v["fim"] - hoje).days if v["fim"] else None, "reajuste": r}


# --- documentos da empresa
# com validade e conferência direta; os outros dependem do que o edital pede
DIRETOS = {"fazenda_federal", "fazenda_estadual", "fazenda_municipal", "fgts", "cndt", "falencia"}
SEM_PRAZO = {"cnpj", "ato_constitutivo", "identidade", "inscricao_contribuinte"}


def cruzar(tipos: list[str], papeis: list[dict], sessao: date | None, hoje: date) -> dict[str, dict]:
    """Para cada documento que o edital pede: o que a empresa tem, na data da sessão."""
    ate = max(sessao or hoje, hoje)
    out = {}
    for t in tipos:
        meus = [p for p in papeis if p["tipo"] == t]
        if not meus:
            out[t] = {"situacao": "falta", "validade": None, "direto": t in DIRETOS | SEM_PRAZO}
            continue
        p = max(meus, key=lambda p: (p.get("validade") or ("9999" if t in SEM_PRAZO else "")))
        val = dia(p.get("validade"))
        if val and val < hoje:
            s = "vencido"
        elif val and val < ate:
            s = "vence_antes"
        elif t in SEM_PRAZO or (t in DIRETOS and val):
            s = "ok"
        else:
            s = "confira"  # atestado, balanço, licença: depende do que este edital pede
        out[t] = {"situacao": s, "validade": val.isoformat() if val else None, "nome": p.get("nome") or "", "direto": t in DIRETOS | SEM_PRAZO}
    return out


PONTOS = {"visita": "Visita técnica: verificar se é obrigatória e o prazo", "amostra": "Amostra: verificar quando entregar", "garantia_proposta": "Garantia de proposta: precisa ser emitida antes da disputa"}


NIVEIS = ("impede", "resolver", "atento")


def data_da_disputa(resumo: dict, hoje: date) -> tuple[str | None, str, str | None]:
    """A data que vale para os avisos, o que ela é e a outra, se edital e PNCP discordam.

    Entre duas datas por vir, vale a mais cedo. Se uma já passou, vale a que falta (adiamento)."""
    edital = str(resumo.get("sessao") or "")[:10] if resumo.get("data_do_edital", True) else ""
    propostas = str(resumo.get("propostas") or "")[:10]
    ds = {d: n for d, n in ((propostas, "Propostas até"), (edital, "Sessão em")) if dia(d)}
    if not ds:
        return None, "", None
    vem = [d for d in ds if d >= hoje.isoformat()]
    vale = min(vem) if vem else max(ds)
    return vale, ds[vale], next((d for d in ds if d != vale), None)


def sinal(x: dict, contas: list[dict] | None, papeis: int, atestados: int, hoje: date, nomes=str, cruz: dict | None = None, economica: dict | None = None) -> dict | None:
    """O que pesa na decisão de disputar, num olhar. Cruza o edital com o que a empresa cadastrou.

    Cada motivo tem um nível: `impede` (sem resolver, a participação corre risco), `resolver` (falta documento, dado ou
    resposta do órgão) ou `atento` (o edital trata do assunto e alguém precisa ler). Verde quer dizer que nada foi
    localizado contra, e não que a empresa está habilitada. `contas` vem de `atestados.cruzar`, assim como `cruz`, que
    traz a regra de soma e de registro. `acao` e `docs` dizem o que a tela oferece ao lado do motivo; `fontes` e `assunto`, onde isso está no edital. Sem data, ou com a disputa já passada, não há sinal."""
    sessao, r = dia(x.get("sessao")), x.get("resumo") or {}
    if not sessao or sessao < hoje or x.get("estado", "pronta") != "pronta":
        return None
    falta, cruz = (sessao - hoje).days, cruz or {}
    ms: list[dict] = []
    por = lambda nivel, texto, aba, acao="", tipos=(), **mais: ms.append({"nivel": nivel, "texto": texto, "aba": aba, "grave": nivel == "impede", "acao": acao, "docs": [{"tipo": t, "nome": nomes(t)} for t in tipos], **mais})
    um_so = (cruz.get("soma") or {}).get("pode") is False
    sem, chega = [], []
    for c in contas or []:
        pede = quanto(c["pede"], c["unidade"])
        if c.get("servico"):
            pede = f"{c['servico'][0].lower() + c['servico'][1:] if c['servico'][1:2].islower() else c['servico']} ({pede})"
        if c["situacao"] == "falta":
            por("impede", (f"{c['servico'][0].upper() + c['servico'][1:]}: faltam" if c.get("servico") else "Faltam") + f" {quanto(c['pede'] - c['tem'], c['unidade'])} nos atestados cadastrados: o edital pede {quanto(c['pede'], c['unidade'])}" + (" em um único atestado" if um_so else ""), "ate", "atestado", fontes=[c.get("fonte")])
        elif c["situacao"] == "sem_dado" and atestados:
            sem.append((pede, c.get("fonte")))
        elif c["situacao"] == "alcanca" and c.get("maior") is not None and c["maior"] < c["pede"] and not cruz.get("soma"):
            por("resolver", f"Só a soma dos atestados alcança {pede}, e a regra do edital sobre somatório não foi localizada", "ate", "soma", fontes=[c.get("fonte")])
        elif c["situacao"] == "alcanca" and c["tipo"] == "quantidade":
            chega.append((pede, c.get("fonte")))
    if sem:
        por("resolver", ("1 exigência não localizada" if len(sem) == 1 else f"{len(sem)} exigências não localizadas") + f" nos atestados cadastrados: {'; '.join(p for p, _ in sem[:4])}{'; …' if len(sem) > 4 else ''}", "ate", "atestado", fontes=[f for _, f in sem])
    if cruz.get("sem_registro"):
        por("resolver", "O edital trata de CAT ou registro no conselho, e nenhum atestado do assunto está marcado como registrado", "ate")
    if (p := cruz.get("profissional")) and atestados and p["situacao"] != "alcanca":
        por("resolver", "O edital também pede atestado do responsável técnico, e nenhum dos seus, do mesmo assunto, tem CAT" if p["situacao"] == "sem_dado" else "O edital também pede atestado do responsável técnico, e os seus com CAT não dizem de qual profissional são", "ate", "atestado", fontes=p["fontes"][:2])
    for nivel, texto, fontes, acao in balanco.motivos(economica, sessao):
        por(nivel, texto, "eco", acao, fontes=[f for f in fontes if f])
    docs = {k: v for k, v in (x.get("cruzado") or {}).items() if v.get("direto")}
    if vence := [k for k, v in docs.items() if v["situacao"] in ("vencido", "vence_antes")]:
        um = len(vence) == 1
        por("impede" if falta <= 3 else "resolver", f"{'1 documento está vencido ou vence' if um else f'{len(vence)} documentos estão vencidos ou vencem'} antes da disputa: {', '.join(map(nomes, vence[:3]))}{'…' if len(vence) > 3 else ''}", "docs", "certidao", vence)
    if papeis and (fora := [k for k, v in docs.items() if v["situacao"] == "falta"]):
        por("resolver", f"{len(fora)} {'documento básico não está' if len(fora) == 1 else 'documentos básicos não estão'} no cadastro: {', '.join(map(nomes, fora[:3]))}{'…' if len(fora) > 3 else ''}", "docs", "certidao", fora)
    if n := r.get("divergencias"):
        lim = dia(x.get("limite_pedido"))
        por("resolver", ("1 valor não bate" if n == 1 else f"{n} valores não batem") + " no edital" + (f": pedido de esclarecimento até {br(lim)}" if lim and lim >= hoje else ""), "div", "" if lim and lim < hoje else "esclarecer")
    if not r.get("documentos"):
        por("resolver", "Lista de documentos não localizada: leia o edital", "ler")
    if papeis or atestados:
        if not papeis:
            por("resolver", "Nenhuma certidão cadastrada", "docs", "certidao")
        if not atestados and "atestado" in (x.get("tipos") or ()):
            por("resolver", "O edital pede atestado, e nenhum está cadastrado", "ate", "atestado")
    if chega:  # a comparação é pela unidade: metro quadrado de asfalto alcança pedido de bloco
        por("atento", f"Os números dos atestados alcançam {'; '.join(p for p, _ in chega[:4])}: confira se o serviço é o mesmo", "ate", fontes=[f for _, f in chega])
    for p in r.get("pontos") or []:
        if p in PONTOS:
            por("atento", PONTOS[p], "reg", assunto=p)
    ms.sort(key=lambda m: NIVEIS.index(m["nivel"]))
    soma = ("sim" if cruz["soma"]["pode"] else "nao") if cruz.get("soma") else "sem" if any(c["tipo"] != "percentual" for c in contas or []) else None
    if not papeis and not atestados:
        return {"cor": "cinza", "soma": soma, "titulo": "Cadastre certidões e atestados para comparar com o edital", "motivos": ms[:6]}
    n = sum(m["nivel"] != "atento" for m in ms)
    cor = "vermelho" if ms and ms[0]["nivel"] == "impede" else "amarelo" if ms else "verde"
    titulo = {"vermelho": "Resolva antes de entrar na disputa", "amarelo": f"{n} ponto{'s' * (n != 1)} a resolver antes de decidir" if n else "Leia estes pontos antes de decidir", "verde": "Nenhuma pendência localizada no que está cadastrado"}[cor]
    return {"cor": cor, "titulo": titulo, "motivos": ms, "soma": soma}


# --- pedidos ao órgão: o que acontece depois do ofício
ETAPAS = {"protocolado": "Protocolado", "analise": "Em análise", "publicado": "Aditivo publicado", "negado": "Negado"}
ESPERA = 30  # a lei dá um mês para decidir depois da instrução (Lei 14.133, art. 123, parágrafo único)


def pedido_do_ano(pedidos: list[dict], ano: date | None) -> dict | None:
    """O pedido que já cobre este aniversário. A repactuação conta da convenção, que pode vir um pouco antes dele."""
    if not ano:
        return None
    return next((p for p in sorted(pedidos, key=lambda p: p["criado"], reverse=True) if (d := dia(p["desde"])) and (d >= ano or p["tipo"] == "repactuacao" and d > mais_anos(ano, -1))), None)


def parado(p: dict, fim: date | None, hoje: date) -> float:
    """Quanto a diferença pedida já soma até hoje. Depois do aditivo ou da negativa, para no dia em que mudou."""
    from .reajuste import mais_meses

    desde, ate = dia(p["desde"]), min(hoje, fim + timedelta(days=1)) if fim else hoje
    if p["estado"] in ("publicado", "negado") and (d := dia(p.get("mudou_em"))):
        ate = min(ate, d)
    n = 0
    while desde and mais_meses(desde, n + 1) <= ate:
        n += 1
    return round(p["mes"] * n + (p.get("antes") or 0), 2)


# --- agenda
def _faixa(dias: int, marcos: tuple[int, ...]) -> int:
    return next((m for m in sorted(marcos) if dias <= m), max(marcos))


def perto(d: date, hoje: date) -> bool:
    """Faltam dois dias ou menos. Se o segundo dia antes cai no fim de semana, já vale na sexta."""
    v = d - timedelta(days=2)
    while v.weekday() > 4:
        v -= timedelta(days=1)
    return v <= hoje <= d


def _nivel(dias: int, urgente: int, atento: int) -> str:
    return "urgente" if dias <= urgente else "atento" if dias <= atento else "previsto"


def agenda(contratos: list[dict], papeis: list[dict], licitacoes: list[dict], hoje: date, radar: list[dict] | None = None, sancoes: list[dict] | None = None) -> list[dict]:
    """O que precisa de alguém, do mais urgente ao menos. Cada item tem uma `chave` que muda se a data
    mudar: o que a pessoa marcou como resolvido volta a aparecer se o fato for outro."""
    out: list[dict] = []

    def por(tipo, ident, data, nivel, titulo, texto, link, faixa=0, mes=None):
        out.append({"tipo": tipo, "chave": f"{tipo}:{ident}:{data}", "faixa": faixa, "data": data and data.isoformat(), "dias": (data - hoje).days if data else None,
                    "nivel": nivel, "titulo": titulo, "texto": texto, "link": link, "mes": mes, "perto": bool(data) and perto(data, hoje), "item": f"{tipo}:{ident}"})  # fmt: skip

    vigentes = [c for c in contratos if c["s"]["estado"] == "vigente"]
    vale = lambda c: f"Pelo {e['indice']}{'' if e['lido'] else ' (confira o índice no contrato)'}, seriam cerca de {reais(e['mes'])} a mais por mês" + (f", e {reais(e['atrasado'])} já acumulados desde o aniversário. " if e.get("atrasado") else ". ") if (e := c.get("estimativa")) else f"Houve reequilíbrio publicado em {br(q)}: confira se ele já cobriu a variação do ano. " if (q := (c["s"]["reajuste"] or {}).get("reequilibrio")) else ""
    for c in contratos:
        s, link = c["s"], f"/contratos/{c['id']}"
        quem = c["orgao"]
        if not eh_contrato(c):
            continue
        if (q := c.get("receber")) and q["n"]:
            n, m = q["n"], q["n_passou"]
            lei = f"{'Esta' if n == 1 else f'{m} delas'} já {'passou' if m == 1 else 'passaram'} de dois meses da emissão: a lei permite pedir a extinção ou suspender o serviço (Lei 14.133, art. 137). Fale com o jurídico antes de parar." if m else "O ofício de cobrança, com a correção, já está montado."
            por("receber", c["id"], dia(q["desde"]), "urgente" if m else "atento", f"{reais(q['atrasado'])} em atraso: {quem}", f"{'1 nota vencida' if n == 1 else f'{n} notas vencidas'}, a mais antiga há {q['maior_atraso']} {'dia' if q['maior_atraso'] == 1 else 'dias'}. " + lei, link + "#receber", 2 if m else 1)
        if (lim := c.get("limite")) and (k := max(("acrescimo", "supressao"), key=lambda k: lim[k]["percentual"] / lim[k]["limite"])) and (x := lim[k])["percentual"] >= 0.8 * x["limite"]:
            nome = "acréscimos" if k == "acrescimo" else "supressões"
            por("aditivo", c["id"], None, "atento", f"{'Passou do' if x['passou'] else 'Perto do'} limite de {nome}: {quem}", f"{br_pc(x['percentual'])} do valor já usado, de {x['limite']}% que a lei permite (Lei 14.133, art. 125)." + ("" if x["passou"] else f" Ainda cabem {reais(x['cabe'])}."), link + "#aditivo", 2 if x["passou"] else 1)
        if s["estado"] == "vigente":
            cedo = s["alerta"]
            falta = (cedo - hoje).days
            if 0 <= falta <= AVISAR_CONTRATO:
                duvida = s["conferir"][0][0].upper() + s["conferir"][0][1:] + ". " if s["conferir"] else ""
                incerto = cedo != s["fim"]
                por("contrato", c["id"], cedo, _nivel(falta, 30, 60), f"Contrato com {quem} {'pode acabar' if incerto else 'acaba'} em {br(cedo)}",
                    duvida + (f"A outra data é {br(s['fim'])}. Confira no contrato e corrija aqui." if incerto else "Se quiser continuar, trate da prorrogação antes do fim, e peça antes o reajuste que tiver direito. Contrato vencido, em regra, não pode mais ser prorrogado."), link, _faixa(falta, (15, 30, 60, 120)))  # fmt: skip
            elif s["conferir"]:
                por("conferir", c["id"], s["fim"], "previsto", f"Confira a vigência do contrato com {quem}", s["conferir"][0][0].upper() + s["conferir"][0][1:] + ".", link)
            r = s["reajuste"] or {}
            feitos = c.get("pedidos") or []
            for p in feitos:
                if p["estado"] not in ("protocolado", "analise"):
                    continue
                em, oque = dia(p["protocolado"]) or hoje, "repactuação" if p["tipo"] == "repactuacao" else "reajuste"
                if r.get("ultimo") and r["ultimo"] >= em:
                    por("cobrar", c["id"], r["ultimo"], "atento", f"Saiu reajuste publicado no contrato com {quem}", f"O pedido foi protocolado em {br(em)}. Confira se o aditivo traz o valor pedido e marque como publicado.", link + "#pedido", mes=p["mes"])
                    continue
                cobra = em + timedelta(days=ESPERA)
                valor = f" São {reais(parado(p, s['fim'], hoje))} parados até hoje." if parado(p, s["fim"], hoje) > 0 else ""
                por("cobrar", c["id"], cobra, "atento" if cobra <= hoje else "previsto", f"Cobrar resposta do pedido de {oque}: {quem}", f"Protocolado em {br(em)}" + (f", processo {p['processo']}" if p["processo"] else "") + "." + valor + " A lei dá um mês para decidir, contado do fim da instrução do processo.", link + "#pedido", _faixa((cobra - hoje).days, (-60, -30, 0, 30)), mes=p["mes"])
            if r.get("passado") and not pedido_do_ano(feitos, r["passado"]):
                # quando o aniversário seguinte também já passou, a conta é uma só e sai no aviso dele
                outro = bool(r.get("data")) and r["data"] <= hoje and not pedido_do_ano(feitos, r["data"])
                por("reajuste", c["id"], r["passado"], "previsto", f"Sem registro de reajuste: contrato com {quem} fez ano em {br(r['passado'])}",
                    ("" if outro else vale(c)) + ("O objeto parece ter mão de obra dedicada: nesse caso o pedido costuma ser de repactuação, com planilha de custos e convenção coletiva. " if c.get("mao") else "") + "Nenhum reajuste publicado no PNCP perto dessa data nem depois. Se ainda não pediu, confira o índice e o prazo no contrato: quem prorroga sem pedir pode perder o direito.", link, mes=None if outro else (c.get("estimativa") or {}).get("mes"))  # fmt: skip
            if r.get("data") and not pedido_do_ano(feitos, r["data"]):
                falta = (r["data"] - hoje).days
                if falta <= AVISAR_REAJUSTE:
                    por("reajuste", c["id"], r["data"], "atento" if falta <= 30 else "previsto", f"Reajuste: contrato com {quem} {'completou' if falta < 0 else 'completa'} ano em {br(r['data'])}",
                        (vale(c) if falta <= 0 else "") + "Confira no contrato o índice e a data-base. Ela costuma ser a do orçamento da licitação, então o direito pode vir antes desta data. Peça antes de assinar prorrogação.", link, _faixa(falta, (0, 45)), (c.get("estimativa") or {}).get("mes") if falta <= 0 else None)  # fmt: skip
            g = dia((c.get("ajustes") or {}).get("garantia_ate"))
            if g and (falta := (g - hoje).days) <= 45 and s["fim"] and g < s["fim"]:
                por("garantia", c["id"], g, _nivel(falta, 10, 45), f"A garantia do contrato com {quem} {'venceu' if falta < 0 else 'vence'} em {br(g)}",
                    f"O contrato vai até {br(s['fim'])}. Renove o seguro ou a fiança e atualize a data.", link, _faixa(falta, (-1, 10, 45)))  # fmt: skip
        elif s["estado"] == "encerrado" and 0 < -s["dias"] <= 45:
            por("acabou", c["id"], s["fim"], "atento", f"A vigência com {quem} acabou em {br(s['fim'])}",
                "O PNCP não mostra prorrogação. Se houve, o termo ainda não foi publicado: informe a data nova no contrato.", link)
        elif s["estado"] == "incerto":
            por("conferir", c["id"], s["fim"], "atento", f"Confira se o contrato com {quem} foi prorrogado", f"A vigência acabou em {br(s['fim'])}, mas {s['conferir'][-1]}. Abra o termo no PNCP e informe a data certa.", link)
        elif s["estado"] == "sem_data":
            por("conferir", c["id"], None, "previsto", f"Contrato com {quem} está sem data de fim", "O PNCP não traz a data. Informe para receber os avisos.", link)

    for c in radar or []:  # contratos de outras empresas que a pessoa marcou
        falta = (dia(c["fim"]) - hoje).days
        if 0 <= falta <= 180:
            por("radar", c["controle"], dia(c["fim"]), "atento" if falta <= 90 else "previsto", f"Pode sair licitação: contrato de {c['orgao']} acaba em {br(dia(c['fim']))}",
                encurtar(c.get("objeto") or "", 160) + " Veja se o órgão já publicou edital ou prorrogou.", "/radar", _faixa(falta, (30, 90, 180)))  # fmt: skip

    for q in sancoes or []:
        for x in q["sancoes"]:
            por("sancao", x["id"], None, "urgente" if q["propria"] else "atento", f"{'Sua empresa' if q['propria'] else q['nome']} consta no {x['cadastro']}: {encurtar(x['categoria'], 80)}",
                f"Aplicada por {x['orgao']}" + (f", até {br(dia(x['fim']))}" if x["fim"] else ", sem data de fim") + ("" if x["mesmo"] else ", em outro CNPJ do mesmo grupo (matriz ou filial)") + ". O alcance depende da sanção: confira no cadastro antes de disputar.", "/sancoes", 1)  # fmt: skip

    melhor: dict[str, dict] = {}
    for p in papeis:  # do mesmo tipo e nome, vale o que vence por último
        k = p["tipo"] + "|" + (p.get("nome") or "" if p["tipo"] not in DIRETOS else "")
        if k not in melhor or (p.get("validade") or "") > (melhor[k].get("validade") or ""):
            melhor[k] = p
    for p in melhor.values():
        val = dia(p.get("validade"))
        if not val or (val - hoje).days > AVISAR_PAPEL:
            continue
        falta = (val - hoje).days
        efeito = []
        if p["tipo"] in DIRETOS - {"falencia"} and vigentes:
            n = sum(eh_contrato(c) for c in vigentes)
            efeito.append(f"{n} contrato{'s' * (n != 1)} em vigor costuma{'m' * (n != 1)} exigir regularidade para pagar" if n else "")
        afeta = [x for x in licitacoes if x.get("decisao") == "vamos" and x.get("sessao") and hoje <= dia(x["sessao"]) and dia(x["sessao"]) > val and p["tipo"] in x.get("tipos", ())]
        if afeta:
            efeito.append("1 licitação que você vai disputar pode pedir este documento em dia" if len(afeta) == 1 else f"{len(afeta)} licitações que você vai disputar podem pedir este documento em dia")
        por("papel", p["id"], val, _nivel(falta, 7, 30), f"{p['rotulo']} {'venceu' if falta < 0 else 'vence'} em {br(val)}",
            "; ".join(filter(None, efeito)).capitalize() + "." if any(efeito) else "Renove e atualize a data.", "/documentos" + (f"#{p['empresa']}" if p.get("empresa") else ""), _faixa(2 if falta > 2 and perto(val, hoje) else falta, (-1, 2, 7, 15, 30)))  # fmt: skip

    for x in licitacoes:
        lim = dia(x.get("limite_pedido"))
        n, dias = (x.get("resumo") or {}).get("divergencias") or 0, (lim - hoje).days if lim else -1
        cedo = dias >= 0 and perto(lim, hoje)
        # com valor que não bate, avisa dez dias antes; nos outros editais em disputa, só na véspera do prazo
        if lim and x.get("decisao") in ("vamos", "talvez") and (cedo or n and 0 <= dias <= 10):
            por("pedido", x["id"], lim, "urgente" if cedo else "atento", f"Último dia para {'perguntar ao órgão' if n else 'perguntar ou impugnar'}: {encurtar(x['nome'], 90)}",
                (f"{'Um valor não bate' if n == 1 else f'{n} valores não batem'} neste edital. O pedido de esclarecimento já está montado, com as páginas. " if n else "Depois desta data, o órgão pode não responder. ") + "Confira o prazo no edital: feriado local muda a conta.", f"/a/{x['id']}", _faixa(2 if cedo else dias, (2, 10)))  # fmt: skip
        d = dia(x.get("sessao"))
        if x.get("decisao") == "nao" or not d or d < hoje:
            continue
        falta, link = (d - hoje).days, f"/a/{x['id']}"
        cruz = x.get("cruzado") or {}
        ruins = [k for k, v in cruz.items() if v["situacao"] in ("falta", "vencido", "vence_antes") and k in DIRETOS | SEM_PRAZO]
        if x.get("decisao") == "vamos" and falta <= 10:
            por("sessao", x["id"], d, _nivel(falta, 3, 10), f"{x.get('o_que') or 'Sessão em'} {br(d)}: {encurtar(x['nome'], 90)}",
                "Confira os documentos exigidos." if not papeis else f"{len(ruins)} {'documento básico não está em dia' if len(ruins) == 1 else 'documentos básicos não estão em dia'} no seu cadastro." if ruins else "Certidões e cadastros em dia para a data. Confira os demais documentos.", link, _faixa(falta, (1, 3, 10)))  # fmt: skip
        elif not x.get("decisao") and falta <= 7:
            por("decidir", x["id"], d, "atento", f"Decida se vai disputar: {encurtar(x['nome'], 90)}", f"{x.get('o_que') or 'Sessão em'} {br(d)}.", link)
    peso = {"urgente": 0, "atento": 1, "previsto": 2}
    return sorted(out, key=lambda i: (peso[i["nivel"]], i["data"] or "9999", i["titulo"]))


# --- certidões
CERTIDOES = (  # a ordem importa: a primeira que casa decide
    ("cndt", r"debitos trabalhistas|justica do trabalho[^.]{0,80}certidao"),
    ("fgts", r"certificado de regularidade do fgts|regularidade do fgts ?- ?crf|regularidade do empregador[^$]{0,900}fgts"),
    ("conselho", r"(conselho (regional|federal)|\bcrea\b|\bcrc\b|\bcau\b|\bcra\b)[^$]{0,300}certidao de (registro|habilitacao|regularidade)|certidao de (registro|habilitacao|regularidade)[^$]{0,120}(\bcrea\b|\bcrc\b|\bcau\b|\bcra\b|conselho)"),
    ("fazenda_federal", r"tributos federais e a divida ativa da uniao|creditos tributarios federais"),
    ("falencia", r"(certidao|distribui)[^.]{0,200}(falencia|recuperacao judicial|concordata)|(falencia|concordata)[^.]{0,120}certidao|certidao (estadual|judicial)[^.]{0,60}(civel|distribuicao)"),
    ("fazenda_estadual", r"(secretaria|procuradoria)[^.]{0,40}(da fazenda|geral)[^.]{0,30}(do|de|da)? ?estado|governo do (estado|distrito)|secretaria de estado d[ae] (fazenda|economia|receita)|debitos? (tributarios )?estadua|tributos? estadua|\bicms\b|sefaz"),
    ("fazenda_municipal", r"(prefeitura|municip(io|al)|tributos mobiliarios)"),
)  # fmt: skip
_CERT = tuple((k, re.compile(p)) for k, p in CERTIDOES)
_DEBITO = re.compile(r"certidao[^$]{0,160}(debito|tribut|credito|regularidade fiscal|quitacao)")
_DATA = r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})"
_VALE = (
    re.compile(r"validade ?:? ?(?:de ?)?" + _DATA + r" ?(?:a|ate) ?(?P<ate>" + _DATA.replace("(", "(?:") + ")"),
    re.compile(r"(?:valid[ao]|validade|vencimento|vence|vigencia)(?: da (?:presente )?certidao)?[^\d]{0,30}?(?P<ate>" + _DATA.replace("(", "(?:") + ")"),
)
_DIAS = re.compile(r"(?:valid[ao]|validade|prazo de validade)[^\d.]{0,60}(\d{2,3}) ?(?:\([^)]{3,40}\) ?)?dias")
_EMITIDA = re.compile(r"(?:emitid[ao]|expedi(?:da|cao)|emissao|data d[ae] (?:emissao|expedicao|geracao))[^\d]{0,30}(?:as \d\d:\d\d(?::\d\d)?[^\d]{0,12})?" + _DATA)  # fmt: skip


def _d(t: str) -> date | None:
    try:
        a, b, c = map(int, re.fullmatch(_DATA, t.strip()).groups())
        return date(c, b, a)
    except (ValueError, AttributeError):
        return None


def ler_certidao(texto: str, hoje: date | None = None) -> dict:
    """Tipo, validade e CNPJ de uma certidão. É só um rascunho: quem confirma é a pessoa.

    Se o texto traz mais de uma validade possível, ou ela veio de uma conta de dias, isso é dito."""
    t = dobrar(" ".join(texto.split()))
    avisos: list[str] = []
    tipo = next((k for k, p in _CERT if p.search(t)), None)
    if tipo in ("fazenda_estadual", "fazenda_municipal") and not _DEBITO.search(t):
        tipo = None  # papel timbrado do órgão, mas não é certidão de débito
    sicaf = "cadastramento unificado de fornecedores" in t
    if sicaf:
        tipo = "sicaf"
        avisos.append("é a declaração do SICAF, com várias validades: cadastre cada certidão com a data dela")
    datas: dict[date, str] = {}
    for p in _VALE:
        for m in p.finditer(t):
            if d := _d(m["ate"]):
                datas.setdefault(d, " ".join(texto.split())[max(0, m.start() - 20) : m.end() + 30])
        if datas:
            break
    em = next((d for m in _EMITIDA.finditer(t) if (d := _d("/".join(m.groups()[-3:])))), None)
    if not datas and em and (m := _DIAS.search(t)):
        d = em + timedelta(days=int(m[1]))
        datas[d] = " ".join(texto.split())[max(0, m.start() - 20) : m.end() + 30]
        avisos.append(f"a validade foi calculada: {m[1]} dias a partir da emissão, {br(em)}")
    validade = min(datas) if datas else None
    if len(datas) > 1:
        avisos.append("há mais de uma data de validade no arquivo: " + ", ".join(br(d) for d in sorted(datas)))
    if re.search(r"certidao positiva", t) and not re.search(r"com efeitos? d[ea] ?(certidao )?negativ|efeitos? de negativa", t[:3000]):
        avisos.append("parece uma certidão positiva, que não comprova regularidade")
    if em and hoje and em > hoje:
        avisos.append(f"a emissão lida, {br(em)}, está no futuro: confira as datas")
    elif em and validade and validade < em:
        avisos.append("a validade é anterior à emissão")
    elif em and validade and tipo in ("cndt", "fazenda_federal") and not 175 <= (validade - em).days <= 185:
        avisos.append(f"esta certidão costuma valer 180 dias, e a conta deu {(validade - em).days}: confira as datas")
    cnpjs = list(dict.fromkeys(re.sub(r"\D", "", m) for m in re.findall(r"\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}", texto)))
    raizes = [] if cnpjs else re.findall(r"cnpj ?:? ?(\d{2}\.\d{3}\.\d{3})(?!/)", t)
    return {"tipo": tipo, "validade": validade.isoformat() if validade else None, "emissao": em.isoformat() if em else None,
            "trecho": datas.get(validade, "") if validade else "", "cnpjs": cnpjs or [re.sub(r"\D", "", r) for r in raizes], "avisos": avisos}  # fmt: skip


def ler_certidoes(docs, hoje: date) -> list[dict]:
    """Um rascunho por certidão achada. Um PDF pode juntar várias: cada página é lida à parte e a que não
    tem nem tipo nem validade é ignorada."""
    out = []
    for d in docs:
        paginas: dict[int, list[str]] = {}
        for c in d.clausulas:
            paginas.setdefault(c.pagina or 0, []).append(c.texto)
        lidas = []
        for p, ts in sorted(paginas.items()):
            r = ler_certidao("\n".join(ts), hoje)
            if r["validade"] or r["tipo"]:
                lidas.append({**r, "pagina": p, "arquivo": d.nome, "imagem": any(c.ocr for c in d.clausulas if (c.pagina or 0) == p)})
        com_data = [r for r in lidas if r["validade"]]
        # página sem validade só interessa se o arquivo inteiro não tem nenhuma
        out += com_data or lidas[:1] or [{"tipo": None, "validade": None, "emissao": None, "trecho": "", "cnpjs": [], "avisos": ["tipo e validade não localizados neste arquivo"], "pagina": 1, "arquivo": d.nome, "imagem": False}]
    for r in out:
        if r["imagem"]:
            r["avisos"].append("lida de imagem: confira a data")
        if not r["validade"] and r["tipo"]:
            r["avisos"].append("validade não localizada: digite")
    return out
