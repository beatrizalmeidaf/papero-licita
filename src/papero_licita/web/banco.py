"""SQLite: contas, códigos de entrada, sessões e análises. Código e sessão ficam só como hash."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import Plano

ESQUEMA = """
create table if not exists usuarios(
  id integer primary key, publico text unique not null, email text unique not null, criado real not null,
  plano text not null default 'teste', cliente text, assinatura text, usadas_antes integer not null default 0, plano_desde real not null default 0);
create table if not exists codigos(email text primary key, hash text not null, expira real not null, erros integer not null);
create table if not exists sessoes(hash text primary key, usuario integer not null references usuarios on delete cascade, expira real not null);
create table if not exists analises(
  id text primary key, usuario integer references usuarios on delete cascade, nome text not null, criado real not null,
  iniciada real, estado text not null, endereco text not null default '', erro text not null default '',
  marcas text not null default '{}', resumo text not null default '{}');
create index if not exists analises_usuario on analises(usuario, criado);
create table if not exists apagados(hash text primary key, usadas integer not null);
"""
BRASILIA = timezone(timedelta(hours=-3))
CODIGO_VALE, SESSAO_VALE, MAX_ERROS = 600, 30 * 86400, 5
OCUPAM = "('fila','lendo','pronta','apagada')"  # estados que gastam uma análise


def inicio_do_mes(agora: float) -> float:
    d = datetime.fromtimestamp(agora, BRASILIA)
    return d.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


class SemSaldo(Exception):
    pass


class Banco:
    def __init__(self, arquivo: Path, segredo: str, planos: dict[str, Plano]):
        self.arquivo, self.planos = arquivo, planos
        self._chave = (segredo or "local").encode()
        b = sqlite3.connect(arquivo, timeout=15)
        b.execute("pragma journal_mode=wal")
        b.executescript(ESQUEMA)
        if "plano_ate" not in {r[1] for r in b.execute("pragma table_info(usuarios)")}:
            b.execute("alter table usuarios add column plano_ate real not null default 0")  # fim do piloto; 0 não vence
        b.close()

    @contextmanager
    def ler(self):
        """Só leitura: não espera quem está gravando."""
        b = sqlite3.connect(self.arquivo, timeout=15, isolation_level=None)
        b.row_factory = sqlite3.Row
        try:
            b.execute("pragma query_only=on")
            b.execute("begin")
            yield b
        finally:
            b.close()

    @contextmanager
    def abre(self):
        b = sqlite3.connect(self.arquivo, timeout=15, isolation_level=None)
        b.row_factory = sqlite3.Row
        b.execute("pragma synchronous=normal")
        b.execute("pragma foreign_keys=on")
        try:
            b.execute("begin immediate")
            yield b
            if b.in_transaction:
                b.execute("commit")
        except BaseException:
            if b.in_transaction:
                b.execute("rollback")
            raise
        finally:
            b.close()

    def _hash(self, texto: str) -> str:
        return hmac.new(self._chave, texto.encode(), hashlib.sha256).hexdigest()

    # --- entrada
    def novo_codigo(self, email: str) -> str:
        codigo = f"{secrets.randbelow(10**6):06}"
        with self.abre() as b:
            b.execute(
                "insert or replace into codigos values(?,?,?,0)",
                (email, self._hash(email + codigo), time.time() + CODIGO_VALE),
            )
        return codigo

    def entrar(self, email: str, codigo: str) -> str | None:
        """Confere o código (uma vez só, cinco tentativas) e devolve a sessão nova."""
        agora = time.time()
        with self.abre() as b:
            c = b.execute("select * from codigos where email=?", (email,)).fetchone()
            if not c or c["expira"] < agora or c["erros"] >= MAX_ERROS:
                return None
            if not hmac.compare_digest(c["hash"], self._hash(email + codigo)):
                b.execute("update codigos set erros=erros+1 where email=?", (email,))
                return None
            b.execute("delete from codigos where email=?", (email,))
            u = b.execute("select id from usuarios where email=?", (email,)).fetchone()
            if u:
                uid = u["id"]
            else:
                a = b.execute("select usadas from apagados where hash=?", (self._hash(email),)).fetchone()  # fmt: skip
                uid = b.execute(
                    "insert into usuarios(publico,email,criado,usadas_antes) values(?,?,?,?)",
                    (secrets.token_urlsafe(12), email, agora, a["usadas"] if a else 0),
                ).lastrowid
            return self._sessao(b, uid)

    def _sessao(self, b, uid: int) -> str:
        s = secrets.token_urlsafe(32)
        b.execute("insert into sessoes values(?,?,?)", (self._hash(s), uid, time.time() + SESSAO_VALE))  # fmt: skip
        return s

    def usuario(self, sessao: str) -> dict | None:
        with self.ler() as b:
            u = b.execute(
                "select u.* from usuarios u join sessoes s on s.usuario=u.id where s.hash=? and s.expira>?",
                (self._hash(sessao), time.time()),
            ).fetchone()
            return dict(u) if u else None

    def sair(self, sessao: str) -> None:
        with self.abre() as b:
            b.execute("delete from sessoes where hash=?", (self._hash(sessao),))

    def usuario_local(self) -> dict:
        with self.abre() as b:
            b.execute("insert or ignore into usuarios(publico,email,criado,plano) values('local','local',?,'local')", (time.time(),))  # fmt: skip
            return dict(b.execute("select * from usuarios where email='local'").fetchone())

    def apagar_conta(self, uid: int) -> list[str]:
        """Apaga tudo e devolve as pastas a remover. Guarda só um hash do e-mail com o total de
        análises usadas, para o teste grátis não recomeçar."""
        with self.abre() as b:
            u = b.execute("select * from usuarios where id=?", (uid,)).fetchone()
            total = b.execute(f"select count(*) from analises where usuario=? and estado in {OCUPAM} and endereco not like 'contrato:%'", (uid,)).fetchone()[0]  # fmt: skip
            ids = [r["id"] for r in b.execute("select id from analises where usuario=?", (uid,))]
            b.execute("insert or replace into apagados values(?,?)", (self._hash(u["email"]), total + u["usadas_antes"]))  # fmt: skip
            b.execute("delete from codigos where email=?", (u["email"],))
            b.execute("update usuarios set conta_de=null where conta_de=?", (uid,))
            b.execute("delete from equipe where email=?", (u["email"],))
            b.execute("delete from usuarios where id=?", (uid,))
            return ids

    # --- planos
    def uso(self, u: dict, b=None) -> dict:
        if u["plano"] == "local":
            return {"plano": "local", "usadas": 0, "total": None}
        if b is None:
            with self.abre() as b2:
                return self.uso(u, b2)
        p = self.planos.get(u["plano"], self.planos["teste"])
        teste = p is self.planos["teste"]
        desde = 0.0 if teste else max(inicio_do_mes(time.time()), u["plano_desde"])
        n = b.execute(
            f"select count(*) from analises where usuario=? and iniciada>=? and estado in {OCUPAM} and endereco not like 'contrato:%'", (u["id"], desde)
        ).fetchone()[0]  # fmt: skip
        return {"plano": u["plano"], "usadas": n + (u["usadas_antes"] if teste else 0), "total": p.analises}  # fmt: skip

    def mudar_plano(self, plano: str, *, email="", publico="", assinatura="", cliente="", dias: int = 0) -> bool:
        """`dias`: o plano acaba sozinho depois desse prazo (piloto). Sem ele, não vence."""
        if plano not in self.planos:
            raise ValueError("plano desconhecido")
        with self.abre() as b:
            n = b.execute(
                "update usuarios set plano_desde=case when plano=? then plano_desde else ? end, plano=?, plano_ate=?, assinatura=?, cliente=coalesce(nullif(?,''),cliente) where (email=? and ?<>'') or (publico=? and ?<>'')",
                (plano, time.time(), plano, time.time() + dias * 86400 if dias else 0, assinatura or None, cliente, email, email, publico, publico),
            ).rowcount  # fmt: skip
            return n > 0

    def encerrar_pilotos(self) -> int:
        """O piloto que venceu volta ao teste. Quem assinou no meio não tem prazo."""
        with self.abre() as b:
            return b.execute("update usuarios set plano='teste', plano_ate=0 where plano_ate>0 and plano_ate<?", (time.time(),)).rowcount

    def situacao_assinatura(self, assinatura: str, ativa: bool) -> None:
        """Assinatura encerrada volta ao teste. Só vale para a assinatura atual da conta."""
        if not ativa:
            with self.abre() as b:
                b.execute("update usuarios set plano='teste', assinatura=null where assinatura=?", (assinatura,))  # fmt: skip

    # --- análises
    def nova(self, uid: int | None, nome: str) -> str:
        i = secrets.token_urlsafe(12)
        with self.abre() as b:
            b.execute(
                "insert into analises(id,usuario,nome,criado,estado) values(?,?,?,?,'recebendo')",
                (i, uid, nome[:200], time.time()),
            )
        return i

    def enviando(self, uid: int) -> list[str]:
        with self.ler() as b:
            return [r["id"] for r in b.execute("select id from analises where usuario=? and estado='recebendo' order by criado", (uid,))]  # fmt: skip

    def iniciar(self, i: str, u: dict | None, endereco: str = "") -> bool:
        """Põe na fila e gasta uma análise do plano, na mesma transação."""
        with self.abre() as b:
            if u is not None:
                s = self.uso(u, b)
                if s["total"] is not None and s["usadas"] >= s["total"]:
                    raise SemSaldo
            return b.execute(
                "update analises set estado='fila', iniciada=?, endereco=? where id=? and estado='recebendo'",
                (time.time(), endereco, i),
            ).rowcount > 0  # fmt: skip

    def estado(self, i: str, estado: str, erro: str = "", **campos) -> None:
        with self.abre() as b:
            b.execute("update analises set estado=?, erro=? where id=? and estado<>'apagada'", (estado, erro[:300], i))  # fmt: skip
            if campos:
                b.execute("update analises set nome=?, resumo=? where id=? and estado<>'apagada'",
                          (campos["nome"] if len(campos["nome"]) <= 200 else campos["nome"][:200].rsplit(" ", 1)[0] + "…", json.dumps(campos["resumo"], ensure_ascii=False), i))  # fmt: skip

    def analise(self, i: str) -> dict | None:
        with self.ler() as b:
            a = b.execute("select * from analises where id=? and estado<>'apagada'", (i,)).fetchone()
            return dict(a) if a else None

    def com_llm(self, a: dict) -> bool:
        """O plano de quem pediu a análise inclui a revisão dos alertas por LLM."""
        with self.ler() as b:
            u = b.execute("select plano from usuarios where id=?", (a["usuario"],)).fetchone()
        return bool(u) and (u["plano"] == "local" or self.planos.get(u["plano"], self.planos["teste"]).llm)  # fmt: skip

    def lista(self, uid: int) -> list[dict]:
        with self.ler() as b:
            return [
                dict(a) for a in b.execute(
                    "select * from analises where usuario=? and estado not in ('apagada','recebendo') and endereco not like 'contrato:%' order by criado desc limit 500", (uid,))
            ]  # fmt: skip

    def marcar(self, i: str, marcas: dict) -> None:
        with self.abre() as b:
            b.execute("update analises set marcas=? where id=?", (json.dumps(marcas), i))

    def apagar(self, i: str) -> None:
        """A linha fica, vazia, porque a análise já foi usada; a que não rodou some."""
        with self.abre() as b:
            b.execute("delete from analises where id=? and (estado in ('recebendo','falhou') or endereco like 'contrato:%')", (i,))
            b.execute("delete from mesa where analise=?", (i,))
            b.execute("update analises set estado='apagada', nome='', endereco='', erro='', marcas='{}', resumo='{}' where id=?", (i,))  # fmt: skip

    def na_fila(self) -> list[str]:
        with self.abre() as b:
            b.execute("update analises set estado='fila' where estado='lendo'")
            return [r["id"] for r in b.execute("select id from analises where estado='fila' order by iniciada")]  # fmt: skip

    def vencidas(self) -> list[str]:
        """Análises além do prazo do plano e envios abandonados há mais de uma hora."""
        agora = time.time()
        with self.abre() as b:
            b.execute("delete from sessoes where expira<?", (agora,))
            b.execute("delete from codigos where expira<?", (agora,))
            out = [r["id"] for r in b.execute("select id from analises where estado='recebendo' and criado<?", (agora - 3600,))]  # fmt: skip
            for nome, p in self.planos.items():
                out += [r["id"] for r in b.execute(
                    "select a.id from analises a join usuarios u on u.id=a.usuario where u.plano=? and a.estado in ('pronta','falhou') and a.endereco not like 'contrato:%' and a.criado<?",
                    (nome, agora - p.dias * 86400))]  # fmt: skip
            return out


def email_valido(t: str) -> str | None:
    t = t.strip().lower()
    ok = len(t) <= 200 and re.fullmatch(r"[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)+", t)
    return t if ok else None
