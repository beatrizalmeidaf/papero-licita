"""O recorte do PNCP que a demonstração usa para procurar sem servidor: um arquivo por estado, sem nome de fornecedor.

python implantacao/recorte.py INDICE DESTINO
"""

import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from itertools import groupby
from pathlib import Path

from papero_licita import abertas, assunto, gestao, radar, raiox, ramo, vendas
from papero_licita.contratos import Indice

CORTE = 500  # letras do objeto


def por_cnpj(arquivo: str, destino: Path, hoje: date) -> int:
    """Os contratos em vigor de cada empresa, em mil arquivos pelo fim da raiz do CNPJ. Sem nome de fornecedor:
    quem consulta já tem o número. Os aditivos a página pega na hora, no PNCP."""
    destino.mkdir(parents=True)
    baldes: dict[str, dict[str, list]] = defaultdict(dict)
    n = 0
    with Indice(Path(arquivo)).abre() as b:
        ls = b.execute("select * from contratos where fim>=? and coalesce(receita,0)=0 order by substr(cnpj,1,8)", (hoje.isoformat(),))
        for raiz, grupo in groupby(map(dict, ls), key=lambda c: c["cnpj"][:8]):
            if cs := raiox.em_vigor(list(grupo), hoje):
                baldes[raiz[-3:]][raiz] = [[c["controle"], (c["orgao"] or "")[:90], gestao.encurtar(c["objeto"] or "", 110), c["valor"], c["assinatura"], c["inicio"], c["fim"], c["vezes"], int(raiox.mao_de_obra(c)), c["uf"], c["municipio"]] for c in cs]
                n += len(cs)
    for k in range(1000):
        (destino / f"{k:03}.json").write_text(json.dumps(baldes.get(f"{k:03}", {}), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return n


def regras(indice: Indice) -> dict:
    """As expressões e os pesos de assunto.py, raiox.py e vendas.py, para a página fazer a mesma conta."""
    indice.peso()
    vezes, n, _ = indice._peso
    return {"receita": vendas._RECEITA.pattern, "nao_receita": vendas._NAO_RECEITA.pattern, "mao": raiox._MAO.pattern, "comum": sorted(assunto.COMUM), "praxe": [p.pattern for p in assunto._PRAXE], "cauda": assunto._CAUDA.pattern, "fim": assunto._FIM.pattern,
            "parece": ramo.PARECE, "poucas": ramo.POUCAS, "estados": ramo.ESTADOS, "mostra": ramo.MOSTRA, "objetos": ramo.OBJETOS, "n": n, "vezes": {k: v for k, v in vezes.items() if v > 1}}  # fmt: skip


def recortar(arquivo: str, destino: Path, hoje: date) -> dict:
    indice, dia = Indice(Path(arquivo)), lambda n: (hoje + timedelta(n)).isoformat()
    destino.mkdir(parents=True)
    ficam: dict[str, list] = defaultdict(list)
    with indice.abre() as b:
        for r in b.execute("select controle, orgao_cnpj, orgao, municipio, uf, tipo, objeto, valor, inicio, fim, nome from contratos where fim between ? and ? and coalesce(receita,0)=0", (dia(radar.DE), dia(radar.ATE))):
            ini, fim = gestao.dia(r["inicio"]), gestao.dia(r["fim"])
            if r["uf"] and ini and (fim - ini).days >= 180 and gestao.eh_contrato(dict(r)):
                ficam["r-" + r["uf"]].append([r["controle"], r["orgao_cnpj"], r["orgao"], r["municipio"], (r["objeto"] or "")[:CORTE], r["valor"], r["inicio"], r["fim"]])
        for r in b.execute("select * from abertas where fim>?", (abertas.agora(),)):
            if r["uf"]:
                ficam["a-" + r["uf"]].append([r["controle"], r["orgao_cnpj"], r["orgao"], r["municipio"], r["objeto"][:CORTE], r["valor"], r["modalidade"], r["srp"], r["abre"], r["fim"], r["publicado"]])
    for nome, ls in ficam.items():
        (destino / f"{nome}.json").write_text(json.dumps(ls, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    soma = lambda p: sum(len(v) for k, v in ficam.items() if k.startswith(p))
    resumo = {"contratos": soma("r-"), "abertas": soma("a-"), "arquivos": sorted(ficam), "modalidades": abertas.MODALIDADES, "de": radar.DE, "ate": radar.ATE, "cobertura": abertas.cobertura(indice)}
    (destino / "indice.json").write_text(json.dumps(resumo, ensure_ascii=False), encoding="utf-8")
    (destino / "regras.json").write_text(json.dumps(regras(indice), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return resumo


if __name__ == "__main__":
    r = recortar(sys.argv[1], Path(sys.argv[2]), date.today())
    print(r["contratos"], "contratos e", r["abertas"], "licitações abertas")
