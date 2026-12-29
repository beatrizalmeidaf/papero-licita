"""Cópia de segurança diária: o banco, os documentos enviados e as análises, em um arquivo por dia.

O índice do PNCP fica de fora, porque se refaz sozinho. `papero-licita restaurar ARQUIVO PASTA` monta uma pasta de dados nova."""

from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
import time
from contextlib import closing
from datetime import date
from pathlib import Path

from .config import Config

GUARDA = 14  # dias
PASTAS = ("atestados", "analises")
NOME = re.compile(r"papero-\d{4}-\d\d-\d\d\.tar\.gz")
log = logging.getLogger("papero")


def do_dia(cfg: Config, hoje: date) -> Path | None:
    """Faz a cópia se a de hoje ainda não existe, confere, manda à segunda pasta e apaga as antigas."""
    pasta = cfg.dados / "copias"
    arq = pasta / f"papero-{hoje}.tar.gz"
    if not arq.exists():
        pasta.mkdir(mode=0o700, parents=True, exist_ok=True)
        fazer(cfg.dados, arq)
        log.info("cópia de segurança: %s, %.1f MB", arq.name, arq.stat().st_size / 1e6)
    limpar(pasta)
    if not cfg.copias:
        return arq
    fora = Path(cfg.copias)
    if not fora.is_dir():  # pasta de rede desmontada: criar aqui gravaria no mesmo disco, sem ninguém saber
        log.error("cópia de segurança: a pasta %s não está montada", fora)
        return arq
    if not (fora / arq.name).exists():
        parte = fora / (arq.name + ".parte")
        shutil.copyfile(arq, parte)
        os.chmod(parte, 0o600)
        parte.replace(fora / arq.name)
    limpar(fora)
    return arq


def limpar(pasta: Path) -> None:
    for p in sorted(p for p in pasta.iterdir() if NOME.fullmatch(p.name))[:-GUARDA]:
        p.unlink(missing_ok=True)


def fazer(dados: Path, arq: Path) -> None:
    with tempfile.TemporaryDirectory(dir=arq.parent) as t:
        banco = Path(t) / "papero.db"
        with closing(sqlite3.connect(dados / "papero.db")) as de, closing(sqlite3.connect(banco)) as para:
            de.backup(para)  # cópia coerente com o site no ar
            if para.execute("pragma integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("a cópia do banco saiu com defeito")
        nova = Path(t) / "novo.tar.gz"
        os.close(os.open(nova, os.O_CREAT | os.O_WRONLY, 0o600))
        with tarfile.open(nova, "w:gz", compresslevel=3) as z:
            z.add(banco, "papero.db")
            for p in PASTAS:
                if (dados / p).is_dir():
                    z.add(dados / p, p, filter=lambda i: None if "/nova/" in i.name + "/" or not (i.isreg() or i.isdir()) else i)
        with tarfile.open(nova) as z:  # lê até o fim: arquivo cortado dá erro aqui, não no dia em que precisar
            for _ in z:
                pass
        nova.replace(arq)


def restaurar(arq: Path, dados: Path) -> dict:
    """Monta `dados` a partir da cópia. Não escreve por cima de nada."""
    if dados.exists() and any(dados.iterdir()):
        raise SystemExit(f"{dados} já tem arquivos: escolha uma pasta vazia")
    dados.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tarfile.open(arq) as z:
        z.extractall(dados, filter="data")
    with closing(sqlite3.connect(dados / "papero.db")) as b:
        if b.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise SystemExit("o banco desta cópia está com defeito: use a do dia anterior")
        conta = lambda t: b.execute(f"select count(*) from {t}").fetchone()[0]
        return {"contas": conta("usuarios"), "empresas": conta("empresas"), "analises": conta("analises"), "quando": time.strftime("%d/%m/%Y", time.localtime(arq.stat().st_mtime))}


