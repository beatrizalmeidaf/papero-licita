"""Razão social, cidade e endereço de um CNPJ, para o ofício já sair preenchido.

A Receita não tem consulta aberta para programas. A BrasilAPI republica o cadastro dela, sem senha. Só entram os
dados da empresa: sócios, telefone e e-mail ficam de fora. Sem resposta, a pessoa digita."""

from __future__ import annotations

import requests

FONTE = "https://brasilapi.com.br/api/cnpj/v1/"
MINUSCULAS = {"de", "da", "do", "das", "dos", "e"}


def nome_proprio(t: str) -> str:
    return " ".join(p if n and p in MINUSCULAS else p.capitalize() for n, p in enumerate(str(t or "").lower().split()))


def arrumar(d: dict) -> dict:
    """Do formato da Receita, em maiúsculas, para o que vai no papel."""
    t = lambda k: " ".join(str(d.get(k) or "").split())
    rua = nome_proprio(f"{t('descricao_tipo_de_logradouro')} {t('logradouro')}")
    n = t("numero")
    cep = t("cep").zfill(8) if t("cep").isdigit() else ""
    onde = [rua + (f", {n}" if rua and n else ""), nome_proprio(t("bairro")), f"CEP {cep[:5]}-{cep[5:]}" if cep.strip("0") else ""]
    return {"razao": t("razao_social")[:160], "cidade": nome_proprio(t("municipio"))[:80], "uf": t("uf")[:2].upper(), "endereco": ", ".join(x for x in onde if x)[:200],
            "atividades": [a for a in [t("cnae_fiscal_descricao")] + [" ".join(str(x.get("descricao") or "").split()) for x in d.get("cnaes_secundarios") or [] if isinstance(x, dict)] if a][:4]}


def buscar(cnpj: str, espera: float = 6) -> dict | None:
    d = None
    for _ in range(2):  # às vezes a primeira resposta demora ou falha
        try:
            r = requests.get(FONTE + cnpj, timeout=espera, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=False)
            if r.status_code == 200:
                d = r.json()
                break
        except (requests.RequestException, ValueError):
            pass
    return arrumar(d) if isinstance(d, dict) and d.get("razao_social") else None
