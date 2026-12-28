"""Configuração por variável de ambiente (ver implantacao/exemplo.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

MB = 1_000_000


@dataclass(frozen=True)
class Plano:
    nome: str
    preco: int  # reais por mês
    analises: int  # por mês; no teste, no total
    dias: int  # quanto tempo cada análise fica guardada
    link: str = ""  # link de pagamento
    cnpjs: int = 1  # empresas acompanhadas
    pessoas: int = 1  # quem entra na mesma conta
    api: bool = False  # chaves de acesso e webhook
    llm: bool = False  # alertas revistos por LLM, se houver um configurado


def _planos() -> dict[str, Plano]:
    e = os.environ.get
    com_llm = {p.strip() for p in e("PAPERO_LLM_PLANOS", "teste,escritorio,empresa").split(",") if p.strip()}
    com_api = {p.strip() for p in e("PAPERO_API_PLANOS", "teste,empresa").split(",") if p.strip()}
    planos = {
        "teste": Plano("Teste grátis", 0, int(e("PAPERO_TESTE_ANALISES", "3")), 30, cnpjs=1, pessoas=2),
        "individual": Plano("Individual", int(e("PAPERO_INDIVIDUAL_PRECO", "49")), int(e("PAPERO_INDIVIDUAL_ANALISES", "20")), 180, e("PAPERO_INDIVIDUAL_LINK", ""), cnpjs=1, pessoas=2),
        "escritorio": Plano("Escritório", int(e("PAPERO_ESCRITORIO_PRECO", "149")), int(e("PAPERO_ESCRITORIO_ANALISES", "100")), 365, e("PAPERO_ESCRITORIO_LINK", ""), cnpjs=5, pessoas=5),
        "empresa": Plano("Empresa", int(e("PAPERO_EMPRESA_PRECO", "299")), int(e("PAPERO_EMPRESA_ANALISES", "400")), 730, e("PAPERO_EMPRESA_LINK", ""), cnpjs=20, pessoas=20),
    }  # fmt: skip
    if com_llm - planos.keys():
        raise SystemExit("PAPERO_LLM_PLANOS tem plano desconhecido: " + ", ".join(sorted(com_llm - planos.keys())))  # fmt: skip
    if com_api - planos.keys():
        raise SystemExit("PAPERO_API_PLANOS tem plano desconhecido: " + ", ".join(sorted(com_api - planos.keys())))
    return {k: replace(p, llm=k in com_llm, api=k in com_api) for k, p in planos.items()}


@dataclass
class Config:
    dados: Path
    local: bool = False
    url: str = "http://127.0.0.1:8765"
    segredo: str = ""
    smtp: str = ""  # smtps://usuario:senha@servidor:465 ou smtp://…:587
    remetente: str = ""
    contato: str = ""
    responsavel: str = ""
    segredo_pagamento: str = ""  # whsec_… do Stripe
    portal: str = ""  # página do Stripe em que a pessoa cancela ou troca o cartão
    exemplos: tuple[str, ...] = ()  # contratações do PNCP mostradas sem login
    llm: str = ""
    modelo: str = ""
    simultaneas: int = 2
    memoria_mb: int = 4000
    ocr_paginas: int = 400  # páginas digitalizadas lidas por análise, no máximo; 0 desliga
    tempo_maximo: int = 600
    max_pacote: int = 200 * MB
    contratos: str = ""  # índice de contratos do PNCP; "nao" desliga
    contratos_desde: str = "2024-01-01"
    planos: dict[str, Plano] = field(default_factory=_planos)

    @property
    def https(self) -> bool:
        return self.url.startswith("https://")

    @classmethod
    def do_ambiente(cls) -> Config:
        e = os.environ.get
        c = cls(
            dados=Path(e("PAPERO_DADOS", "dados_web")),
            url=e("PAPERO_URL", "http://127.0.0.1:8765").rstrip("/"),
            segredo=e("PAPERO_SEGREDO", ""),
            smtp=e("PAPERO_SMTP", ""),
            remetente=e("PAPERO_REMETENTE", ""),
            contato=e("PAPERO_CONTATO", ""),
            responsavel=e("PAPERO_RESPONSAVEL", ""),
            segredo_pagamento=e("PAPERO_STRIPE_WEBHOOK", ""),
            portal=e("PAPERO_STRIPE_PORTAL", ""),
            exemplos=tuple(e("PAPERO_EXEMPLOS", "").split()),
            llm=e("PAPERO_LLM", ""),
            modelo=e("PAPERO_LLM_MODELO", ""),
            simultaneas=int(e("PAPERO_SIMULTANEAS", "2")),
            memoria_mb=int(e("PAPERO_MEMORIA_MB", "4000")),
            contratos=e("PAPERO_CONTRATOS", "") or str(Path(e("PAPERO_DADOS", "dados_web")) / "contratos.db"),
            contratos_desde=e("PAPERO_CONTRATOS_DESDE", "2024-01-01"),
            ocr_paginas=int(e("PAPERO_OCR_PAGINAS", "400")),
        )
        falta = [
            n
            for n, v in (
                ("PAPERO_SEGREDO (32 caracteres ou mais)", len(c.segredo) >= 32),
                ("PAPERO_SMTP", c.smtp), ("PAPERO_REMETENTE", c.remetente),
                ("PAPERO_CONTATO", c.contato), ("PAPERO_RESPONSAVEL", c.responsavel),
            )
            if not v
        ]  # fmt: skip
        if c.https and falta:
            raise SystemExit("faltam para abrir na internet: " + ", ".join(falta))
        if c.llm and not c.modelo:
            raise SystemExit("PAPERO_LLM está preenchido e PAPERO_LLM_MODELO não")
        if any(p.link for p in c.planos.values()) and not c.segredo_pagamento:
            raise SystemExit("há link de pagamento sem PAPERO_STRIPE_WEBHOOK: o plano pago não seria liberado")  # fmt: skip
        return c
