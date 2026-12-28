"""O recorte do PNCP que a demonstração usa para procurar sem servidor: um arquivo por estado, sem nome de fornecedor.

python implantacao/recorte.py INDICE DESTINO
"""

import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from papero_licita import abertas, gestao, radar
from papero_licita.contratos import Indice

CORTE = 500  # letras do objeto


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
    return resumo


if __name__ == "__main__":
    r = recortar(sys.argv[1], Path(sys.argv[2]), date.today())
    print(r["contratos"], "contratos e", r["abertas"], "licitações abertas")
