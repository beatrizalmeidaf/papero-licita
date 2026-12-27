"""Baixa do PNCP uma contratação publicada: os dados e todos os arquivos."""

from __future__ import annotations

import json
import re
from pathlib import Path

import requests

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
    s = requests.Session()

    def pega(caminho: str, **k):
        r = s.get(BASE + caminho, timeout=60, **k)
        if r.status_code == 404:
            raise ValueError("o PNCP não tem essa contratação")
        r.raise_for_status()
        return r

    dados = pega(f"/api/consulta/v1/orgaos/{cnpj}/compras/{ano}/{seq}").json()
    lista = pega(f"/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos").json()
    destino.mkdir(parents=True, exist_ok=True)
    n = 0
    for i, a in enumerate(lista):
        num = int(a.get("sequencialDocumento") or i + 1)
        r = pega(f"/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/arquivos/{num}", stream=True)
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
    (destino / "processo.json").write_text(
        json.dumps({"contratacao": dados, "arquivos": lista}, ensure_ascii=False), encoding="utf-8"
    )
    return n
