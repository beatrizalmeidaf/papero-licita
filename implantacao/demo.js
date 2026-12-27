'use strict';
/* Demonstração sem servidor: as respostas da API viram arquivos prontos (ver demo.py). */
const BASE=document.documentElement.dataset.base,EXEMPLOS=JSON.parse(document.documentElement.dataset.exemplos);
const comBase=u=>u.startsWith('/')&&!u.startsWith(BASE+'/')?BASE+u:u;
const caminho=()=>location.pathname.slice(BASE.length).replace(/\/$/,'')||'/';
function destino(u){
  if(!u.startsWith('/'))return u;
  const m=u.match(/^\/api\/analises\/([\w-]+)\/(relatorio\.pdf|marcado|pdf|folha)/),e=m&&EXEMPLOS[m[1]];
  if(e&&m[2]==='relatorio.pdf')return`${BASE}/dados/${m[1]}/relatorio.pdf`;
  if(e&&m[2]==='marcado')return`${BASE}/dados/${m[1]}/${e.marcado}`;
  if(e&&m[2]==='pdf')return e.pncp;
  if(e){const q=new URLSearchParams(u.split('?')[1]),c=q.get('caixa');return`${BASE}/dados/${m[1]}/folhas/${e.docs.indexOf(q.get('nome'))}-${q.get('p')}.webp${c?'#'+c:''}`}
  return comBase(u)}
const poe=Element.prototype.setAttribute;
Element.prototype.setAttribute=function(k,v){if(k==='download'&&!v&&this.getAttribute(k))return;if(k==='href'&&/\/marcado$/.test(v))poe.call(this,'download',destino(String(v)).split('/').pop().replace('marcado','edital-marcado'));return poe.call(this,k,['href','src','srcset'].includes(k)?destino(String(v)):v)};
Object.defineProperty(HTMLAnchorElement.prototype,'href',{configurable:true,get(){return new URL(this.getAttribute('href'),location.href).href},set(v){this.setAttribute('href',v)}});
const empurra=history.pushState.bind(history);history.pushState=(a,b,u)=>empurra(a,b,comBase(u));
const busca=window.fetch.bind(window);
window.fetch=(u,o)=>{const m=u.match(/^\/api\/analises\/([\w-]+)(\/relatorio)?$/),f=u==='/api/eu'?'eu':m&&EXEMPLOS[m[1]]&&`${m[1]}/${m[2]?'relatorio':'analise'}`;
  return f?busca(`${BASE}/dados/${f}.json`):Promise.resolve(new Response('{"detail":"isto não funciona na demonstração"}',{status:400}))};
function entrarDemo(){document.title='Cadastro ainda fechado | Papero Licita';
  por('estreita',el('h1',{},'O cadastro ainda não abriu'),el('p',{},'Esta é uma demonstração com licitações reais já analisadas. O envio de arquivos fica pronto quando o site for para o servidor dele.'),
    el('div',{class:'lin'},el('a',{class:'bt p',href:'/exemplos'},'Ver os exemplos'),el('a',{class:'bt',href:REPO},'Rodar no seu computador')))}
const REPO='https://github.com/beatrizalmeidaf/papero-licita';
/* o destaque, que no site vem desenhado na imagem */
new MutationObserver(()=>{const i=document.querySelector('.pag>img[src*="#"]:not([data-r])');if(!i)return;i.dataset.r=1;
  const[a,b,c,d]=i.src.split('#')[1].split(',').map(Number),x=200/i.naturalWidth,y=200/i.naturalHeight,m=document.createElement('div');m.className='risco';
  Object.assign(m.style,{left:(a-2)*x+'%',top:(b-1.5)*y+'%',width:(c-a+4)*x+'%',height:(d-b+3)*y+'%'});i.after(m)}).observe(document.body,{childList:true,subtree:true});
