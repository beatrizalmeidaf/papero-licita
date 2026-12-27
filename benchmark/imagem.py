"""Desenha a imagem do benchmark do README (clara e escura). Os números são os de resultado_cego4.txt,
resultado_llm_qwen3-14b.txt e do julgamento de junho: mudou a medição, mude aqui.

python benchmark/imagem.py
"""

from pathlib import Path

PAINEIS = [
    ("Exigências encontradas", "do total que o edital pede", [
        ("Papero Licita", 91.2, True), ("LLM sozinho (Qwen3-14B)", 69.7, False), ("Busca por palavra (Ctrl+F)", 75.7, False)]),
    ("Acertos no que apontou", "dos itens marcados como exigidos", [
        ("Papero Licita", 96.2, True), ("LLM sozinho (Qwen3-14B)", 80.3, False), ("Busca por palavra (Ctrl+F)", 72.52, False)]),
    ("Alertas que procediam", "valores e prazos que não batem", [
        ("Papero Licita, só regras", 72.7, True), ("Papero Licita + revisão por IA", 83.3, True)]),
]  # fmt: skip
CORES = {
    "claro": dict(fundo="#ffffff", borda="#d9e0dc", tx="#0f1626", fraco="#56635d", verde="#0e7a55", cinza="#a9b4ae", trilho="#eef1ef", marca="#ffd02e"),
    "escuro": dict(fundo="#0f1513", borda="#2c3833", tx="#eef3f0", fraco="#a3b0aa", verde="#35b98a", cinza="#66736d", trilho="#1c2622", marca="#ffd02e"),
}  # fmt: skip
L, A, M = 1200, 500, 48
FONTE = "Inter,-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif"


def desenho(c: dict) -> str:
    o = []

    def t(x, y, s, tam, cor="tx", peso=400, ancora="start"):
        o.append(f'<text x="{x}" y="{y}" font-size="{tam}" font-weight="{peso}" fill="{c[cor]}" text-anchor="{ancora}">{s}</text>')  # fmt: skip

    o.append(f'<rect x="1" y="1" width="{L - 2}" height="{A - 2}" rx="18" fill="{c["fundo"]}" stroke="{c["borda"]}"/>')
    t(M, 76, "Acha 9 em cada 10 exigências do edital e acerta 96% do que aponta", 32, peso=700)
    t(M, 110, "Teste cego com editais reais do PNCP. O programa nunca tinha visto nenhum deles.", 18, "fraco")
    vao = 44
    w = (L - 2 * M - 2 * vao) / 3
    for k, (nome, sub, barras) in enumerate(PAINEIS):
        x = M + k * (w + vao)
        t(x, 172, nome, 21, peso=700)
        t(x, 196, sub, 15, "fraco")
        for i, (rotulo, v, nosso) in enumerate(barras):
            y = 236 + i * 66
            bw = (w - 76) * v / 100
            t(x, y, rotulo, 16, "tx" if nosso else "fraco", 600 if nosso else 400)
            o.append(f'<path d="M{x:.1f} {y + 11}h{w - 80:.1f}a4 4 0 0 1 4 4v14a4 4 0 0 1-4 4h-{w - 80:.1f}z" fill="{c["trilho"]}"/>')
            o.append(f'<path d="M{x:.1f} {y + 11}h{bw - 4:.1f}a4 4 0 0 1 4 4v14a4 4 0 0 1-4 4h-{bw - 4:.1f}z" fill="{c["verde" if nosso else "cinza"]}"/>')
            t(round(x + w, 1), y + 30, f"{v:.0f}%", 24, "tx" if nosso else "fraco", 700 if nosso else 500, "end")
    o.append(f'<path d="M{M} 430H{L - M}" stroke="{c["borda"]}"/>')
    t(M, 456, "Exigências: 16 editais de dezembro de 2026, 251 exigências, só a resposta “exigido”. Alertas: junho de 2026, 16 de 22 sem IA e 15 de 18 com Qwen3-14B.", 14, "fraco")
    t(M, 477, "Gabarito anotado por IA, ainda sem revisão de especialista. Qwen3-14B é um modelo aberto; modelos comerciais não foram testados.", 14, "fraco")
    alt = "Papero Licita: 91% das exigências encontradas e 96% de acerto. Qwen3-14B sozinho: 70% e 80%. Busca por palavra: 76% e 73%. Alertas que procediam: 73% só com regras, 83% com revisão por IA."
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {L} {A}" role="img" aria-label="{alt}" font-family="{FONTE}">{"".join(o)}</svg>\n'


if __name__ == "__main__":
    pasta = Path(__file__).resolve().parent.parent / "docs" / "imagens"
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, c in CORES.items():
        (pasta / f"benchmark-{nome}.svg").write_text(desenho(c), encoding="utf-8")
