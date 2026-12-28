from __future__ import annotations

import smtplib
import ssl
import sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from urllib.parse import unquote, urlparse

from .config import Config


def enviar_codigo(cfg: Config, email: str, codigo: str) -> None:
    m = EmailMessage()
    m["Subject"] = f"{codigo} é o seu código do Papero Licita"
    m.set_content(
        f"Seu código de entrada: {codigo}\n\nEle vale por 10 minutos e só pode ser usado uma vez.\n"
        "Se você não pediu, ignore esta mensagem.\n"
    )
    _enviar(cfg, email, m, f"código de {email}: {codigo}")


def enviar_relatorio(cfg: Config, email: str, nome: str, pdf: bytes) -> None:
    nome = " ".join(nome.split())  # quebra de linha não pode entrar no cabeçalho
    m = EmailMessage()
    m["Subject"] = "Relatório: " + (nome if len(nome) <= 90 else nome[:90].rstrip() + "…")
    m.set_content(
        f"O relatório desta licitação está em anexo:\n{nome}\n\n"
        "Ele aponta onde olhar e não substitui a leitura do edital.\n\nPapero Licita\n"
    )
    m.add_attachment(pdf, maintype="application", subtype="pdf", filename="relatorio.pdf")
    _enviar(cfg, email, m, f"relatório para {email}: {len(pdf)} bytes")


def enviar_avisos(cfg: Config, email: str, avisos: list[dict]) -> None:
    """O que precisa de alguém, com o endereço de cada item. Nunca vai com lista vazia."""
    m = EmailMessage()
    um = avisos[0]["titulo"] if len(avisos) == 1 else f"{len(avisos)} avisos sobre seus contratos e licitações"
    um = " ".join(um.split())
    m["Subject"] = um if len(um) <= 110 else um[:110].rstrip() + "…"
    partes = [f"{a['titulo']}\n{a['texto']}\n{cfg.url}{a['link']}" for a in avisos[:40]]
    if len(avisos) > 40:
        partes.append(f"E mais {len(avisos) - 40} em {cfg.url}")
    m.set_content("\n\n".join(partes) + f"\n\n--\nConfira sempre a publicação oficial. Para não receber estes avisos: {cfg.url}/conta\n")
    _enviar(cfg, email, m, f"avisos para {email}: {len(avisos)}")


def enviar_interesse(cfg: Config, d: dict) -> None:
    """O pedido de contato deixado na página, para quem vende."""
    m = EmailMessage()
    m["Subject"] = "Pedido de contato: " + " ".join(d["nome"].split())[:80]
    m.set_content(f"Nome: {d['nome']}\nContato: {d['contato']}\nCNPJ: {d['cnpj'] or 'não informado'}\n\n{d['recado']}\n")
    _enviar(cfg, cfg.contato, m, "pedido de contato")


def enviar_convite(cfg: Config, email: str, de: str) -> None:
    m = EmailMessage()
    m["Subject"] = "Convite para o Papero Licita"
    m.set_content(f"{de} convidou você para acompanhar os contratos e licitações da empresa no Papero Licita.\n\n"
                  f"Entre com este e-mail em {cfg.url}/entrar e aceite o convite em Conta.\nSe não conhece quem convidou, ignore.\n")  # fmt: skip
    _enviar(cfg, email, m, f"convite para {email}")


def _enviar(cfg: Config, email: str, m: EmailMessage, resumo: str) -> None:
    m["To"] = email
    m["From"] = cfg.remetente or "papero@localhost"
    m["Date"] = formatdate()
    m["Message-ID"] = make_msgid(domain=urlparse(cfg.url).hostname)
    if not cfg.smtp:  # só acontece fora da internet: config.py exige SMTP com https
        print(f"[sem SMTP] {resumo}", file=sys.stderr, flush=True)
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
