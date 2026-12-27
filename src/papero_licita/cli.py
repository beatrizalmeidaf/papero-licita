"""papero-licita auditar PACOTE -o relatorio.md   (PACOTE: pasta, ZIP ou PDF)"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .habilitacao import analisar
from .modelo_llm import segunda_leitura
from .pacote import abrir
from .relatorio import markdown, montar
from .retificacao import substituidas


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="papero-licita")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("auditar", help="audita o pacote completo de uma licitação")
    a.add_argument("pacote", type=Path)
    a.add_argument("-o", "--saida", type=Path, default=Path("relatorio.md"), help=".md ou .json")
    a.add_argument(
        "--pncp", type=Path, help="JSON da contratação no PNCP (padrão: processo.json do pacote)"
    )
    a.add_argument("--ocr", action="store_true", help="OCR das páginas digitalizadas (Tesseract)")
    a.add_argument(
        "--llm",
        metavar="URL",
        help="segunda leitura num servidor compatível com OpenAI, ex.: http://localhost:8000/v1",
    )
    a.add_argument("--modelo", default="", help="nome do modelo no servidor")
    n = p.parse_args(argv)
    meta = n.pncp or (n.pacote / "processo.json" if n.pacote.is_dir() else None)
    pncp = json.loads(meta.read_text()) if meta and meta.exists() else None
    docs = abrir(n.pacote, ocr=n.ocr)
    velhas = substituidas(docs)
    atuais = [d for d in docs if d.nome not in velhas]
    r = analisar(atuais)
    if n.llm:
        print("segunda leitura:", segunda_leitura(r, atuais, n.llm, n.modelo))
    rel = montar(docs, pncp, r)
    n.saida.write_text(
        json.dumps(rel, ensure_ascii=False, indent=1, default=str)
        if n.saida.suffix == ".json"
        else markdown(rel),
        encoding="utf-8",
    )
    print(
        f"{n.saida}: {len(docs)} arquivos, {sum(e['situacao'] == 'exigido' for e in rel['exigencias'])} exigências, "
        f"{len(rel['contradicoes'])} possíveis contradições, {len(rel['retificacoes'])} comparações de versão, "
        f"{len(rel['nao_lido_com_seguranca'])} páginas/arquivos inseguros"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
