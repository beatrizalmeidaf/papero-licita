"""Grava o vídeo do README e da página, a partir da demonstração aberta num endereço local.

FONTE=Inter.ttf python implantacao/video.py http://127.0.0.1:8765/papero-licita docs/video

Precisa de playwright (com o Chromium) e ffmpeg. FONTE é opcional. Primeiro fotografa as telas de verdade, em alta
resolução; depois monta as cenas numa página e desenha quadro a quadro. Os números das cenas são lidos das telas.
"""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright

from papero_licita.raiox import mao_de_obra

QPS, LARG, ALT, PROCESSOS = 30, 1920, 1080, 8
CHROMIUM = os.environ.get("CHROMIUM") or None
TELAS = Path(__file__).resolve().parent.parent / "src" / "papero_licita" / "web" / "telas"
# o objeto oficial não cabe na cena: um nome curto para cada contrato do painel de exemplo
SERVICO = {"TRIBUNAL SUPERIOR DO TRABALHO": "manutenção de nobreaks", "POLICIA CIVIL DO DISTRITO FEDERAL": "manutenção"}
real = lambda t: float(re.search(r"R\$\s*([\d.]+,\d\d)", t)[1].replace(".", "").replace(",", "."))
b64 = lambda p: base64.b64encode(Path(p).read_bytes()).decode()


def fonte() -> str:
    f = os.environ.get("FONTE")
    return f"@font-face{{font-family:Cena;src:url(data:font/ttf;base64,{b64(f)});font-weight:100 900}}" if f else ""


