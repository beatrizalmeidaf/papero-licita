from __future__ import annotations

import smtplib
import ssl
import sys
from email.message import EmailMessage
from urllib.parse import unquote, urlparse

from .config import Config


def enviar_codigo(cfg: Config, email: str, codigo: str) -> None:
    m = EmailMessage()
    m["Subject"] = f"{codigo} é o seu código do Papero Licita"
    m["To"] = email
    m["From"] = cfg.remetente or "papero@localhost"
    m.set_content(
        f"Seu código de entrada: {codigo}\n\nEle vale por 10 minutos e só pode ser usado uma vez.\n"
        "Se você não pediu, ignore esta mensagem.\n"
    )
    if not cfg.smtp:  # só acontece fora da internet: config.py exige SMTP com https
        print(f"[sem SMTP] código de {email}: {codigo}", file=sys.stderr, flush=True)
        return
    u = urlparse(cfg.smtp)
    seguro = ssl.create_default_context()
    if u.scheme == "smtps":
        s = smtplib.SMTP_SSL(u.hostname, u.port or 465, timeout=20, context=seguro)
    else:
        s = smtplib.SMTP(u.hostname, u.port or 587, timeout=20)
        s.starttls(context=seguro)
    with s:
        if u.username:
            s.login(unquote(u.username), unquote(u.password or ""))
        s.send_message(m)
