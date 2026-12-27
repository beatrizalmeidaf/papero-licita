'use strict';
/* Demonstração sem servidor: as respostas da API viram arquivos prontos (ver demo.py). */
const BASE=document.documentElement.dataset.base,PNCP=document.documentElement.dataset.pncp;
const DOCS=JSON.parse(document.documentElement.dataset.docs);
const comBase=u=>u.startsWith('/')&&!u.startsWith(BASE+'/')?BASE+u:u;
const caminho=()=>location.pathname.slice(BASE.length).replace(/\/$/,'')||'/';
function destino(u){
  if(!u.startsWith('/'))return u;
  if(u.startsWith('/api/analises/exemplo/relatorio.pdf'))return BASE+'/exemplo/relatorio.pdf';
  if(u.startsWith('/api/analises/exemplo/pdf'))return PNCP;
  if(u.startsWith('/api/analises/exemplo/folha')){const q=new URLSearchParams(u.split('?')[1]),c=q.get('caixa');return`${BASE}/exemplo/folhas/${DOCS.indexOf(q.get('nome'))}-${q.get('p')}.webp${c?'#'+c:''}`}
  return comBase(u)}
const poe=Element.prototype.setAttribute;
Element.prototype.setAttribute=function(k,v){return poe.call(this,k,['href','src','srcset'].includes(k)?destino(String(v)):v)};
Object.defineProperty(HTMLAnchorElement.prototype,'href',{configurable:true,get(){return new URL(this.getAttribute('href'),location.href).href},set(v){this.setAttribute('href',v)}});
const empurra=history.pushState.bind(history);history.pushState=(a,b,u)=>empurra(a,b,comBase(u));
const busca=window.fetch.bind(window);
window.fetch=(u,o)=>{const f={'/api/eu':'eu','/api/analises/exemplo':'analise','/api/analises/exemplo/relatorio':'relatorio'}[u];
  return f?busca(`${BASE}/exemplo/${f}.json`):Promise.resolve(new Response('{"detail":"isto não funciona na demonstração"}',{status:400}))};
function entrarDemo(){document.title='Cadastro ainda fechado | Papero Licita';
  por('estreita',el('h1',{},'O cadastro ainda não abriu'),el('p',{},'Esta é uma demonstração com um edital real já analisado. O envio de arquivos fica pronto quando o site for para o servidor dele.'),
    el('div',{class:'lin'},el('a',{class:'bt p',href:'/a/exemplo'},'Ver o exemplo'),el('a',{class:'bt',href:REPO},'Rodar no seu computador')))}
const REPO='https://github.com/beatrizalmeidaf/papero-licita';
/* o destaque, que no site vem desenhado na imagem */
new MutationObserver(()=>{const i=document.querySelector('#folha>img[src*="#"]');if(!i)return;
  const caixa=document.createElement('div');caixa.className='pagina';i.replaceWith(caixa);caixa.append(i);
  const risca=()=>{const[a,b,c,d]=i.src.split('#')[1].split(',').map(Number),x=200/i.naturalWidth,y=200/i.naturalHeight,m=document.createElement('div');m.className='risco';
    Object.assign(m.style,{left:(a-2)*x+'%',top:(b-1.5)*y+'%',width:(c-a+4)*x+'%',height:(d-b+3)*y+'%'});caixa.append(m)};
  i.complete&&i.naturalWidth?risca():i.addEventListener('load',risca)}).observe(document.body,{childList:true,subtree:true});
