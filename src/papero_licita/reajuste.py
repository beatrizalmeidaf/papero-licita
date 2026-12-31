"""A conta do reajuste por índice e o último dia para perguntar ao órgão.

O reajuste usa a fórmula comum dos contratos, V x (I - I0) / I0, com I0 no mês da data-base e I no mês do
aniversário: é a variação acumulada dos doze meses seguintes ao da data-base. Se os últimos
meses (até dois) ainda não foram publicados, a conta sai como prévia, com os que já saíram, e diz quais faltam;
se falta algum no meio, não há conta. Os índices vêm do Banco Central (SGS)."""

from __future__ import annotations

import calendar
import json
import re
import threading
import time
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import requests

from .gestao import contar_de, dia, mais_anos

SERIES = {"IPCA": 433, "INPC": 188, "IGP-M": 189, "IGP-DI": 190, "IPCA-E": 10764, "INCC-DI": 192, "INCC-M": 7456}
_trava = threading.Lock()


def mes(d: date, n: int = 0) -> str:
    k = d.year * 12 + d.month - 1 + n
    return f"{k // 12}-{k % 12 + 1:02}"


def serie(indice: str, guarda: Path) -> dict[str, Decimal]:
    """Variação mensal em %, por "AAAA-MM". Guarda por meio dia; sem resposta, usa o que já tinha."""
    arq = guarda / f"indice-{indice}.json"
    with _trava:
        velho = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None
        if not velho or time.time() - velho["quando"] > 12 * 3600:
            try:
                # às vezes ele devolve 304, sem corpo, para um endereço exato; o mesmo pedido com outra data inicial vem
                for de in ("01/01/2018", "01/12/2017", "01/11/2017"):
                    r = requests.get(f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{SERIES[indice]}/dados",
                                     params={"formato": "json", "dataInicial": de}, timeout=20)  # fmt: skip
                    if r.status_code != 304:
                        break
                if r.status_code != 200:
                    raise ValueError(f"resposta {r.status_code}")
                meses = {f"{x['data'][6:]}-{x['data'][3:5]}": x["valor"] for x in r.json()}
                if not meses or not all(re.fullmatch(r"-?\d+(\.\d+)?", v) for v in meses.values()):
                    raise ValueError("resposta inesperada")
                velho = {"quando": time.time(), "meses": meses}
                arq.write_text(json.dumps(velho), encoding="utf-8")
            except (requests.RequestException, ValueError, KeyError, TypeError):
                if not velho:
                    raise ValueError("o Banco Central não respondeu; tente de novo em alguns minutos") from None
    return {k: Decimal(v) for k, v in velho["meses"].items()}


def guardada(indice: str, guarda: Path) -> dict[str, Decimal] | None:
    """A série já baixada, sem ir à rede: para telas que não podem esperar o Banco Central."""
    try:
        return {k: Decimal(v) for k, v in json.loads((guarda / f"indice-{indice}.json").read_text(encoding="utf-8"))["meses"].items()}
    except (OSError, ValueError, KeyError):
        return None


