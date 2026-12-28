"""Integração com outros sistemas: chaves de acesso, consulta em /api/v1 e aviso por webhook."""

from __future__ import annotations

import csv
import hashlib
import hmac
import http.client
import io
import ipaddress
import json
import logging
import re
import secrets
import socket
import ssl
import time
from urllib.parse import urlsplit

from .banco import Banco

log = logging.getLogger("papero")
ESQUEMA = """
create table if not exists chaves(id text primary key, conta integer not null references usuarios on delete cascade, nome text not null, hash text unique not null,
  fim_ text not null, escreve integer not null default 0, criado real not null, quem text not null, usada real);
create table if not exists ganchos(conta integer primary key references usuarios on delete cascade, url text not null, segredo text not null, ultimo integer not null default 0,
  desde_erro real, erro text not null default '', entregue real);
"""  # fmt: skip
PREFIXO = "papero_"
MAX_CHAVES = 20
DESISTE = 3 * 86400  # três dias sem conseguir entregar desligam o webhook


def _hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


class Integra:
    def __init__(self, banco: Banco):
        self.banco = banco
        with banco.abre() as b:
            for q in filter(str.strip, ESQUEMA.split(";")):
                b.execute(q)

    # --- chaves: só o hash fica guardado
    def nova(self, conta: int, nome: str, escreve: bool, quem: str) -> str | None:
        chave = PREFIXO + secrets.token_urlsafe(32)
        with self.banco.abre() as b:
            if b.execute("select count(*) from chaves where conta=?", (conta,)).fetchone()[0] >= MAX_CHAVES:
                return None
            b.execute("insert into chaves values(?,?,?,?,?,?,?,?,null)", (secrets.token_urlsafe(9), conta, nome, _hash(chave), chave[-4:], int(escreve), time.time(), quem))
        return chave

    def chaves(self, conta: int) -> list[dict]:
        with self.banco.abre() as b:
            return [dict(r) for r in b.execute("select id, nome, fim_ fim, escreve, criado, quem, usada from chaves where conta=? order by criado", (conta,))]

    def apagar(self, conta: int, i: str) -> str | None:
        with self.banco.abre() as b:
            r = b.execute("select nome from chaves where id=? and conta=?", (i, conta)).fetchone()
            b.execute("delete from chaves where id=? and conta=?", (i, conta))
        return r and r["nome"]

    def de_quem(self, chave: str) -> dict | None:
        """A conta dona da chave, já com o que a chave pode fazer."""
        if not chave.startswith(PREFIXO):
            return None
        with self.banco.abre() as b:
            r = b.execute("select c.id chave, c.nome chave_nome, c.escreve, c.usada, u.* from chaves c join usuarios u on u.id=c.conta where c.hash=?", (_hash(chave),)).fetchone()
            if r and time.time() - (r["usada"] or 0) > 300:
                b.execute("update chaves set usada=? where id=?", (time.time(), r["chave"]))
        return dict(r) if r else None

    # --- webhook
    def gancho(self, conta: int) -> dict | None:
        with self.banco.abre() as b:
            r = b.execute("select url, segredo, erro, desde_erro, entregue from ganchos where conta=?", (conta,)).fetchone()
        return dict(r) if r else None

    def ligar(self, conta: int, url: str, segredo: str) -> None:
        """Endereço novo, segredo novo. Avisos antigos não são reenviados."""
        with self.banco.abre() as b:
            ult = b.execute("select coalesce(max(id),0) from avisos where conta=?", (conta,)).fetchone()[0]
            b.execute("insert or replace into ganchos(conta,url,segredo,ultimo) values(?,?,?,?)", (conta, url, segredo, ult))

    def desligar(self, conta: int) -> None:
        with self.banco.abre() as b:
            b.execute("delete from ganchos where conta=?", (conta,))

    def entregar(self, site: str) -> None:
        """Em ordem, um por um. Parou num erro, tenta de novo na próxima ronda, do mesmo ponto."""
        with self.banco.abre() as b:
            gs = [dict(r) for r in b.execute("select * from ganchos")]
        for g in gs:
            with self.banco.abre() as b:
                novos = [dict(r) for r in b.execute("select id, chave, criado, nivel, titulo, texto, link, empresa from avisos where conta=? and id>? order by id limit 50", (g["conta"], g["ultimo"]))]
            for a in novos:
                try:
                    enviar(g["url"], g["segredo"], evento(a, site))
                except EnvioFalhou as e:
                    if g["desde_erro"] and time.time() - g["desde_erro"] > DESISTE:
                        self.desligar(g["conta"])
                        with self.banco.abre() as b:
                            b.execute("insert or ignore into avisos(conta,chave,criado,nivel,titulo,texto,link) values(?,?,?,?,?,?,?)",
                                      (g["conta"], f"gancho:{int(time.time())}", time.time(), "atento", "A integração por webhook foi desligada", f"O endereço não aceitou as entregas por três dias ({e}).", "/integracao"))  # fmt: skip
                    else:
                        with self.banco.abre() as b:
                            b.execute("update ganchos set erro=?, desde_erro=coalesce(desde_erro,?) where conta=? and url=?", (str(e)[:200], time.time(), g["conta"], g["url"]))
                    break
                with self.banco.abre() as b:
                    b.execute("update ganchos set ultimo=?, erro='', desde_erro=null, entregue=? where conta=? and url=?", (a["id"], time.time(), g["conta"], g["url"]))


