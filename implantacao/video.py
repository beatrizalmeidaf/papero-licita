"""Grava o vídeo do README e da página, a partir da demonstração aberta num endereço local.

FONTE=Inter.ttf python implantacao/video.py http://127.0.0.1:8765/papero-licita docs/video

Precisa de playwright (com o Chromium), numpy e ffmpeg. FONTE é opcional. SOFFICE, o caminho do LibreOffice, também:
com ele, a cena do ofício mostra a folha do Word. A música sai de trilha.py. Primeiro fotografa as telas de verdade, em alta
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

import pypdfium2 as pdfium
from playwright.sync_api import sync_playwright

from papero_licita.raiox import mao_de_obra
from trilha import gravar, trilha

QPS, LARG, ALT, PROCESSOS = 60, 1920, 1080, 12
LADO = 1360  # largura das telas fotografadas: cabe o menu ao lado
CHROMIUM = os.environ.get("CHROMIUM") or None
TELAS = Path(__file__).resolve().parent.parent / "src" / "papero_licita" / "web" / "telas"
# o objeto oficial não cabe na cena: um nome curto para cada contrato do painel de exemplo
SERVICO = {"Ministério Público (PA)": "manutenção de ar-condicionado", "Tribunal Superior do Trabalho": "manutenção de nobreaks"}
real = lambda t: float(re.search(r"R\$\s*([\d.]+,\d\d)", t)[1].replace(".", "").replace(",", "."))
b64 = lambda p: base64.b64encode(Path(p).read_bytes()).decode()


def fonte() -> str:
    f = os.environ.get("FONTE")
    return f"@font-face{{font-family:Cena;src:url(data:font/ttf;base64,{b64(f)});font-weight:100 900}}" if f else ""


def fotografar(url: str, t: Path) -> dict:
    """As telas e os números que aparecem nelas."""
    fotos, x = {}, {}
    with sync_playwright() as p:
        pg = p.chromium.launch(executable_path=CHROMIUM).new_page(viewport={"width": LADO, "height": 900}, device_scale_factor=2.5, locale="pt-BR", color_scheme="light")

        def abre(caminho: str, espera: str) -> None:
            pg.goto(url + caminho)
            pg.wait_for_selector(espera)
            pg.add_style_tag(content=fonte() + "body,button,input,select,textarea{font-family:Cena,system-ui,sans-serif!important}#topo{position:static!important;height:auto!important}#baixo,.aviso-ex,#recado{display:none!important}")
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

        def folha(nome: str, dentro: str) -> bool:
            """A folha do Word, como ela sai, se houver LibreOffice."""
            if not (office := os.environ.get("SOFFICE")):
                return False
            with pg.expect_download() as d:
                pg.click(f"{dentro} >> text=Baixar no Word")
            d.value.save_as(t / f"{nome}.docx")
            subprocess.run([office, f"-env:UserInstallation=file://{t}/perfil", "--headless", "--convert-to", "pdf", "--outdir", str(t), str(t / f"{nome}.docx")], check=True, capture_output=True, timeout=90)
            im = pdfium.PdfDocument(t / f"{nome}.pdf")[0].render(scale=3).to_pil()
            im.save(t / f"{nome}.png")
            fotos[nome] = {"src": "data:image/png;base64," + b64(t / f"{nome}.png"), "w": im.width / 3, "h": im.height / 3}
            return True

        abre("/hoje", ".resumo")
        x["contato"] = pg.evaluate("EU.contato")
        pg.evaluate("document.querySelectorAll('.cabeca .fim').forEach(e => e.remove())")
        foto("hoje", "body", 1080)
        c = pg.locator(".ganho").bounding_box()
        x["alvo_mes"] = [c["x"] + c["width"] / 2, c["y"] + c["height"] / 2]
        x["menu"] = pg.locator("#topo").bounding_box()["width"]

        abre("/indicadores", ".kpis")
        pg.evaluate("document.querySelectorAll('.cabeca .fim, .em-tabela').forEach(e => e.remove())")
        foto("indicadores", "body", 1150)

        # as licitações abertas que mais lembram os contratos da empresa
        abre("/abertas", ".filtros")
        pg.click(".filtros >> text=Parecidas com seus contratos")
        x["parecidas"] = int(pg.locator(".filtros [aria-pressed=true] .num").inner_text())
        foto("abertas", "body", 1300)

        # o reajuste de maior valor da carteira de exemplo
        def fazer() -> None:
            """A conta abre com o que o contrato diz; sem isso, com a ficha para preencher."""
            if pg.locator("#reajuste .bt:text-is('Fazer a conta')").count():
                pg.click("#reajuste .bt:text-is('Fazer a conta')")
            elif pg.locator("#a-pedir button").count():
                pg.click("#a-pedir button")
            pg.wait_for_selector("#reajuste .minuta, #reajuste .ficha", state="attached")
            pg.wait_for_timeout(200)

        abre("/contratos#reajuste", "table")
        casa = url.rsplit("/", 1)[0] if url.endswith("/papero-licita") else url
        melhor = (0, "")
        for h in dict.fromkeys(pg.eval_on_selector_all("tbody a[href*='/contratos/']", "L => L.map(a => a.getAttribute('href'))")):
            pg.goto(casa + h)
            fazer()
            if pg.locator("#reajuste .minuta").count():
                c = json.loads(pg.evaluate("async h => (await fetch('/api/contratos/' + h.split('/').pop())).text()", h))
                melhor = melhor if mao_de_obra(c) or c["dados"].get("reajuste") != "IPCA" else max(melhor, (real(pg.locator("#reajuste .ganhos").inner_text().split("fim do contrato")[-1]), h))
        abre(melhor[1].removeprefix("/papero-licita") if casa != url else melhor[1], "#a-pedir, #reajuste .bt")
        fazer()
        pg.wait_for_selector("#reajuste .minuta")
        pg.evaluate("document.getElementById('recado').hidden = true")
        c = json.loads(pg.evaluate("async h => { const r = await fetch('/api/contratos/' + h.split('/').pop()); return await r.text() }", melhor[1]))
        estreita()
        x |= {"valor": c["valor"], "diferenca": melhor[0], "servico": SERVICO.get(c["orgao"], "")}
        pg.evaluate("() => { const L = [...document.querySelectorAll('#reajuste .fatos')], d = document.createElement('div'); d.id = 'contas'; d.style.cssText = 'display:grid;gap:14px'; L[0].before(d); d.append(...L) }")
        foto("conta", "#contas")
        pg.evaluate("() => { const m = document.querySelector('#reajuste .minuta'); m.style.cssText += ';border:0;resize:none;height:' + m.scrollHeight + 'px' }")
        if not folha("oficio", "#reajuste"):
            foto("oficio", "#reajuste .minuta")

        # o edital do ramo da empresa, aberto pelo painel para valer o cruzamento com os atestados
        pg.set_viewport_size({"width": LADO, "height": 900})
        abre("/licitacoes", "table")
        pg.locator("tbody a[href$='/a/exemplo']").click()
        pg.wait_for_selector(".farol")
        pg.wait_for_timeout(300)
        estreita()
        foto("farol", ".farol")
        pg.set_viewport_size({"width": LADO, "height": 900})
        an = json.loads(pg.evaluate("async () => (await fetch('/api/analises/exemplo')).text()"))
        a = max((c for c in an["atestados"]["contas"] if c["tipo"] == "quantidade" and c["tem"]), key=lambda c: c["situacao"] == "falta")

        # um edital que traz dois valores
        dois = pg.evaluate("Object.keys(EXEMPLOS)")
        rels = {e: json.loads(pg.evaluate("async e => (await fetch(`/api/analises/${e}/relatorio`)).text()", e)) for e in dois}
        dois = next(e for e, r in rels.items() if any(c["nivel"] == "principal" and not c.get("provavel_ruido") and len(c["valores"]) > 1 for c in r["contradicoes"]))
        abre("/a/" + dois, ".abas")
        rel = rels[dois]
        v = next(c for c in rel["contradicoes"] if c["nivel"] == "principal" and not c.get("provavel_ruido") and len(c["valores"]) > 1)
        x |= {"pede": a["pede"], "tem": a["tem"], "unidade": a["unidade"], "soma": bool((an["atestados"].get("soma") or {}).get("pode")), "valores": [y["valor"] for y in v["valores"][:2]], "paginas": [y["fontes"][0]["pagina"] for y in v["valores"][:2]]}
        for n, y in enumerate(v["valores"][:2]):
            f = y["fontes"][0]
            pg.evaluate("f => abrir(f, null)", f)
            pg.wait_for_function("() => document.querySelector('.pag img')?.complete && document.querySelector('.risco')")
            src = pg.locator(".pag:has(.risco) img").evaluate("i => i.currentSrc.split('#')[0]")
            tam = pg.locator(".pag:has(.risco) img").evaluate("i => [i.naturalWidth, i.naturalHeight]")
            fotos[f"folha{n}"] = {"src": pg.evaluate("async u => { const b = await (await busca(u)).blob(); return await new Promise(ok => { const r = new FileReader; r.onload = () => ok(r.result); r.readAsDataURL(b) }) }", src), "w": tam[0], "h": tam[1], "caixa": [2 * k for k in f["bbox"]]}
            pg.evaluate("fechar()")
        if not pg.locator(".abas >> text=Perguntar ao órgão").count():
            pg.click(".mais-abas")
        pg.click(".abas >> text=Perguntar ao órgão")
        pg.wait_for_selector(".minuta")
        estreita()
        pg.evaluate("() => { const m = document.querySelector('.minuta'); m.style.cssText += ';border:0;resize:none;height:' + m.scrollHeight + 'px' }")
        if not folha("pedido", "#tela"):
            foto("pedido", ".minuta")
    return {"fotos": fotos, **x}


PALCO = r"""<!DOCTYPE html><meta charset="utf-8"><style>/*FONTE*/
*{box-sizing:border-box;margin:0}body{width:1920px;height:1080px;overflow:hidden;background:#fafafa;font-family:Cena,"Segoe UI",system-ui,sans-serif;color:#111827;font-variant-numeric:tabular-nums}
.fundo,.cena{position:absolute;inset:0}.fundo.claro{background:#fafafa}.fundo.escuro{background:#0b2f22}
.cena{opacity:0;will-change:transform}.escura{color:#fff}
.meio{display:grid;place-content:center;justify-items:center;text-align:center;gap:34px;height:100%}
h1{font-size:108px;line-height:1.08;letter-spacing:-.035em;font-weight:750}h2{font-size:68px;line-height:1.08;letter-spacing:-.032em;font-weight:720;text-wrap:balance}
p{font-size:33px;line-height:1.4;color:#4b5563;text-wrap:balance}.escura p{color:#b9d3c7}
.txt{position:absolute;left:110px;width:640px;top:0;height:1080px;display:grid;align-content:center;gap:30px}
.num{font-size:100px;font-weight:780;letter-spacing:-.05em;line-height:1;color:#065f46;white-space:nowrap}.num small{display:block;font-size:34px;font-weight:500;letter-spacing:-.01em;color:#4b5563;margin-top:18px;white-space:normal;line-height:1.35}
.jan{position:absolute;left:830px;top:150px;width:990px;height:780px;border-radius:22px;overflow:hidden;background:#fff;box-shadow:0 30px 80px #0f2a2026,0 2px 6px #0f2a2014}
.jan img{position:absolute;left:0;top:0;transform-origin:0 0}
mark{background:linear-gradient(#ffd02e,#ffd02e) no-repeat 0 60%/0% 82%;color:inherit;padding:0 .08em}
.busca{display:flex;gap:18px;margin-top:20px}.campo{width:820px;height:128px;border:3px solid #4b5563;border-radius:20px;background:#fff;font-size:58px;letter-spacing:.005em;display:flex;align-items:center;padding:0 38px;box-shadow:0 20px 60px #0f2a201c}.campo i{width:4px;height:62px;background:#065f46;margin-left:5px}.campo em{color:#a3b0aa;font-style:normal;position:absolute}.bota{height:128px;padding:0 50px;border-radius:20px;background:#065f46;color:#fff;font-size:40px;font-weight:700;display:grid;place-items:center}
.seta{position:absolute;left:0;top:0;width:58px;filter:drop-shadow(0 4px 8px #0005)}
.folha{position:absolute;left:830px;width:990px;height:370px;border-radius:16px;overflow:hidden;background:#fff;box-shadow:0 24px 60px #0f2a2024,0 2px 6px #0f2a2014}.folha img{position:absolute;transform-origin:0 0;left:0;top:0}.folha i{position:absolute;background:#ffe65c;mix-blend-mode:multiply;transform-origin:0 0}.folha b{position:absolute;right:20px;top:16px;font-size:24px;background:#111827;color:#fff;border-radius:8px;padding:6px 16px;font-weight:600}
.barra{position:relative;height:92px;border-radius:12px;background:#065f46;color:#fff;font-size:36px;font-weight:700;display:flex;align-items:center;padding-left:26px;white-space:nowrap;overflow:hidden}.barra.pede{background:#c9d3cd;color:#111827}
.rot{font-size:28px;color:#4b5563;margin-bottom:12px}
.falta{position:absolute;height:92px;border-radius:0 12px 12px 0;border:4px dashed #a12c22;color:#a12c22;font-size:36px;font-weight:750;display:grid;place-items:center;white-space:nowrap}
.regra{justify-self:start;background:#ecf4f0;color:#065f46;font-size:28px;font-weight:700;border-radius:10px;padding:12px 22px}.pe{position:absolute;left:110px;bottom:44px;font-size:21px;color:#7a867f}
.comp{position:absolute;left:140px;top:330px;width:1640px;display:grid;gap:18px}.comp div{display:grid;grid-template-columns:660px 1fr;gap:20px}.comp .tit{font-size:28px;font-weight:650;color:#4b5563}.comp .tit b{color:#065f46}.comp div>*{padding:0 34px}.comp .li>*{text-wrap:balance;height:122px;display:flex;align-items:center;border-radius:16px;font-size:33px;line-height:1.25}.comp .li span{background:#e6eae7;color:#4b5563}.comp .li b{background:#065f46;color:#fff;font-weight:650}
.med{position:absolute;left:140px;top:270px;width:1640px;display:grid;grid-template-columns:1fr 1fr;gap:90px}.med h3{font-size:34px;font-weight:650;color:#4b5563;margin-bottom:26px}.mb{display:grid;grid-template-columns:270px 1fr 110px;gap:22px;align-items:center;height:84px;font-size:31px;color:#4b5563}.mb i{height:46px;background:#e6eae7;border-radius:0 10px 10px 0;overflow:hidden}.mb u{display:block;height:100%;background:#9aa7a0;border-radius:0 10px 10px 0}.mb b{font-size:40px;text-align:right}.mb.n{color:#111827;font-weight:700}.mb.n u{background:#065f46}.mb.n b{color:#065f46;font-size:52px}
.mas{top:282px;grid-template-columns:1fr;gap:0}.mas .mb{grid-template-columns:480px 1fr 130px;height:92px;font-size:35px}.mas .mb i{height:50px}
.faz{position:absolute;left:140px;top:690px;width:1640px;display:grid;grid-template-columns:1fr 1fr;gap:90px}.faz>div{display:flex;gap:34px;align-items:center;border-top:2px solid #d5dcd8;padding-top:44px}.faz b{font-size:84px;font-weight:780;letter-spacing:-.045em;color:#065f46;white-space:nowrap}.faz span{font-size:31px;line-height:1.35;color:#4b5563}
.mail{margin-top:10px;background:#ffd02e;color:#0b2f22;font-size:54px;font-weight:750;letter-spacing:-.02em;border-radius:20px;padding:26px 48px}
</style><body><div class="fundo claro"></div><div class="fundo escuro"></div><script>
const D=/*DADOS*/,F=D.fotos,PASSA=.7;
const lim=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),vai=x=>{x=lim(x);return 1-Math.pow(1-x,4)},mole=x=>{x=lim(x);return x*x*x*(x*(x*6-15)+10)};
const br=(v,c=0)=>v.toLocaleString('pt-BR',{minimumFractionDigits:c,maximumFractionDigits:c}),mil=v=>v>=1e6?br(v/1e6,1)+(v<2e6?' milhão':' milhões'):br(Math.floor(v/1e3))+' mil';
const cria=(h,cl='')=>{const d=document.createElement('div');d.className='cena '+cl;d.innerHTML=h;document.body.append(d);return d};
/* entra devagar, de baixo; quem tira de cena é a passagem */
const surge=(e,t,de,sobe=46)=>{const k=vai((t-de)/1.1);e.style.opacity=lim((t-de)/.5);e.style.transform=`translateY(${(1-k)*sobe}px)`};
/* a câmera sobre uma foto: [tempo, x do centro, y do centro, largura vista] em pontos da tela */
function camera(img,f,L,H,passos,t){let a=passos[0],b=a;for(const p of passos){if(p[0]<=t)a=p;b=p;if(p[0]>t)break}const k=a===b?0:mole((t-a[0])/(b[0]-a[0])),m=i=>a[i]+(b[i]-a[i])*k,z=L/m(3),w=f.w*z,h=f.h*z;
  const x=w<=L?(L-w)/2:lim(L/2-m(1)*z,L-w,0),y=h<=H?(H-h)/2:lim(H/2-m(2)*z,H-h,0);img.style.width=f.w+'px';img.style.transform=`translate(${x}px,${y}px) scale(${z})`}
const pe='<div class="pe">Empresa fictícia. Contratos e editais reais, publicados no PNCP.</div>',dif=Math.abs(D.valores[1]-D.valores[0]),falta=D.pede-D.tem;
const C=[];const cena=(ate,no,pinta)=>C.push({de:C.length?C.at(-1).ate:0,ate,no,pinta,escura:no.classList.contains('escura')});
const [T1,T2,T3,T4,T5,T6,T7,T8,T9,T10,T11,T12,TM,T13,T14,T15]=D.tempos;
{const n=cria('<div class="meio"><h1 class="a">Seu contrato fez um ano.</h1><h1 class="b">Quanto ficou <mark>na mesa</mark>?</h1></div>','escura'),q=s=>n.querySelector(s);
cena(T1,n,t=>{surge(q('.a'),t,.15);surge(q('.b'),t,1);const k=mole((t-1.7)/.7);q('mark').style.backgroundSize=k*100+'% 82%';q('mark').style.color=k>.5?'#0b2f22':'#fff'})}
{const n=cria('<div class="meio"><h2 class="a">Digite o CNPJ da empresa</h2><div class="busca"><div class="campo"><em>00.000.000/0000-00</em><span></span><i></i></div><div class="bota">Consultar grátis</div></div></div><svg class="seta" viewBox="0 0 24 24"><path d="M5 2l14 11-6.2.9L9.6 20z" fill="#111827" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>'),q=s=>n.querySelector(s),cx=q('.busca'),bt=q('.bota'),se=q('.seta');
cena(T2,n,t=>{const g=t+T1,k=D.teclas.filter(x=>x<=g).length,c=D.clique-T1;surge(q('.a'),t,.1);surge(cx,t,.3);q('.campo span').textContent=D.cnpj.slice(0,k);q('.campo em').style.opacity=k?0:1;q('.campo i').style.opacity=k&&k<D.cnpj.length||Math.floor(t*1.8)%2===0?1:0;q('.campo').style.borderColor=t>.75?'#065f46':'#4b5563';
  const m=mole((t-c+1)/.85),ap=lim(1-Math.abs(t-c)/.12);bt.style.transform=`scale(${1-.05*ap})`;bt.style.background=t>=c?'#064e3b':'#065f46';se.style.opacity=lim((t-c+1.05)/.25);se.style.transform=`translate(${1500+(1390-1500)*m}px,${930+(620-930)*m}px) scale(${1-.12*ap})`})}
{const n=cria(`<div class="txt"><h2>O dinheiro a pedir aparece primeiro</h2><p>Os contratos que fizeram um ano sem reajuste publicado, e quanto isso pode valer por mês.</p></div><div class="jan"><img src="${F.hoje.src}"></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),j=n.querySelector('.jan'),[ax,ay]=D.alvo_mes;
cena(T3,n,t=>{surge(h,t,.15);surge(p,t,.5);surge(j,t,.05,90);camera(j.firstChild,F.hoje,990,780,[[0,F.hoje.w/2,536,F.hoje.w],[1.2,F.hoje.w/2,536,F.hoje.w*.99],[3,ax,ay,620],[8,ax,ay,585]],t)})}
{const w=990,hc=F.conta.h*w/F.conta.w,n=cria(`<div class="txt"><h2>A conta do mês e do que já atrasou</h2><div class="num"><span></span><small>até o fim de um contrato${D.servico?' de '+D.servico:''} de R$&nbsp;${mil(D.valor)}</small></div><p>Por IPCA, INPC, IGP-M, INCC ou convenção coletiva.</p></div><div class="jan" style="top:${540-hc/2}px;height:${hc}px"><img src="${F.conta.src}"></div>${pe}`),[h,c,p]=n.querySelector('.txt').children,a=n.querySelector('.jan');
cena(T4,n,t=>{surge(h,t,.15);surge(c,t,.4);surge(p,t,.9);c.firstChild.textContent='+ R$ '+br(Math.round(D.diferenca));surge(a,t,.1,90);camera(a.firstChild,F.conta,w,hc,[[0,F.conta.w/2,F.conta.h/2,F.conta.w]],t)})}
{const n=cria(`<div class="txt"><h2>E o ofício já sai no Word, pronto para assinar</h2><p>Papel timbrado, índice, período e valores. Você revisa e envia.</p></div><div class="jan" style="top:90px;height:900px"><img src="${F.oficio.src}"></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),b=n.querySelector('.jan'),o=F.oficio;
cena(T5,n,t=>{surge(h,t,.15);surge(p,t,.5);surge(b,t,.05,120);const v=o.w*900/990/2;camera(b.firstChild,o,990,900,[[0,o.w/2,v,o.w],[1.3,o.w/2,v,o.w],[4.4,o.w/2,o.h*.93-v,o.w],[9,o.w/2,o.h*.93-v,o.w]],t)})}
{const n=cria(`<div class="txt"><h2>A direção vê a receita e o risco</h2><p>Quanto entra por mês com os contratos de hoje, o que o órgão deve e onde o fornecedor costuma continuar.</p></div><div class="jan"><img src="${F.indicadores.src}"></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),j=n.querySelector('.jan'),o=F.indicadores,m=o.w-D.menu;
cena(T6,n,t=>{surge(h,t,.15);surge(p,t,.5);surge(j,t,.05,90);camera(j.firstChild,o,990,780,[[0,o.w/2,o.w*.394,o.w],[1.1,o.w/2,o.w*.394,o.w],[2.6,D.menu+m/2,m*.394,m],[4,D.menu+m/2,o.h-m*.394,m],[9,D.menu+m/2,o.h-m*.394,m]],t)})}
{const n=cria('<div class="meio"><h2 style="font-size:88px">E antes de entrar<br>na próxima disputa…</h2></div>','escura'),h=n.querySelector('h2');
cena(T7,n,t=>surge(h,t,.15))}
{const n=cria(`<div class="txt"><h2>As licitações do seu ramo já vêm na lista</h2><p>A busca é montada pelos contratos que a empresa já tem. E o programa separa as mais parecidas com eles.</p></div><div class="jan"><img src="${F.abertas.src}"></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),j=n.querySelector('.jan'),o=F.abertas,m=o.w-D.menu;
cena(T8,n,t=>{surge(h,t,.15);surge(p,t,.5);surge(j,t,.05,90);camera(j.firstChild,o,990,780,[[0,o.w/2,536,o.w],[1.1,o.w/2,536,o.w],[3,D.menu+m*.42,820,m*.84],[9,D.menu+m*.42,860,m*.83]],t)})}
{const fo=k=>`<div class="folha f${k}" style="top:${150+k*410}px"><img src="${F['folha'+k].src}"><i></i><b>página ${D.paginas[k]}</b></div>`,n=cria(`<div class="txt"><h2>Um edital, dois valores</h2><div class="num" style="font-size:92px"><span></span><small>de diferença entre duas páginas do mesmo arquivo</small></div></div>${fo(0)}${fo(1)}${pe}`),[h,c]=n.querySelector('.txt').children;
cena(T9,n,t=>{surge(h,t,.15);surge(c,t,1.9);c.firstChild.textContent='R$ '+br(dif,2);
  for(const k of[0,1]){const f=F['folha'+k],e=n.querySelector('.f'+k),[x0,y0,x1,y1]=f.caixa,z=Math.min(990/(f.w*.86),1.25)*(1+.012*t),m=(y0+y1)/2;surge(e,t,.1+k*.25,90);const X=lim(495-(x0+x1)/2*z,990-f.w*z,0),Y=lim(185-m*z,370-f.h*z,0);e.children[0].style.width=f.w+'px';e.children[0].style.transform=`translate(${X}px,${Y}px) scale(${z})`;Object.assign(e.children[1].style,{left:X+(x0-5)*z+'px',top:Y+(y0-4)*z+'px',width:(x1-x0+10)*z+'px',height:(y1-y0+8)*z+'px',transform:`scaleX(${mole((t-.9-k*.5)/.8)})`})}})}
{const n=cria(`<div class="txt"><h2>A pergunta ao órgão já sai pronta</h2><p>Com a página e o trecho de cada valor, e o último dia para enviar.</p></div><div class="jan"><img src="${F.pedido.src}"></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),b=n.querySelector('.jan'),o=F.pedido,v=o.w*.394;
cena(T10,n,t=>{surge(h,t,.15);surge(p,t,.5);surge(b,t,.05,90);camera(b.firstChild,o,990,780,[[0,o.w/2,v,o.w],[1.2,o.w/2,v,o.w],[4.6,o.w/2,o.h*.8-v,o.w],[9,o.w/2,o.h*.8-v,o.w]],t)})}
{const B=990,maior=Math.max(D.tem,D.pede),prop=D.tem/maior,propP=D.pede/maior,n=cria(`<div class="txt"><h2>Seus atestados bastam para este edital?</h2><p>O programa soma o que eles comprovam e mostra se o edital aceita a soma.</p>${D.soma?'<div class="regra">Edital permite somar atestados</div>':''}</div>
<div class="bs" style="position:absolute;left:830px;top:330px;width:${B}px"><div class="rot">O edital pede</div><div class="barra pede"></div><div class="rot" style="margin-top:44px">Os seus somam</div><div style="position:relative"><div class="barra tem"></div><div class="falta"></div></div></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),bs=n.querySelector('.bs'),[r1,b1,r2,cx]=bs.children,[b2,f]=cx.children;
b1.textContent=br(D.pede)+' '+D.unidade;b2.textContent=br(D.tem)+' '+D.unidade;if(falta>0){f.textContent='faltam '+br(falta)+' '+D.unidade;Object.assign(f.style,{left:prop*B-2+'px',width:(1-prop)*B+'px',top:0});b2.style.borderRadius='12px 0 0 12px'}else{f.textContent='Alcançam. Confira se o serviço é o mesmo.';f.style.cssText='position:static;border:0;color:#065f46;display:block;margin-top:34px'}
const rg=n.querySelector('.regra');
cena(T11,n,t=>{surge(h,t,.15);surge(p,t,.5);if(rg)surge(rg,t,1.6);surge(bs,t,.1,70);for(const[e,w]of[[b1,mole((t-.4)/1.2)*B*propP],[b2,mole((t-1)/1.2)*B*prop]]){e.style.width=w+'px';e.style.paddingLeft=Math.min(26,w/2)+'px'}f.style.opacity=mole((t-2)/.6)})}
{const w=990,hf=Math.min(820,F.farol.h*w/F.farol.w),n=cria(`<div class="txt"><h2>Saiba o que falta antes de decidir</h2><p>Cada pendência com a página do edital e o botão que resolve.</p></div><div class="jan" style="top:${540-hf/2}px;height:${hf}px"><img src="${F.farol.src}"></div>${pe}`),[h,p]=n.querySelectorAll('h2,p'),s=n.querySelector('.jan');
cena(T12,n,t=>{surge(h,t,.15);surge(p,t,.5);surge(s,t,.05,90);const v=hf*F.farol.w/w/2;camera(s.firstChild,F.farol,w,hf,[[0,F.farol.w/2,v,F.farol.w],[1.6,F.farol.w/2,v,F.farol.w],[4,F.farol.w/2,F.farol.h-v,F.farol.w],[9,F.farol.w/2,F.farol.h-v,F.farol.w]],t)})}
/* o teste em massa: um número só na tela não basta, a ressalva e a conta com todos os documentos ficam embaixo */
{const M=D.massa,pc=(a,b)=>Math.min(Math.round(100*a/b),a<b?99:100),todos=M.L.map(([,a,,t])=>pc(a,t)),n=cria(`<h2 style="position:absolute;left:140px;top:96px">Testado em <span class="q"></span> contratos e editais sorteados</h2><p style="position:absolute;left:140px;top:194px">O programa leu cada arquivo sozinho. Quando o dado está escrito nele, a leitura bate com o PNCP em:</p><div class="med mas">${M.L.map(([a,x,y])=>`<div class="mb n"><span>${a}</span><i><u></u></i><b>${pc(x,y)}%</b></div>`).join('')}</div><div class="pe" style="left:140px;width:1640px;font-size:27px;color:#4b5563">${br(M.contratos)} contratos e ${br(M.editais)} editais do PNCP, de todo o país, dezembro de 2026. Contando também os arquivos que não trazem o dado, de ${Math.min(...todos)}% a ${Math.max(...todos)}%.</div>`),h=n.querySelector('h2'),p=n.querySelector('p'),bs=[...n.querySelectorAll('.mb')];
cena(TM,n,t=>{surge(h,t,.15);surge(p,t,.5);h.querySelector('.q').textContent=br(Math.round(M.lidos*mole((t-.2)/1.3)));bs.forEach((e,k)=>{surge(e,t,.7+k*.12);e.querySelector('u').style.width=parseInt(e.lastChild.textContent)*mole((t-.9-k*.12)/1.1)+'%'})})}
/* o que foi medido: a barra cresce até o número, e a ressalva fica na tela a cena inteira */
{const G=[['Exigências encontradas',[['Papero Licita',91],['Busca de palavras',76],['IA lendo sozinha',70]]],['Acerto no que apontou',[['Papero Licita',96],['IA lendo sozinha',80],['Busca de palavras',73]]]],
n=cria(`<h2 style="position:absolute;left:140px;top:120px">Sem IA generativa, já acerta mais</h2><div class="med">${G.map(([t,L])=>`<div><h3>${t}</h3>${L.map(([a,v],k)=>`<div class="mb ${k?'':'n'}"><span>${a}</span><i><u></u></i><b>${v}%</b></div>`).join('')}</div>`).join('')}</div><div class="faz"><div><b>3 s</b><span>para ler a licitação inteira,<br>na metade dos casos</span></div><div><b>Em breve</b><span>revisão por IA, para reduzir<br>ainda mais os alarmes falsos</span></div></div><div class="pe" style="left:140px;width:1640px">Teste próprio em 16 pregões de dezembro de 2026, 251 exigências, números provisórios. IA: Qwen3-14B, modelo aberto. Os produtos concorrentes não foram testados. Tempo em 492 licitações.</div>`),h=n.querySelector('h2'),g=[...n.querySelectorAll('.med>div')],bs=[...n.querySelectorAll('.mb')],z=[...n.querySelectorAll('.faz>div')];
cena(T13,n,t=>{surge(h,t,.15);g.forEach((e,k)=>surge(e,t,.4+k*.25));bs.forEach((e,k)=>{const v=parseInt(e.lastChild.textContent);e.querySelector('u').style.width=v*mole((t-.8-k*.12)/1.1)+'%'});z.forEach((e,k)=>surge(e,t,2.6+k*.5))})}
/* o quadro do comparativo, encurtado; a ressalva vai junto */
{const L=[['Achar editais e participar da disputa','Recupera também o reajuste dos contratos que você já tem'],['Alerta, filtro e resumo do edital','O documento pronto: ofício de reajuste e pedido de esclarecimento, no Word'],['Perguntas e respostas sobre o texto','Edital conferido com os anexos, o contrato e os seus atestados'],['Criar a conta para começar','Digite o CNPJ e veja o valor estimado, sem cadastro']];
const n=cria(`<h2 style="position:absolute;left:140px;top:170px">O que ele faz de diferente</h2><div class="comp"><div class="tit"><span>O mais comum</span><b>Papero Licita</b></div>${L.map(([a,b])=>`<div class="li"><span>${a}</span><b>${b}</b></div>`).join('')}</div><div class="pe" style="left:140px">“O mais comum” resume o que cinco ferramentas anunciam nas páginas delas, em dezembro de 2026. Algumas fazem mais que isso.</div>`),h=n.querySelector('h2'),[ti,...li]=n.querySelector('.comp').children;
cena(T14,n,t=>{surge(h,t,.15);surge(ti,t,.5);li.forEach((l,k)=>{surge(l.children[0],t,.8+k*1.5);surge(l.children[1],t,1.2+k*1.5)})})}
{const n=cria(`<div class="meio"><img src="${D.logo}" style="height:110px"><h2 style="margin-top:22px;font-size:80px;max-width:1500px">Quer ativar nos contratos e editais da sua empresa?</h2><h2>Fale comigo.</h2><div class="mail">${D.contato}</div><p>Cotação e validação com os dados da sua empresa.</p></div>`,'escura'),e=[...n.querySelector('.meio').children];
cena(T15,n,t=>e.forEach((x,k)=>surge(x,t,[.1,.4,1,1.3,1.7][k])))}
/* as cenas se cruzam: a que sai continua andando enquanto a outra chega, e o fundo muda de cor junto */
const escuro=document.querySelector('.fundo.escuro');
function pinta(t){let e=0;for(const[k,c]of C.entries()){const u=t-c.de,sai=k===C.length-1?0:mole((t-c.ate+PASSA*.6)/(PASSA*.85)),entra=k?mole((u-PASSA*.02)/(PASSA*.8)):1,o=Math.min(entra,1-sai);c.no.style.opacity=o;c.no.style.visibility=o>0?'visible':'hidden';c.no.style.transform=`translateY(${-70*sai}px) scale(${1+.012*lim(u/5)-.03*sai})`;if(o>0)c.pinta(Math.max(0,u));if(c.escura)e=Math.max(e,k?mole((u+PASSA*.5)/PASSA)*(1-sai):1-sai)}
  escuro.style.opacity=e}
const prontas=Promise.all([document.fonts.ready,...[...document.images].map(i=>i.decode())]);
</script>"""

# fim de cada cena, na batida da música (compasso de 2,4 s); a ponte é a sétima
TEMPOS = [3.6, 8.4, 13.2, 17.4, 21.6, 26.4, 28.8, 33.6, 38.4, 42.6, 46.8, 51.0, 58.2, 65.4, 75.0, 81.6]
CNPJ = "84.716.302/0001-50"  # o da empresa fictícia; não consta na Receita: o mesmo do exemplo da página e do ofício
TECLAS = [round(TEMPOS[0] + 0.85 + k * 0.105 + 0.03 * (k * 7 % 3), 3) for k in range(len(CNPJ))]
CLIQUE = TEMPOS[1] - 0.7


def massa() -> dict:
    """Os números do teste em massa, os mesmos da página de resultados."""
    o = json.loads((Path(__file__).resolve().parent.parent / "benchmark" / "resultado_massa.json").read_text())
    nomes = {"fornecedor": "Fornecedor", "fim": "Fim da vigência", "valor": "Valor do contrato", "sessão": "Data da sessão", "assinatura": "Data da assinatura", "inicio": "Início da vigência", "valor estimado": "Valor estimado do edital"}
    linhas = [[n, *(o["campos"][k][x] for x in ("igual", "escrito_no_arquivo", "comparados"))] for k, n in nomes.items()]
    return {k: o[k] for k in ("lidos", "contratos", "editais")} | {"L": sorted(linhas, key=lambda x: -x[1] / x[2])}


def desenhar(arq: str, pasta: str, de: int, passo: int) -> int:
    n = 0
    with sync_playwright() as p:
        pg = p.chromium.launch(executable_path=CHROMIUM).new_page(viewport={"width": LARG, "height": ALT})
        pg.goto("file://" + arq)
        pg.evaluate("prontas.then(() => 0)")
        for k in range(de, int(TEMPOS[-1] * QPS), passo):
            pg.evaluate("t => pinta(t)", k / QPS)
            pg.screenshot(path=f"{pasta}/{k:05}.jpg", type="jpeg", quality=97)
            n += 1
    return n


def main(url: str, destino: str) -> None:
    saida = Path(destino)
    saida.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        t = Path(d)
        dados = fotografar(url.rstrip("/"), t) | {"logo": "data:image/svg+xml;base64," + b64(TELAS / "logo-escuro.svg"), "tempos": TEMPOS, "teclas": TECLAS, "clique": CLIQUE, "cnpj": CNPJ, "massa": massa()}
        print({k: v for k, v in dados.items() if k not in ("fotos", "logo")})
        (t / "palco.html").write_text(PALCO.replace("/*FONTE*/", fonte()).replace("/*DADOS*/", json.dumps(dados)), encoding="utf-8")
        with ProcessPoolExecutor(PROCESSOS) as varios:
            total = sum(varios.map(desenhar, [str(t / "palco.html")] * PROCESSOS, [d] * PROCESSOS, range(PROCESSOS), [PROCESSOS] * PROCESSOS))
        entra = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(QPS), "-i", f"{d}/%05d.jpg"]
        gravar(t / "trilha.wav", trilha(TEMPOS[-1], (TEMPOS[5], TEMPOS[6]), TEMPOS[-2], TECLAS, CLIQUE))
        subprocess.run([*entra, "-i", str(t / "trilha.wav"), "-c:a", "aac", "-b:a", "160k", "-shortest", "-vf", "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:v", "libx264", "-preset", "medium", "-crf", "24", "-tune", "animation", "-movflags", "+faststart", str(saida / "video.mp4")], check=True)
        subprocess.run([*entra, "-vf", "fps=6,scale=720:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=80:stats_mode=diff[p];[b][p]paletteuse=dither=none:diff_mode=rectangle", str(saida / "painel.gif")], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{d}/{int(3.1 * QPS):05}.jpg", "-vf", "scale=1280:-1", "-quality", "85", str(saida / "video.webp")], check=True)
        print(f"{total / QPS:.0f} s, {total} quadros")


if __name__ == "__main__":
    main(*sys.argv[1:])
