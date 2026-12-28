"""Baixa do PNCP uma contratação publicada: os dados e todos os arquivos."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .rede import pegar

BASE = "https://pncp.gov.br"


def identificar(texto: str) -> tuple[str, int, int]:
    """CNPJ, ano e sequencial, do endereço da página ou do número de controle do PNCP."""
    if m := re.search(r"(\d{14})/(\d{4})/(\d{1,6})(?!\d)", texto):
        return m[1], int(m[2]), int(m[3])
    if m := re.search(r"(\d{14})-1-(\d{1,6})/(\d{4})", texto):
        return m[1], int(m[3]), int(m[2])
    raise ValueError("não reconheci o endereço nem o número de controle do PNCP")


def baixar(texto: str, destino: Path, limite: int = 400_000_000) -> int:
    """Grava os arquivos e `processo.json` em `destino`; devolve quantos arquivos vieram."""
    cnpj, ano, seq = identificar(texto)
    dados, lista = consultar(texto)
    n = _arquivos(f"/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos", lista, destino, limite)
    (destino / "processo.json").write_text(
        json.dumps({"contratacao": dados, "arquivos": lista}, ensure_ascii=False), encoding="utf-8"
    )
    return n


def _pega(caminho: str, **k):
    r = pegar(BASE + caminho, **k)
    if r.status_code != 200:
        raise ValueError("o PNCP não tem essa contratação")
    return r


def consultar(texto: str) -> tuple[dict, list[dict]]:
    """Os dados da contratação e a lista de arquivos, sem baixar nada."""
    cnpj, ano, seq = identificar(texto)
    dados = _pega(f"/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{seq}").json()
    return dados, _pega(f"/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos").json()


def baixar_contrato(controle: str, destino: Path, limite: int = 200_000_000) -> int:
    """Os arquivos de um contrato assinado, pelo número de controle (CNPJ-2-SEQUENCIAL/ANO)."""
    m = re.fullmatch(r"(\d{14})-2-(\d{1,6})/(\d{4})", controle)
    if not m:
        raise ValueError("não reconheci o número de controle do contrato")
    base = f"/api/pncp/v1/orgaos/{m[1]}/contratos/{m[3]}/{int(m[2])}/arquivos"
    r = pegar(BASE + base)
    if r.status_code != 200 or not r.content:
        raise ValueError("esse contrato não tem arquivos publicados")
    return _arquivos(base, r.json(), destino, limite)


def _arquivos(base: str, lista: list[dict], destino: Path, limite: int) -> int:
    destino.mkdir(parents=True, exist_ok=True)
    n = 0
    for i, a in enumerate(lista):
        num = int(a.get("sequencialDocumento") or i + 1)
        r = _pega(f"{base}/{num}", stream=True)
        partes = []
        for parte in r.iter_content(1 << 18):
            partes.append(parte)
            limite -= len(parte)
            if limite < 0:
                raise ValueError("os arquivos dessa contratação passam do tamanho máximo")
        corpo = b"".join(partes)
        m = re.search(r'filename="?([^";]+)', r.headers.get("content-disposition", ""))
        nome = re.sub(r"[^\w.\- ]+", "_", m[1] if m else str(a.get("titulo") or f"arquivo{num}"))
        if "." not in nome[-6:]:
            nome += {b"%PDF": ".pdf", b"PK\x03\x04": ".zip"}.get(corpo[:4], "")
        (destino / f"{i:02}_{nome[-90:]}").write_bytes(corpo)
        n += 1
    return n


# --- o que mudou na publicação
def foto(dados: dict, lista: list[dict]) -> dict:
    """O que interessa vigiar numa contratação, do jeito que o PNCP mostra hoje."""
    return {
        "situacao": dados.get("situacaoCompraNome") or "", "abertura": str(dados.get("dataAberturaProposta") or "")[:16],
        "encerramento": str(dados.get("dataEncerramentoProposta") or "")[:16], "valor": dados.get("valorTotalEstimado"),
        "arquivos": {str(a.get("sequencialDocumento")): [str(a.get("titulo") or "arquivo"), str(a.get("dataPublicacaoPncp") or "")[:19]] for a in lista if a.get("statusAtivo", True)},
    }  # fmt: skip


def _quando(v: str) -> str:
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)(?:T(\d\d:\d\d))?", v or "")
    return f"{m[3]}/{m[2]}/{m[1]}" + (f" às {m[4]}" if m[4] else "") if m else "sem data"


def diferencas(antes: dict, depois: dict) -> list[str]:
    out = []
    if antes["situacao"] != depois["situacao"]:
        out.append(f"Situação: de “{antes['situacao']}” para “{depois['situacao']}”")
    for k, nome in (("abertura", "Início das propostas"), ("encerramento", "Fim das propostas")):
        if antes[k] != depois[k]:
            out.append(f"{nome}: de {_quando(antes[k])} para {_quando(depois[k])}")
    if antes["valor"] != depois["valor"]:
        r = lambda v: "sem valor" if v is None else "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
        out.append(f"Valor estimado: de {r(antes['valor'])} para {r(depois['valor'])}")
    a, b = antes["arquivos"], depois["arquivos"]
    out += [f"Arquivo novo: {b[k][0]}" for k in b if k not in a]
    out += [f"Arquivo trocado: {b[k][0]}" for k in b if k in a and a[k] != b[k]]
    out += [f"Arquivo retirado: {a[k][0]}" for k in a if k not in b]
    return out
