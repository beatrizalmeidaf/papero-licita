"""Grava o vídeo do README e da página, a partir da demonstração aberta num endereço local.

python implantacao/video.py http://127.0.0.1:8765/papero-licita docs/video

Precisa de playwright (com o Chromium) e ffmpeg. Cada quadro é uma captura: o texto fica nítido e o arquivo, leve.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

QPS = 20
ENFEITE = """() => {
  const l = document.createElement('div'), s = document.createElement('div');
  l.id = 'legenda'; s.id = 'seta';
  Object.assign(l.style, {position:'fixed', left:'50%', bottom:'26px', transform:'translateX(-50%)', background:'#0b2f22', color:'#fff', font:'600 25px/1.35 system-ui,sans-serif',
    padding:'14px 26px', borderRadius:'12px', zIndex:99, maxWidth:'1040px', textAlign:'center', boxShadow:'0 8px 30px rgba(0,0,0,.35)', width:'max-content'});
  Object.assign(s.style, {position:'fixed', left:'0', top:'0', width:'26px', height:'26px', zIndex:100, pointerEvents:'none'});
  s.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2l15 12-7 1 4 7-3 1-4-7-5 5z" fill="#111" stroke="#fff" stroke-width="1.5"/></svg>';
  document.body.append(l, s);
}"""


def main(url: str, destino: str) -> None:
    saida = Path(destino)
    saida.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t, sync_playwright() as p:
        quadros: list[tuple[str, float]] = []
        pg = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None).new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale="pt-BR", color_scheme="light")
        rato = [900.0, 500.0]

        def foto(dura: float) -> None:
            nome = f"{len(quadros):05}.png"
            pg.screenshot(path=f"{t}/{nome}")
            quadros.append((nome, dura))

        def legenda(x: str) -> None:
            pg.evaluate("x => { const l = document.getElementById('legenda'); l.textContent = x; l.style.display = x ? '' : 'none'; document.getElementById('recado').hidden = true }", x)

        def seta(x: float, y: float) -> None:
            pg.evaluate("([x, y]) => document.getElementById('seta').style.transform = `translate(${x}px,${y}px)`", [x, y])

        def vai(alvo, clica: bool = True, n: int = 9) -> None:
            c = alvo.bounding_box()
            x, y = c["x"] + min(c["width"] / 2, 140), c["y"] + c["height"] / 2
            x0, y0 = rato
            for i in range(1, n + 1):
                k = i / n
                k = k * k * (3 - 2 * k)
                seta(x0 + (x - x0) * k, y0 + (y - y0) * k)
                foto(1 / QPS)
            rato[:] = [x, y]
            foto(0.25)
            if clica:
                alvo.click()
                pg.wait_for_timeout(450)
                pg.evaluate("document.getElementById('recado').hidden = true")

        def rola(ate: float, n: int = 12, onde: str = "window") -> None:
            de = pg.evaluate("scrollY")
            for i in range(1, n + 1):
                k = i / n
                pg.evaluate("y => scrollTo(0, y)", de + (ate - de) * k * k * (3 - 2 * k))
                foto(1 / QPS)

        menu = lambda x: pg.locator(f"nav >> text={x}")
        pg.goto(url + "/")
        pg.wait_for_selector(".heroi")
        pg.evaluate(ENFEITE)
        seta(*rato)
        legenda("Contratos, editais e certidões da empresa num lugar só")
        foto(2.8)
        vai(pg.locator("text=Abrir o painel de exemplo"))
        pg.wait_for_selector(".resumo")
        legenda("Hoje: o que vence, o que mudou e o que falta resolver")
        foto(2.2)
        rola(420)
        foto(3.0)
        rola(0, 8)
        vai(menu("Contratos"))
        pg.wait_for_selector("table")
        legenda("Os contratos vêm do PNCP, com os aditivos na conta")
        foto(3.0)
        vai(pg.locator(".filtros >> text=Reajuste a conferir"))
        foto(0.8)
        vai(pg.locator("tbody a").nth(1))
        pg.wait_for_selector("#reajuste")
        vai(pg.locator("text=Fazer a conta"))
        pg.wait_for_selector("#reajuste form")
        pg.locator("#reajuste select").select_option("IPCA")
        pg.click("text=Refazer a conta")
        pg.wait_for_selector("#reajuste .minuta")
        legenda("Reajuste pelo índice oficial, com o ofício pronto para copiar")
        rola(pg.evaluate("document.getElementById('reajuste').getBoundingClientRect().top + scrollY - 80"))
        foto(3.8)
        vai(menu("Radar"))
        pg.wait_for_selector("table")
        legenda("Radar: contratos que vão acabar, e se o órgão planejou comprar de novo")
        rola(300)
        foto(3.4)
        vai(menu("Licitações"))
        pg.wait_for_selector("table")
        legenda("Vários editais lado a lado, já cruzados com as suas certidões")
        rola(330)
        foto(3.6)
        vai(pg.locator("tbody a").nth(1))
        pg.wait_for_selector(".abas")
        legenda("Tudo o que o edital exige")
        rola(420, 8)
        foto(2.2)
        vai(pg.locator(".fonte button.lk").first)
        pg.wait_for_function("() => document.querySelector('.pag img')?.complete && document.querySelector('.risco')")
        pg.wait_for_timeout(500)
        legenda("Um clique e você vê o trecho marcado na página")
        foto(3.4)
        vai(pg.locator("text=Fechar"))
        legenda("O que o edital pede no atestado, ao lado do que os seus somam")
        vai(pg.locator(".abas >> text=Atestados"))
        pg.wait_for_selector("text=faltam")
        foto(3.8)
        legenda("Dois valores no mesmo edital? A pergunta ao órgão já sai pronta")
        vai(pg.locator(".abas >> text=Perguntar ao órgão"))
        rola(pg.evaluate("document.querySelector('.abas').getBoundingClientRect().top + scrollY - 80"), 6)
        foto(3.8)
        vai(menu("Sair do exemplo"))
        pg.wait_for_selector(".heroi")
        legenda("Abra o painel de exemplo: beatrizalmeidaf.github.io/papero-licita")
        foto(3.0)

        lista = "".join(f"file '{t}/{n}'\nduration {d:.3f}\n" for n, d in quadros) + f"file '{t}/{quadros[-1][0]}'\n"
        Path(t, "l.txt").write_text(lista, encoding="utf-8")
        entra = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", f"{t}/l.txt"]
        cor = "scale=in_range=full:out_range=tv:out_color_matrix=bt709"
        subprocess.run([*entra, "-vf", f"fps={QPS},{cor},format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-tune", "animation", "-movflags", "+faststart", str(saida / "video.mp4")], check=True)
        subprocess.run([*entra, "-vf", "fps=10,scale=880:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle", str(saida / "painel.gif")], check=True)
        capa = quadros.index(max(quadros[20:60], key=lambda q: q[1]))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{t}/{quadros[capa][0]}", "-vf", "scale=1280:-1", "-quality", "80", str(saida / "video.webp")], check=True)
        print(f"{sum(d for _, d in quadros):.0f} s, {len(quadros)} capturas")


if __name__ == "__main__":
    main(*sys.argv[1:])