def fotografar(url: str, t: Path) -> dict:
    """As telas e os números que aparecem nelas."""
    fotos, x = {}, {}
    with sync_playwright() as p:
        pg = p.chromium.launch(executable_path=CHROMIUM).new_page(viewport={"width": 1120, "height": 900}, device_scale_factor=2.5, locale="pt-BR", color_scheme="light")

        def abre(caminho: str, espera: str) -> None:
            pg.goto(url + caminho)
            pg.wait_for_selector(espera)
            pg.add_style_tag(content=fonte() + "body,button,input,select,textarea{font-family:Cena,system-ui,sans-serif!important}#topo{position:static!important}.nota.peq{display:none!important}")
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(300)

        def estreita(largura: int = 640) -> None:
            """Tela de celular largo: o texto ocupa a janela da cena e fica legível."""
            pg.set_viewport_size({"width": largura, "height": 900})
            pg.wait_for_timeout(300)

        def foto(nome: str, alvo: str, altura: float = 0) -> None:
            c = pg.locator(alvo).first.bounding_box()
            y = c["y"] + pg.evaluate("scrollY")
            r = {"x": c["x"], "y": y, "width": c["width"], "height": altura or c["height"]}
            pg.screenshot(path=t / f"{nome}.png", clip=r, full_page=True)
            fotos[nome] = {"src": "data:image/png;base64," + b64(t / f"{nome}.png"), "w": r["width"], "h": r["height"]}

        abre("/hoje", ".resumo")
        x["mes"] = pg.locator(".resumo b").nth(1).inner_text()
        pg.evaluate("document.querySelectorAll('.cabeca .fim').forEach(e => e.remove())")
        foto("hoje", "#tela", 760)
        c, topo = pg.locator(".resumo a").nth(1).bounding_box(), pg.locator("#tela").bounding_box()
        x["alvo_mes"] = [c["x"] - topo["x"] + c["width"] / 2, c["y"] - topo["y"] + c["height"] / 2]

        # o reajuste de maior valor da carteira de exemplo
        abre("/contratos#reajuste", "table")
        casa = url.rsplit("/", 1)[0] if url.endswith("/papero-licita") else url
        melhor = (0, "")
        for h in dict.fromkeys(pg.eval_on_selector_all("tbody a[href*='/contratos/']", "L => L.map(a => a.getAttribute('href'))")):
            pg.goto(casa + h)
            pg.click("text=Fazer a conta")
            pg.wait_for_selector("#reajuste form")
            pg.locator("#reajuste select").select_option("IPCA")
            pg.click("text=Refazer a conta")
            pg.wait_for_timeout(300)
            if pg.locator("#reajuste .minuta").count():
                c = json.loads(pg.evaluate("async h => (await fetch('/api/contratos/' + h.split('/').pop())).text()", h))
                melhor = melhor if mao_de_obra(c) or c["dados"].get("reajuste") != "IPCA" else max(melhor, (real(pg.locator("#reajuste .fatos").inner_text().split("mais")[-1]), h))
        abre(melhor[1].removeprefix("/papero-licita") if casa != url else melhor[1], "#reajuste")
        pg.click("text=Fazer a conta")
        pg.wait_for_selector("#reajuste form")
        pg.locator("#reajuste select").select_option("IPCA")
        pg.click("text=Refazer a conta")
        pg.wait_for_selector("#reajuste .minuta")
        pg.evaluate("document.getElementById('recado').hidden = true")
        c = json.loads(pg.evaluate("async h => { const r = await fetch('/api/contratos/' + h.split('/').pop()); return await r.text() }", melhor[1]))
        estreita()
        x |= {"valor": c["valor"], "diferenca": melhor[0], "servico": SERVICO.get(c["orgao"], "")}
        foto("conta", "#reajuste .fatos")
        pg.evaluate("() => { const m = document.querySelector('#reajuste .minuta'); m.style.cssText += ';border:0;resize:none;height:' + m.scrollHeight + 'px' }")
        foto("oficio", "#reajuste .minuta")

        # o edital com dois valores, aberto pelo painel para valer o cruzamento com os atestados
        pg.set_viewport_size({"width": 1120, "height": 900})
        abre("/licitacoes", "table")
        pg.locator("tbody a[href$='/a/exemplo']").click()
        pg.wait_for_selector(".farol")
        pg.wait_for_timeout(300)
        estreita()
        foto("farol", ".farol")
        pg.set_viewport_size({"width": 1120, "height": 900})
        rel = json.loads(pg.evaluate("async () => (await fetch('/api/analises/exemplo/relatorio')).text()"))
        v = next(c for c in rel["contradicoes"] if c["nivel"] == "principal" and not c.get("provavel_ruido") and len(c["valores"]) > 1)
        an = json.loads(pg.evaluate("async () => (await fetch('/api/analises/exemplo')).text()"))
        a = next(c for c in an["atestados"]["contas"] if c["situacao"] == "falta")
        x |= {"pede": a["pede"], "tem": a["tem"], "unidade": a["unidade"], "valores": [y["valor"] for y in v["valores"][:2]], "paginas": [y["fontes"][0]["pagina"] for y in v["valores"][:2]]}
        for n, y in enumerate(v["valores"][:2]):
            f = y["fontes"][0]
            pg.evaluate("f => abrir(f, null)", f)
            pg.wait_for_function("() => document.querySelector('.pag img')?.complete && document.querySelector('.risco')")
            src = pg.locator(".pag:has(.risco) img").evaluate("i => i.currentSrc.split('#')[0]")
            tam = pg.locator(".pag:has(.risco) img").evaluate("i => [i.naturalWidth, i.naturalHeight]")
            fotos[f"folha{n}"] = {"src": pg.evaluate("async u => { const b = await (await busca(u)).blob(); return await new Promise(ok => { const r = new FileReader; r.onload = () => ok(r.result); r.readAsDataURL(b) }) }", src), "w": tam[0], "h": tam[1], "caixa": [2 * k for k in f["bbox"]]}
            pg.evaluate("fechar()")
        pg.click(".abas >> text=Perguntar ao órgão")
        pg.wait_for_selector(".minuta")
        estreita()
        pg.evaluate("() => { const m = document.querySelector('.minuta'); m.style.cssText += ';border:0;resize:none;height:' + m.scrollHeight + 'px' }")
        foto("pedido", ".minuta")
    return {"fotos": fotos, **x}


