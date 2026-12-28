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
/* o painel: a análise aberta a partir dele continua com o menu dele */
let veioDoPainel=false;
const noPainel=p=>{if(/^\/(hoje|licitacoes|radar|contratos|documentos|atestados|precos)/.test(p))veioDoPainel=true;else if(!p.startsWith('/a/'))veioDoPainel=false;return veioDoPainel};
const TELA_P=[[/^\/api\/empresas$/,'empresas'],[/^\/api\/painel\//,'painel'],[/^\/api\/empresas\/[^/]+\/(contratos|papeis|licitacoes|radar|atestados)$/,1],[/^\/api\/contratos\/([\w-]+)\/reajuste$/,1,'r-'],[/^\/api\/contratos\/([\w-]+)$/,1,'c-']];
const doPainel=u=>{for(const[p,n,a='']of TELA_P){const m=u.match(p);if(m)return'painel/'+a+(n===1?m[1]:n)}};
window.fetch=(u,o)=>{const me=(o&&o.method)||'GET';
  if(me!=='GET'&&/^\/api\/(resolver|licitacoes\/[\w-]+)$/.test(u))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='PUT'&&/\/radar$/.test(u)&&/seguir/.test(o.body))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='GET'&&doPainel(u))return busca(`${BASE}/dados/${doPainel(u)}.json`);
  const pc=u.match(/^\/api\/empresas\/[^/]+\/precos(?:\?(.*))?$/);
  if(pc){const q=new URLSearchParams(pc[1]),t=(q.get('q')||'limpeza conservação').trim().toLowerCase(),n=['limpeza conservação','limpeza predial'].indexOf(t);return n<0||q.get('ufs')?Promise.resolve(new Response('{"detail":"na demonstração, só dá para ver “limpeza conservação” e “limpeza predial”, em todos os estados"}',{status:400})):busca(`${BASE}/dados/painel/precos${n?'-'+n:''}.json`)}
  const rj=u.match(/^\/api\/contratos\/([\w-]+)\/reajuste\?(.*)$/);
  if(rj){const q=new URLSearchParams(rj[2]);return busca(`${BASE}/dados/painel/r-${rj[1]}${q.get('indice')?'-'+q.get('indice'):''}.json`).then(async r=>{const d=await r.clone().json();
    return q.get('de')===d.de&&Math.abs(q.get('valor')-d.valor_pedido)<.01?r:new Response('{"detail":"na demonstração, só dá para trocar o índice"}',{status:400})})}
  const m=u.match(/^\/api\/analises\/([\w-]+)(\/relatorio)?$/),f=u==='/api/eu'?'eu':m&&EXEMPLOS[m[1]]&&`${m[1]}/${m[2]?'relatorio':'analise'}`;
  return f?busca(`${BASE}/dados/${f}.json`):Promise.resolve(new Response('{"detail":"isto não funciona na demonstração"}',{status:400}))};
function entrarDemo(){document.title='Cadastro ainda fechado | Papero Licita';
  por('estreita',el('h1',{},'O cadastro ainda não abriu'),el('p',{},'Esta é uma demonstração, com licitações e contratos reais já lidos. O envio de arquivos fica pronto quando o site for para o servidor dele.'),
    el('div',{class:'lin'},el('a',{class:'bt p',href:'/exemplos'},'Ver os exemplos'),el('a',{class:'bt',href:REPO},'Rodar no seu computador')))}
const REPO='https://github.com/beatrizalmeidaf/papero-licita';
/* o destaque, que no site vem desenhado na imagem */
new MutationObserver(()=>{const i=document.querySelector('.pag>img[src*="#"]:not([data-r])');if(!i)return;i.dataset.r=1;
  const[a,b,c,d]=i.src.split('#')[1].split(',').map(Number),x=200/i.naturalWidth,y=200/i.naturalHeight,m=document.createElement('div');m.className='risco';
  Object.assign(m.style,{left:(a-2)*x+'%',top:(b-1.5)*y+'%',width:(c-a+4)*x+'%',height:(d-b+3)*y+'%'});i.after(m)}).observe(document.body,{childList:true,subtree:true});
