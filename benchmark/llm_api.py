"""Mede qualquer LLM com API compatível com a da OpenAI nas mesmas perguntas dos testes.

PAPERO_LLM_CHAVE=... python benchmark/llm_api.py ENTRADA.json SAIDA.json URL MODELO [preço de entrada] [preço de saída]
Preços em dólar por milhão de tokens; com eles, mostra o custo. A entrada é a de llm_local.py (habilitação)
ou a de filtro_alertas.py (alertas); a nota sai de `avaliar.py comparar` ou de `filtro_alertas.py medir`.
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from papero_licita.modelo_llm import ESQUEMA, ESQUEMA_ALERTA, pedir


def main(ent, saida, url, modelo, p_ent=0.0, p_sai=0.0):
    e = json.loads(Path(ent).read_text())
    esquema = ESQUEMA_ALERTA if "alerta" in e["pedidos"][0] else ESQUEMA

    def um(p):
        msg, t = "\n".join(json.dumps(c, ensure_ascii=False) for c in p["clausulas"]), time.time()
        for espera in (2, 10, 30, None):
            try:
                r = pedir(msg, url, modelo, os.environ.get("PAPERO_LLM_CHAVE", ""), e["sistema"], esquema)  # fmt: skip
                itens = json.loads(r["choices"][0]["message"]["content"])["itens"]
                break
            except Exception as erro:
                if espera is None:
                    print("falhou", p["lote"], p["n"], repr(erro)[:200])
                    return None
                time.sleep(espera)
        u = r.get("usage") or {}
        return {"lote": p["lote"], "n": p["n"], "entrada": u.get("prompt_tokens", 0), "saida": u.get("completion_tokens", 0),
                "segundos": round(time.time() - t, 2), "itens": itens}  # fmt: skip

    with ThreadPoolExecutor(4) as ex:
        rs = [r for r in ex.map(um, e["pedidos"]) if r]
    # resposta que faltou não entra: as notas recusam arquivo incompleto
    Path(saida).write_text(json.dumps({"modelo": modelo, "pensar": None, "sozinho": [], "respostas": rs}, ensure_ascii=False))
    ti, to = sum(r["entrada"] for r in rs), sum(r["saida"] for r in rs)
    seg = sorted(r["segundos"] for r in rs) or [0]
    print(f"{len(rs)} de {len(e['pedidos'])} respostas; {ti} tokens de entrada, {to} de saída; mediana {seg[len(seg) // 2]} s")
    print(f"custo US$ {(ti * float(p_ent) + to * float(p_sai)) / 1e6:.4f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
