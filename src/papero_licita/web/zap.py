"""Avisos no WhatsApp, pela API oficial da Meta (Cloud API).

Quem quer receber manda a primeira mensagem, com um código: isso prova que o número é da pessoa e que ela
concordou. "SAIR" desliga. O resumo da semana e o aviso de prazo vão por modelos aprovados na Meta (ver docs/COMO-LANCAR.md)."""

from __future__ import annotations

import hashlib
import hmac
import re

import requests

from .config import Config

ENTRA, SAI = re.compile(r"\b(\d{8})\b"), re.compile(r"\W*(sair|parar|pare|cancelar|stop)\W*", re.I)


class Recusado(Exception):
    """A Meta não aceitou a mensagem: insistir não adianta."""


def ligado(cfg: Config) -> bool:
    return bool(cfg.zap_token and cfg.zap_id and cfg.zap_numero and cfg.zap_segredo and cfg.zap_verifica)


def link(cfg: Config, codigo: str) -> str:
    return f"https://wa.me/{cfg.zap_numero}?text=Quero%20receber%20os%20avisos%20do%20Papero%20Licita.%20C%C3%B3digo%20{codigo}"


def uma_linha(t: str, n: int = 600) -> str:
    """A Meta recusa quebra de linha e espaço repetido dentro do modelo."""
    t = " ".join(str(t).split())
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0] + "…"


def _manda(cfg: Config, corpo: dict) -> None:
    r = requests.post(f"{cfg.zap_api}/{cfg.zap_id}/messages", json={"messaging_product": "whatsapp", **corpo}, headers={"Authorization": f"Bearer {cfg.zap_token}"}, timeout=20, allow_redirects=False)
    if r.status_code == 429 or r.status_code >= 500 or r.status_code in (401, 403):  # limite, queda ou chave: o problema não é o número
        raise requests.RequestException(f"WhatsApp respondeu {r.status_code}")
    if r.status_code != 200:
        raise Recusado(f"WhatsApp respondeu {r.status_code}")


def modelo(cfg: Config, nome: str, para: str, empresa: str, principal: str, resto: str, caminho: str) -> None:
    txt = lambda *v: [{"type": "text", "text": uma_linha(x)} for x in v]
    _manda(cfg, {"to": para, "type": "template", "template": {"name": nome, "language": {"code": "pt_BR"}, "components": [
        {"type": "body", "parameters": txt(empresa, principal, resto)},
        {"type": "button", "sub_type": "url", "index": "0", "parameters": txt(caminho.lstrip("/") or "hoje")}]}})  # fmt: skip


def texto(cfg: Config, para: str, t: str) -> None:
    _manda(cfg, {"to": para, "type": "text", "text": {"body": t}})


def assinado(cfg: Config, cabecalho: str, corpo: bytes) -> bool:
    certa = "sha256=" + hmac.new(cfg.zap_segredo.encode(), corpo, hashlib.sha256).hexdigest()
    return bool(cfg.zap_segredo) and hmac.compare_digest(certa.encode(), (cabecalho or "").encode())


def recebidas(corpo: dict) -> list[tuple[str, str]]:
    """(número, texto) de cada mensagem de texto do aviso da Meta."""
    out = []
    for e in corpo.get("entry") or []:
        for c in e.get("changes") or []:
            for m in (c.get("value") or {}).get("messages") or []:
                de, t = str(m.get("from") or ""), str((m.get("text") or {}).get("body") or (m.get("button") or {}).get("text") or "")
                if re.fullmatch(r"\d{8,15}", de) and t:
                    out.append((de, t[:500]))
    return out