PALCO = r"""<!DOCTYPE html><meta charset="utf-8"><style>/*FONTE*/
*{box-sizing:border-box;margin:0}body{width:1920px;height:1080px;overflow:hidden;background:#f5f6f3;font-family:Cena,"Segoe UI",system-ui,sans-serif;color:#18211d;font-variant-numeric:tabular-nums}
.cena{position:absolute;inset:0;opacity:0}.escura{background:#0b2f22;color:#fff}
.meio{display:grid;place-content:center;justify-items:center;text-align:center;gap:34px;height:100%}
h1{font-size:104px;line-height:1.08;letter-spacing:-.035em;font-weight:750}h2{font-size:66px;line-height:1.08;letter-spacing:-.032em;font-weight:720;text-wrap:balance}
p{font-size:32px;line-height:1.4;color:#56635d;text-wrap:balance}.escura p{color:#b9d3c7}
.txt{position:absolute;left:110px;width:640px;top:0;height:1080px;display:grid;align-content:center;gap:30px}
.num{font-size:112px;font-weight:780;letter-spacing:-.05em;line-height:1;color:#0b6b4a;white-space:nowrap}.num small{display:block;font-size:34px;font-weight:500;letter-spacing:-.01em;color:#56635d;margin-top:18px;white-space:normal;line-height:1.35}
.jan{position:absolute;left:830px;top:150px;width:990px;height:780px;border-radius:22px;overflow:hidden;background:#fff;box-shadow:0 30px 80px #0f2a2026,0 2px 6px #0f2a2014}
.jan img{position:absolute;left:0;top:0;transform-origin:0 0}
.solta{height:auto;background:#fff}
mark{background:linear-gradient(#ffe65c,#ffe65c) no-repeat 0 60%/0% 82%;color:inherit;padding:0 .08em}.escura mark{color:#fff;background-image:linear-gradient(#ffd02e,#ffd02e)}
.folha{position:absolute;left:830px;width:990px;height:370px;border-radius:16px;overflow:hidden;background:#fff;box-shadow:0 24px 60px #0f2a2024,0 2px 6px #0f2a2014}.folha img{position:absolute;transform-origin:0 0;left:0;top:0}.folha i{position:absolute;background:#ffe65c;mix-blend-mode:multiply;transform-origin:0 0}.folha b{position:absolute;right:20px;top:16px;font-size:24px;background:#18211d;color:#fff;border-radius:8px;padding:6px 16px;font-weight:600}
.barra{position:relative;height:92px;border-radius:12px;background:#0b6b4a;color:#fff;font-size:36px;font-weight:700;display:flex;align-items:center;padding-left:26px;white-space:nowrap;overflow:hidden}.barra.pede{background:#c9d3cd;color:#18211d}
.rot{font-size:28px;color:#56635d;margin-bottom:12px}
.falta{position:absolute;height:92px;border-radius:0 12px 12px 0;border:4px dashed #a12c22;color:#a12c22;font-size:36px;font-weight:750;display:grid;place-items:center;white-space:nowrap}
.pe{position:absolute;left:110px;bottom:44px;font-size:21px;color:#7a867f}
</style><body><script>
const D=/*DADOS*/,F=D.fotos;
const lim=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),vai=x=>{x=lim(x);return 1-Math.pow(1-x,3)},mole=x=>{x=lim(x);return x*x*x*(x*(x*6-15)+10)};
const br=(v,c=0)=>v.toLocaleString('pt-BR',{minimumFractionDigits:c,maximumFractionDigits:c}),mil=v=>v>=1e6?br(v/1e6,1)+(v<2e6?' milhão':' milhões'):br(Math.floor(v/1e3))+' mil';
const cria=(h,cl='')=>{const d=document.createElement('div');d.className='cena '+cl;d.innerHTML=h;document.body.append(d);return d};
/* entra de baixo, sai no lugar */
const surge=(e,t,de,ate=1e9)=>{const k=vai((t-de)/.6),s=1-lim((t-ate)/.3);e.style.opacity=k*s;e.style.transform=`translateY(${(1-k)*26}px)`};
/* a câmera sobre uma foto: [tempo, x do centro, y do centro, largura vista] em pontos da tela */
function camera(img,f,L,H,passos,t){let a=passos[0],b=a;for(const p of passos){if(p[0]<=t)a=p;b=p;if(p[0]>t)break}const k=a===b?0:mole((t-a[0])/(b[0]-a[0])),m=i=>a[i]+(b[i]-a[i])*k,z=L/m(3),w=f.w*z,h=f.h*z;
  const x=w<=L?(L-w)/2:lim(L/2-m(1)*z,L-w,0),y=h<=H?(H-h)/2:lim(H/2-m(2)*z,H-h,0);img.style.width=f.w+'px';img.style.transform=`translate(${x}px,${y}px) scale(${z})`}
const pe='<div class="pe">Painel de exemplo: contratos e editais reais do PNCP, reunidos numa empresa inventada.</div>',dif=Math.abs(D.valores[1]-D.valores[0]),falta=D.pede-D.tem;
const C=[];const cena=(dura,no,pinta)=>C.push({dura,no,pinta});
{const n=cria('<div class="meio"><h1 class="a">Seu contrato fez um ano.</h1><h1 class="b">Você pediu o <mark>reajuste</mark>?</h1></div>','escura'),q=s=>n.querySelector(s);
cena(4.2,n,t=>{surge(q('.a'),t,.2);surge(q('.b'),t,1.3);const k=mole((t-2.1)/.55);q('mark').style.backgroundSize=k*100+'% 82%';q('mark').style.color=k>.5?'#0b2f22':'#fff'})}
{const n=cria(`<div class="txt"><h2>Digite o CNPJ. Os contratos vêm do PNCP.</h2><p>O painel mostra quais fizeram um ano sem reajuste publicado e quanto isso pode valer por mês.</p></div><div class="jan"><img src="${F.hoje.src}"></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),j=n.querySelector('.jan'),[ax,ay]=D.alvo_mes;
cena(6,n,t=>{surge(h,t,.1);surge(p,t,.7);surge(j,t,.2);camera(j.firstChild,F.hoje,990,780,[[0,F.hoje.w/2,380,F.hoje.w],[1.7,F.hoje.w/2,380,F.hoje.w],[3.3,ax,ay+20,560],[9,ax,ay+20,530]],t)})}
{const w=990,hc=F.conta.h*w/F.conta.w,n=cria(`<div class="txt"><h2>A conta sai pelo índice oficial</h2><div class="num"><span></span><small>num contrato${D.servico?' de '+D.servico:''} de R$&nbsp;${mil(D.valor)}</small></div></div><div class="txt"><h2>E o ofício ao órgão já vem escrito</h2><p>Com índice, período e valores. Você revisa, assina e envia.</p></div><div class="jan solta s1" style="top:${540-hc/2}px;height:${hc}px"><img src="${F.conta.src}"></div><div class="jan s2"><img src="${F.oficio.src}"></div>${pe}`),T=n.querySelectorAll('.txt'),[h,c]=T[0].children,[h2,p2]=T[1].children,a=n.querySelector('.s1'),b=n.querySelector('.s2');
cena(9.4,n,t=>{surge(h,t,.1,4.5);surge(c,t,.6,4.5);c.firstChild.textContent='+ R$ '+br(Math.round(D.diferenca*mole((t-.8)/1.3)));surge(a,t,.2,4.5);camera(a.firstChild,F.conta,w,hc,[[0,F.conta.w/2,F.conta.h/2,F.conta.w]],t);
  surge(h2,t,4.8);surge(p2,t,5.3);surge(b,t,4.8);const o=F.oficio;camera(b.firstChild,o,990,780,[[0,o.w/2,o.w*.394,o.w],[6.2,o.w/2,o.w*.394,o.w],[8.6,o.w/2,o.h-o.w*.394,o.w]],t)})}
{const fo=k=>`<div class="folha f${k}" style="top:${150+k*410}px"><img src="${F['folha'+k].src}"><i></i><b>página ${D.paginas[k]}</b></div>`,n=cria(`<div class="txt"><h2>Um edital, dois valores</h2><div class="num" style="font-size:92px"><span></span><small>de diferença entre duas páginas do mesmo arquivo</small></div></div><div class="txt"><h2>A pergunta ao órgão já sai pronta</h2><p>Com a página e o trecho de cada valor, e o último dia para enviar.</p></div>${fo(0)}${fo(1)}<div class="jan s2"><img src="${F.pedido.src}"></div>${pe}`),T=n.querySelectorAll('.txt'),[h,c]=T[0].children,[h2,p2]=T[1].children,b=n.querySelector('.s2');
cena(10,n,t=>{surge(h,t,.1,5.3);surge(c,t,2.6,5.3);c.firstChild.textContent='R$ '+br(dif*mole((t-2.7)/1.1),2);
  for(const k of[0,1]){const f=F['folha'+k],e=n.querySelector('.f'+k),[x0,y0,x1,y1]=f.caixa,z=Math.min(990/(f.w*.86),1.25),m=(y0+y1)/2;surge(e,t,.2+k*.35,5.3);const X=lim(495-(x0+x1)/2*z,990-f.w*z,0),Y=lim(185-m*z,370-f.h*z,0);e.children[0].style.width=f.w+'px';e.children[0].style.transform=`translate(${X}px,${Y}px) scale(${z})`;Object.assign(e.children[1].style,{left:X+(x0-5)*z+'px',top:Y+(y0-4)*z+'px',width:(x1-x0+10)*z+'px',height:(y1-y0+8)*z+'px',transform:`scaleX(${mole((t-1.2-k*.6)/.6)})`})}
  surge(h2,t,5.6);surge(p2,t,6.1);surge(b,t,5.6);const o=F.pedido;camera(b.firstChild,o,990,780,[[0,o.w/2,o.w*.394,o.w],[7,o.w/2,o.w*.394,o.w],[9.4,o.w/2,o.h-o.w*.394,o.w]],t)})}
{const w=990,hf=Math.min(820,F.farol.h*w/F.farol.w),B=990,prop=D.tem/D.pede,n=cria(`<div class="txt"><h2>Seus atestados bastam para este edital?</h2><p>O programa soma o que eles comprovam e compara com o que é exigido.</p></div><div class="txt"><h2>Saiba o que falta antes de decidir</h2><p>Atestados, certidões e pontos do edital, num sinal só. Quem decide é você.</p></div>
<div class="bs" style="position:absolute;left:830px;top:330px;width:${B}px"><div class="rot">O edital pede</div><div class="barra pede"></div><div class="rot" style="margin-top:44px">Os seus somam</div><div style="position:relative"><div class="barra tem"></div><div class="falta"></div></div></div><div class="jan solta s2" style="top:${540-hf/2}px;height:${hf}px"><img src="${F.farol.src}"></div>${pe}`),T=n.querySelectorAll('.txt'),[h,p]=T[0].children,[h2,p2]=T[1].children,bs=n.querySelector('.bs'),[r1,b1,r2,cx]=bs.children,[b2,f]=cx.children,s=n.querySelector('.s2');
b1.textContent=br(D.pede)+' '+D.unidade;b2.textContent=br(D.tem)+' '+D.unidade;f.textContent='faltam '+br(falta)+' '+D.unidade;Object.assign(f.style,{left:prop*B-2+'px',width:(1-prop)*B+'px',top:0});
cena(9.2,n,t=>{surge(h,t,.1,4.6);surge(p,t,.6,4.6);surge(bs,t,.2,4.6);for(const[e,w]of[[b1,mole((t-.5)/.9)*B],[b2,mole((t-1.2)/.9)*B*prop]]){e.style.width=w+'px';e.style.paddingLeft=Math.min(26,w/2)+'px'}f.style.opacity=vai((t-2.2)/.5);b2.style.borderRadius='12px 0 0 12px';
  surge(h2,t,4.9);surge(p2,t,5.4);surge(s,t,4.9);camera(s.firstChild,F.farol,w,hf,[[0,F.farol.w/2,0,F.farol.w]],t)})}
{const n=cria(`<div class="meio"><img src="${D.logo}" style="height:132px"><h2 style="font-size:60px;margin-top:26px">Digite o CNPJ e veja os contratos da sua empresa</h2><p>${D.dominio||'A consulta é grátis e não pede cadastro.'}</p></div>`,'escura'),e=n.querySelector('.meio').children;
cena(4.6,n,t=>{surge(e[0],t,.2);surge(e[1],t,.7);surge(e[2],t,1.3)})}
const total=C.reduce((s,c)=>s+c.dura,0);
function pinta(t){let i=0;for(const[k,c]of C.entries()){const u=t-i,ult=k===C.length-1;/* uma sai antes de a outra entrar */c.no.style.opacity=u<0||u>=c.dura?0:Math.min(k?lim(u/.3):1,ult?1:lim((c.dura-u)/.3));if(u>=0&&u<c.dura)c.pinta(u);i+=c.dura}}
const prontas=Promise.all([document.fonts.ready,...[...document.images].map(i=>i.decode())]);
</script>"""