TIPOS = {"mudou": "licitacao.mudou", "termo": "contrato.aditivo", "novas": "licitacoes.novas"}


def evento(a: dict, site: str) -> dict:
    return {"id": a["id"], "tipo": TIPOS.get(a["chave"].split(":")[0], "prazo"), "quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(a["criado"])), "nivel": a["nivel"],
            "titulo": a["titulo"], "texto": a["texto"], "empresa": a["empresa"], "endereco": site + a["link"]}  # fmt: skip


class EnvioFalhou(Exception):
    pass


def url_valida(url: str) -> str | None:
    """Só https na porta padrão, sem usuário no endereço."""
    try:
        u = urlsplit(url.strip())
        ok = u.scheme == "https" and u.hostname and u.port in (None, 443) and not u.username and "." in u.hostname and len(url) <= 500 and url.isascii() and not re.search(r"\s", url.strip())
    except ValueError:
        return None
    return url.strip() if ok else None


def ip_publico(host: str) -> str:
    """O endereço de rede a usar. Nome que aponta para dentro (rede local, a própria máquina, nuvem) é recusado."""
    try:
        ips = [ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    except (OSError, ValueError) as e:
        raise EnvioFalhou("endereço não encontrado") from e
    if not ips or any(not ip.is_global or ip.is_multicast or getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None) for ip in ips):
        raise EnvioFalhou("o endereço não é público")
    return str(ips[0])


class _Conexao(http.client.HTTPSConnection):
    """Conecta no IP já conferido, para o nome não mudar de lugar entre a conferência e o envio."""

    def __init__(self, host: str, ip: str):
        super().__init__(host, 443, timeout=10, context=ssl.create_default_context())
        self._ip = ip

    def connect(self) -> None:
        self.sock = self._context.wrap_socket(socket.create_connection((self._ip, 443), self.timeout), server_hostname=self.host)


def assinar(segredo: str, corpo: bytes, t: int) -> str:
    return f"t={t},v1=" + hmac.new(segredo.encode(), str(t).encode() + b"." + corpo, hashlib.sha256).hexdigest()


def enviar(url: str, segredo: str, dados: dict) -> None:
    """Um POST assinado. Qualquer resposta 2xx vale; redirecionamento não é seguido."""
    u = urlsplit(url)
    corpo = json.dumps(dados, ensure_ascii=False).encode()
    c = _Conexao(u.hostname, ip_publico(u.hostname))
    try:
        c.request("POST", (u.path or "/") + ("?" + u.query if u.query else ""), corpo,
                  {"Content-Type": "application/json", "User-Agent": "papero-licita", "X-Papero-Assinatura": assinar(segredo, corpo, int(time.time()))})  # fmt: skip
        s = c.getresponse().status
    except (OSError, http.client.HTTPException) as e:
        raise EnvioFalhou("não respondeu") from e
    finally:
        c.close()
    if not 200 <= s < 300:
        raise EnvioFalhou(f"respondeu {s}")


# --- formato da consulta: campos planos e estáveis, iguais em JSON e em CSV
def planilha(linhas: list[dict], campos: list[str]) -> str:
    def cel(v) -> str:
        if isinstance(v, list):
            v = "; ".join(map(str, v))
        v = "" if v is None else "sim" if v is True else "não" if v is False else str(v)
        return "'" + v if re.match(r"[=+\-@\t\r]", v) and not re.fullmatch(r"-?[\d.]+", v) else v

    f = io.StringIO()
    w = csv.writer(f)
    w.writerow(campos)
    w.writerows([cel(x.get(k)) for k in campos] for x in linhas)
    return "\ufeff" + f.getvalue()
