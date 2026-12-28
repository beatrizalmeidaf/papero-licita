"""Roda as auditorias fora do processo do servidor, algumas de cada vez, e limpa o que venceu."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from .. import ocr, pncp
from .banco import Banco
from .config import Config

log = logging.getLogger("papero")


def titulo(rel: dict) -> str:
    if objeto := (rel.get("contratacao") or {}).get("objeto"):
        return re.sub(r"^\[[^\]]*\]\s*-\s*", "", objeto)  # "[Portal de Compras Públicas] - "
    ds = sorted(rel["documentos"], key=lambda d: (d["tipo"] != "edital", d["versao_antiga"]))
    nome = re.sub(r"^(\d\d_)+|\.\w{3,4}$", "", ds[0]["nome"].split("/")[-1]) if ds else ""
    return " ".join(nome.replace("_", " ").split()) or "Pacote sem nome"


class Fila:
    Esgotou = subprocess.TimeoutExpired

    def __init__(self, cfg: Config, banco: Banco):
        self.cfg, self.banco = cfg, banco
        self.pool = ThreadPoolExecutor(cfg.simultaneas, thread_name_prefix="auditoria")
        self.folhas = threading.Semaphore(4)
        self._fim = threading.Event()

    def pasta(self, i: str) -> Path:
        return self.cfg.dados / "analises" / i

    def comecar(self) -> None:
        for i in self.banco.na_fila():
            self.por(i)
        threading.Thread(target=self._faxina, daemon=True).start()

    def parar(self) -> None:
        self._fim.set()
        self.pool.shutdown(wait=False, cancel_futures=True)

    def por(self, i: str) -> None:
        self.pool.submit(self._auditar, i)

    def _roda(self, args: list[str], tempo: int) -> subprocess.CompletedProcess:
        amb = {k: v for k, v in os.environ.items() if not k.startswith("PAPERO_") or k == "PAPERO_LLM_CHAVE"}  # fmt: skip
        amb["PAPERO_LIMITE_MB"] = str(self.cfg.memoria_mb)
        # grupo próprio: no tempo esgotado caem também os processos que a leitura abriu
        p = subprocess.Popen([sys.executable, "-m", *args], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             text=True, env=amb, start_new_session=True)  # fmt: skip
        try:
            _, erro = p.communicate(timeout=tempo)
        except subprocess.TimeoutExpired:
            if hasattr(os, "killpg"):
                os.killpg(p.pid, 9)
            else:
                p.kill()
            p.communicate()
            raise
        return subprocess.CompletedProcess(args, p.returncode, "", erro)

    def _auditar(self, i: str) -> None:
        a = self.banco.analise(i)
        if not a or a["estado"] != "fila":
            return
        pasta = self.pasta(i)
        pacote = pasta / "pacote"
        contrato = a["endereco"].removeprefix("contrato:") if a["endereco"].startswith("contrato:") else ""
        self.banco.estado(i, "lendo")
        try:
            if contrato:
                if not any(pacote.iterdir()) and not pncp.baixar_contrato(contrato, pacote, self.cfg.max_pacote):
                    raise ValueError("esse contrato não tem arquivos publicados")
            elif a["endereco"] and not (pacote / "processo.json").exists() and not pncp.baixar(a["endereco"], pacote, self.cfg.max_pacote):
                raise ValueError("essa contratação não tem arquivos publicados")
            rel = self.ler(a, pacote, pasta)
            self.banco.estado(i, "pronta", nome=titulo(rel), resumo=resumir(rel))
        except subprocess.TimeoutExpired:
            self.banco.estado(i, "falhou", "o pacote passou do tempo limite de leitura")
        except (ValueError, requests.RequestException) as e:
            fala = str(e) if isinstance(e, ValueError) else "o PNCP não respondeu; tente de novo em alguns minutos"  # fmt: skip
            self.banco.estado(i, "falhou", fala)
        except Exception:
            log.exception("análise %s", i)
            self.banco.estado(i, "falhou", "erro inesperado na leitura")
        if not self.banco.analise(i):  # apagada enquanto era lida
            shutil.rmtree(pasta, ignore_errors=True)

    def ler(self, a: dict, pacote: Path, saida: Path) -> dict:
        """Lê um pacote, separa os PDFs em `saida` e devolve o relatório."""
        contrato = a["endereco"].startswith("contrato:")
        args = ["papero_licita.cli", "contrato" if contrato else "auditar", str(pacote), "-o", str(saida / "relatorio.json")]
        if self.cfg.ocr_paginas and ocr.disponivel():
            args += ["--ocr", str(self.cfg.ocr_paginas)]
        if self.cfg.llm and not contrato and self.banco.com_llm(a):
            args += ["--llm", self.cfg.llm, "--modelo", self.cfg.modelo]
        r = self._roda(args, self.cfg.tempo_maximo)
        if not r.returncode:
            r = self._roda(["papero_licita.web.folha", "separar", str(pacote), str(saida / "pdf")], 120)  # fmt: skip
        if r.returncode:
            log.error("análise %s falhou: %s", a["id"], r.stderr[-1500:])
            raise ValueError("não consegui ler este pacote")
        rel = json.loads((saida / "relatorio.json").read_text(encoding="utf-8"))
        if not any(d["clausulas"] for d in rel["documentos"]):
            raise ValueError("nenhum arquivo tinha texto legível")
        return rel

    def folha(self, i: str, n: str, pagina: int, caixa: list[float] | None) -> Path | None:
        pdf = self.pasta(i) / "pdf" / n
        marca = "_".join(f"{v:.0f}" for v in caixa) if caixa else "x"
        png = self.pasta(i) / "folhas" / f"{n}_{pagina}_{marca}.png"
        if not png.exists():
            png.parent.mkdir(exist_ok=True)
            extra = [",".join(map(str, caixa))] if caixa else []
            with self.folhas:
                try:
                    r = self._roda(["papero_licita.web.folha", "imagem", str(pdf), str(pagina), str(png), *extra], 40)  # fmt: skip
                except subprocess.TimeoutExpired:
                    return None
            if r.returncode:
                return None
        return png

    def marcado(self, i: str) -> Path | None:
        pasta = self.pasta(i)
        achou = lambda: next((p for p in (pasta / "marcado.pdf", pasta / "marcado.zip") if p.exists()), None)
        if not achou():
            with self.folhas:
                try:
                    self._roda(["papero_licita.web.folha", "marcar", str(pasta / "pdf"), str(pasta / "relatorio.json"), str(pasta)], 90)  # fmt: skip
                except subprocess.TimeoutExpired:
                    return None
        return achou()

    def remover(self, i: str) -> None:
        self.banco.apagar(i)
        shutil.rmtree(self.pasta(i), ignore_errors=True)

    def _faxina(self) -> None:
        while not self._fim.is_set():
            try:
                if not self.cfg.local:
                    for i in self.banco.vencidas():
                        self.remover(i)
            except Exception:
                log.exception("faxina")
            self._fim.wait(1800)


def resumir(rel: dict) -> dict:
    if rel.get("contrato"):  # os dados curtos que o painel mostra
        out = {r["assunto"]: r["dado"] for r in rel["regras"] if r["dado"]}
        base = next((r.get("data_base") for r in rel["regras"] if r["assunto"] == "reajuste"), "")
        return {"lido": True, **out, **({"data_base": base} if base else {})}
    exig = {e["tipo"] for e in rel["exigencias"] if e["situacao"] == "exigido"}
    c = rel.get("contratacao") or {}
    return {
        "tipos": sorted(exig - {"outro_documento", "sicaf"}), "pontos": sorted({r["assunto"] for r in rel.get("regras") or []} & {"visita", "amostra", "garantia_proposta", "garantia_contrato", "me_epp"}),
        "valor": (rel.get("fatos") or {}).get("valor_total", {}).get("valor") or c.get("valor"), "documentos": len(exig), "orgao": c.get("orgao", ""), "local": c.get("local", ""), "modalidade": c.get("modalidade", ""),
        "paginas": sum(d["paginas"] or 0 for d in rel["documentos"]), "sessao": (rel.get("fatos") or {}).get("sessao", {}).get("valor") or c.get("encerramento", ""),
        "propostas": str(c.get("encerramento") or "")[:10], "data_do_edital": bool((rel.get("fatos") or {}).get("sessao")),
        "divergencias": sum(x["nivel"] == "principal" and not x.get("provavel_ruido") for x in rel["contradicoes"]),
        "mudancas": sum(r["relevantes"] for r in rel["retificacoes"]),
    }  # fmt: skip
