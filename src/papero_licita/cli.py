"""papero-licita auditar PACOTE -o relatorio.md   (PACOTE: pasta, ZIP ou PDF)"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from .habilitacao import analisar
from .modelo_llm import filtrar_alertas, segunda_leitura
from .pacote import abrir
from .relatorio import markdown, montar
from .retificacao import substituidas
from .web.folha import limitar


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="papero-licita")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("auditar", help="audita o pacote completo de uma licitação")
    a.add_argument("pacote", type=Path)
    a.add_argument("-o", "--saida", type=Path, default=Path("relatorio.md"), help=".pdf, .md ou .json")
    a.add_argument(
        "--pncp", type=Path, help="JSON da contratação no PNCP (padrão: processo.json do pacote)"
    )
    a.add_argument("--ocr", nargs="?", type=int, const=400, default=0, metavar="PÁGINAS",
                   help="OCR das páginas digitalizadas (Tesseract), até este número (padrão: 400)")  # fmt: skip
    a.add_argument(
        "--llm",
        metavar="URL",
        help="filtra os alertas de contradição num servidor compatível com OpenAI, ex.: http://localhost:8000/v1",
    )
    a.add_argument("--modelo", default="", help="nome do modelo no servidor")
    a.add_argument(
        "--segunda-leitura", action="store_true",
        help="com --llm, procura também exigências omitidas (acha poucas e traz mais itens para revisar)",
    )  # fmt: skip
    i = sub.add_parser("interface", help="abre a interface no navegador, só neste computador")
    i.add_argument("--porta", type=int, default=8765)
    i.add_argument("--llm", metavar="URL", default="")
    i.add_argument("--modelo", default="")
    w = sub.add_parser("servidor", help="site com conta e planos; configuração em PAPERO_*")
    w.add_argument("--porta", type=int, default=8765)
    w.add_argument("--endereco", default="127.0.0.1")
    m = sub.add_parser("plano", help="muda o plano de uma conta do servidor (pagamento fora do Stripe)")
    m.add_argument("email")
    m.add_argument("plano", choices=("teste", "individual", "escritorio", "empresa"))
    m.add_argument("--dias", type=int, default=0, help="volta ao teste sozinho depois desse prazo (piloto)")
    k = sub.add_parser("visita", help="deixa pronta a consulta de CNPJs que você vai mostrar a um cliente")
    k.add_argument("cnpjs", nargs="+", metavar="CNPJ")
    sub.add_parser("copia", help="faz agora a cópia de segurança do dia")
    rs = sub.add_parser("restaurar", help="monta uma pasta de dados a partir de uma cópia de segurança")
    rs.add_argument("arquivo", type=Path)
    rs.add_argument("pasta", type=Path, help="pasta vazia ou nova")
    for nome, ajuda in (("contrato", "mostra onde um contrato assinado trata de prazo, reajuste, garantia e pagamento"), ("certidao", "lê tipo e validade de certidões"), ("atestado", "lê objeto, período e quantidades de um atestado"), ("convencao", "lê registro, vigência e aumento dos salários numa convenção coletiva"), ("planilha", "lê a parte da mão de obra na planilha de custos")):
        c = sub.add_parser(nome, help=ajuda)
        c.add_argument("pacote", type=Path)
        c.add_argument("-o", "--saida", type=Path, default=Path(nome + ".json"))
        c.add_argument("--ocr", nargs="?", type=int, const=100, default=0)
        if nome == "atestado":
            c.add_argument("--cnpj", default="", help="da empresa, para conferir")
    x = sub.add_parser("indice", help="lê do PNCP os contratos publicados entre duas datas")
    x.add_argument("arquivo", type=Path)
    x.add_argument("--de", required=True, help="AAAA-MM-DD")
    x.add_argument("--ate", required=True, help="AAAA-MM-DD")
    n = p.parse_args(argv)
    if n.cmd == "indice":
        from .contratos import Indice, coletar

        return min(coletar(Indice(n.arquivo), date.fromisoformat(n.de), date.fromisoformat(n.ate)), 1)
    if n.cmd in ("contrato", "certidao", "atestado", "convencao", "planilha"):
        limitar()
        docs = abrir(n.pacote, ocr=n.ocr)
        if n.cmd == "contrato":
            from .contrato_lido import montar as resumo

            r = resumo(docs)
        elif n.cmd == "atestado":
            from .atestados import ler_arquivo

            r = ler_arquivo(docs, n.cnpj)
        elif n.cmd in ("convencao", "planilha"):
            from . import repactuacao

            r = repactuacao.ler_convencao(docs) if n.cmd == "convencao" else repactuacao.ler_planilha(docs)
        else:
            from .gestao import ler_certidoes

            r = ler_certidoes(docs, date.today())
        n.saida.write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"{n.saida}: {len(docs)} arquivos")
        return 0
    if n.cmd != "auditar":
        try:
            from .web import servir
        except ImportError:
            p.error('instale com: pip install "papero-licita[web]"')
        return servir.comando(n)
    limitar()
    meta = n.pncp or (n.pacote / "processo.json" if n.pacote.is_dir() else None)
    pncp = json.loads(meta.read_text()) if meta and meta.exists() else None
    docs = abrir(n.pacote, ocr=n.ocr)
    velhas = substituidas(docs)
    atuais = [d for d in docs if d.nome not in velhas]
    r = analisar(atuais)
    if n.llm and n.segunda_leitura:
        print("segunda leitura:", segunda_leitura(r, atuais, n.llm, n.modelo))
    rel = montar(docs, pncp, r)
    if n.llm:
        print("filtro de alertas:", filtrar_alertas(rel["contradicoes"], n.llm, n.modelo))
    texto = json.dumps(rel, ensure_ascii=False, indent=1, default=str)
    if n.saida.suffix == ".pdf":
        from .relatorio_pdf import pdf

        n.saida.write_bytes(pdf(json.loads(texto)))
    else:
        n.saida.write_text(texto if n.saida.suffix == ".json" else markdown(rel), encoding="utf-8")
    print(
        f"{n.saida}: {len(docs)} arquivos, {sum(e['situacao'] == 'exigido' for e in rel['exigencias'])} exigências, "
        f"{len(rel['contradicoes'])} possíveis contradições, {len(rel['retificacoes'])} comparações de versão, "
        f"{len(rel['nao_lido_com_seguranca'])} páginas/arquivos inseguros"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