def conta(meses: dict[str, Decimal], de: date, valor: float | None, hoje: date, fim: date | None = None) -> dict:
    """O percentual do período e a diferença sobre o valor cheio, que serve de base para `parcelas`: o reajuste só alcança
    o que for executado depois do aniversário. Aniversário a menos de um mês do `fim` não conta, como no painel."""
    if fim and mais_anos(de, 1) <= (ate := fim - timedelta(days=30)):
        hoje = min(hoje, ate)
    anos = 0
    while mais_anos(de, anos + 1) <= hoje:
        anos += 1
    if not anos:
        return {"motivo": "cedo", "quando": mais_anos(de, 1).isoformat()}
    usados = [mes(de, k) for k in range(1, 12 * anos + 1)]
    faltam = [m for m in usados if m not in meses]
    usados = usados[: len(usados) - len(faltam)]
    if faltam and (len(faltam) > 2 or faltam[0] <= usados[-1]):  # buraco no meio, ou série parada: não há conta
        return {"motivo": "falta", "mes": faltam[0]}
    fator = Decimal(1)
    for m in usados:
        fator *= 1 + meses[m] / 100
    pct = ((fator - 1) * 100).quantize(Decimal("0.0001"), ROUND_HALF_UP)
    out = {"anos": anos, "aniversario": mais_anos(de, anos).isoformat(), "primeiro": usados[0], "ultimo": usados[-1], "percentual": float(pct)}
    if faltam:
        out["faltam"] = faltam  # prévia: os últimos meses ainda não foram publicados
    if valor:
        v = Decimal(str(valor))  # sobre o percentual escrito, de quatro casas: quem refaz a conta acha o mesmo número
        novo = (v * (1 + pct / 100)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        out |= {"valor": float(v), "novo": float(novo), "diferenca": float(novo - v)}
    return out


def mais_meses(d: date, n: int) -> date:
    k = d.year * 12 + d.month - 1 + n
    a, m = k // 12, k % 12 + 1
    return date(a, m, min(d.day, calendar.monthrange(a, m)[1]))


def parcelas(diferenca: float, meses: int, desde: date, hoje: date, fim: date | None) -> dict:
    """A diferença dividida por igual nos meses que o valor cobre, e quanto já se acumulou desde que o reajuste
    passou a valer. `ate_fim` é o que ele rende de `desde` até o fim do contrato. Só conta mês inteiro."""
    def inteiros(ate: date) -> int:
        n = 0
        while mais_meses(desde, n + 1) <= ate:
            n += 1
        return n

    acaba = fim + timedelta(days=1) if fim else None
    n, restam = inteiros(min(hoje, acaba) if acaba else hoje), inteiros(acaba) if acaba else None
    centavos = (2 * round(diferenca * 100) + meses) // (2 * meses)  # em inteiros: meio centavo sobe, sem erro de vírgula flutuante
    return {"mes": centavos / 100, "restam": restam, "ate_fim": centavos * restam / 100 if restam is not None else None, "fim": fim and fim.isoformat(), "desde": desde.isoformat(), "meses_atraso": n, "atrasado": centavos * n / 100}


def periodos(meses: dict[str, Decimal], de: date, valor: float | None, cobre: int, inicio: date | None, hoje: date, fim: date | None = None, prorrogou: list[dict] = ()) -> list[dict]:
    """Um período por aniversário já feito: a variação daquele ano, a acumulada desde `de` e a diferença devida enquanto
    só ele valia. O último vai até hoje, ou até o fim do contrato, e é o mesmo de `parcelas`. `prorrogou` recebe os termos que
    prorrogam e deixa em cada período o primeiro assinado depois do aniversário: sem ressalva nele, o direito pode ter caído."""
    c, out = conta(meses, de, valor, hoje, fim), []
    for k in range(1, c.get("anos", 0) + 1):
        a, b = mais_anos(de, k), mais_anos(de, k + 1) if k < c["anos"] else None
        ate, ano = conta(meses, de, valor, a), conta(meses, mais_anos(de, k - 1), None, a)
        x = {"aniversario": a.isoformat(), "primeiro": ano["primeiro"], "ultimo": ano["ultimo"], "percentual": ano["percentual"], "acumulado": ate["percentual"], "mes": 0.0, "meses": 0, "atrasado": 0.0, "ate": b and b.isoformat(), "prorrogou": next((t for t in sorted(prorrogou, key=lambda t: t["data"]) if a.isoformat() <= t["data"] <= hoje.isoformat()), None)}
        desde = max(a, inicio or a)  # antes de o contrato começar não há o que pagar
        x["desde"] = desde.isoformat()
        if cobre and ate.get("diferenca", 0) > 0 and (not b or desde < b):
            p = parcelas(ate["diferenca"], cobre, desde, min(hoje, b) if b else hoje, fim)
            x |= {"mes": p["mes"], "meses": p["meses_atraso"], "atrasado": p["atrasado"]}
        out.append(x)
    return out


def pascoa(a: int) -> date:
    b, c = a % 19, a // 100
    h = (c - c // 4 - (8 * c + 13) // 25 + 19 * b + 15) % 30
    i = h - (h // 28) * (1 - (29 // (h + 1)) * ((21 - b) // 11))
    j = (a + a // 4 + i + 2 - c + c // 4) % 7
    m = 3 + (i - j + 40) // 44
    return date(a, m, i - j + 28 - 31 * (m // 4))


def sem_expediente(d: date) -> bool:
    """Fim de semana, feriado nacional e os dias em que o serviço público costuma não abrir. Contar um dia
    a mais como parado só adianta o aviso; a menos faria perder o prazo."""
    p = pascoa(d.year)
    moveis = {p + timedelta(days=n) for n in (-48, -47, -46, -3, -2, 60)}
    fixos = {(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (10, 28), (11, 2), (11, 15), (11, 20), (12, 24), (12, 25), (12, 31)}
    return d.weekday() > 4 or d in moveis or (d.month, d.day) in fixos


def limite_pedido(sessao: date | str | None) -> date | None:
    """Último dia para pedir esclarecimento ou impugnar: três dias úteis antes da abertura (Lei 14.133, art. 164)."""
    d = dia(sessao)
    if not d:
        return None
    n = 0
    while n < 3:
        d -= timedelta(days=1)
        n += not sem_expediente(d)
    return d