def desenhar(arq: str, pasta: str, de: int, passo: int) -> int:
    n = 0
    with sync_playwright() as p:
        pg = p.chromium.launch(executable_path=CHROMIUM).new_page(viewport={"width": LARG, "height": ALT})
        pg.goto("file://" + arq)
        pg.evaluate("prontas.then(() => 0)")
        for k in range(de, int(pg.evaluate("total") * QPS), passo):
            pg.evaluate("t => pinta(t)", k / QPS)
            pg.screenshot(path=f"{pasta}/{k:05}.jpg", type="jpeg", quality=97)
            n += 1
    return n


def main(url: str, destino: str) -> None:
    saida = Path(destino)
    saida.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        t = Path(d)
        dados = fotografar(url.rstrip("/"), t) | {"logo": "data:image/svg+xml;base64," + b64(TELAS / "logo-escuro.svg"), "dominio": os.environ.get("PAPERO_DEMO_DOMINIO", "")}
        print({k: v for k, v in dados.items() if k not in ("fotos", "logo")})
        (t / "palco.html").write_text(PALCO.replace("/*FONTE*/", fonte()).replace("/*DADOS*/", json.dumps(dados)), encoding="utf-8")
        with ProcessPoolExecutor(PROCESSOS) as varios:
            total = sum(varios.map(desenhar, [str(t / "palco.html")] * PROCESSOS, [d] * PROCESSOS, range(PROCESSOS), [PROCESSOS] * PROCESSOS))
        entra = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(QPS), "-i", f"{d}/%05d.jpg"]
        subprocess.run([*entra, "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-tune", "animation", "-movflags", "+faststart", str(saida / "video.mp4")], check=True)
        subprocess.run([*entra, "-vf", "fps=8,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=80:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle", str(saida / "painel.gif")], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{d}/{int(3.6 * QPS):05}.jpg", "-vf", "scale=1280:-1", "-quality", "85", str(saida / "video.webp")], check=True)
        print(f"{total / QPS:.0f} s, {total} quadros")


if __name__ == "__main__":
    main(*sys.argv[1:])
