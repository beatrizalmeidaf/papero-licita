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
const noPainel=p=>{if(/^\/(hoje|licitacoes|radar|abertas|contratos|documentos|atestados|precos)/.test(p))veioDoPainel=true;else if(!p.startsWith('/a/'))veioDoPainel=false;return veioDoPainel};
const TELA_P=[[/^\/api\/empresas$/,'empresas'],[/^\/api\/painel\//,'painel'],[/^\/api\/empresas\/[^/]+\/(contratos|papeis|licitacoes|radar|abertas|atestados)$/,1],[/^\/api\/contratos\/([\w-]+)\/reajuste$/,1,'r-'],[/^\/api\/contratos\/([\w-]+)$/,1,'c-']];
const doPainel=u=>{for(const[p,n,a='']of TELA_P){const m=u.match(p);if(m)return'painel/'+a+(n===1?m[1]:n)}};
/* a busca com as palavras de quem visita: roda no navegador, sobre um recorte do PNCP por estado (recorte.py).
   Mesmas regras do servidor (radar.py e abertas.py), menos o que ele confere na hora: aditivos, plano anual e itens. */
let BUSCA=null;const LIDOS={};
const leva=n=>LIDOS[n]=LIDOS[n]||busca(`${BASE}/dados/busca/${n}.json`).then(r=>{if(!r.ok)throw Error(n);return r.json()}).catch(e=>{delete LIDOS[n];throw e});
const dobra=t=>t.normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase().replace(/\s+/g,' ').trim();
const casos=fs=>fs.map(f=>[f,(dobra(f).match(/[a-z0-9]+/g)||[]).map(p=>new RegExp('\\b'+p))]).filter(([,p])=>p.length);
const endereco=c=>{const m=c.match(/^(\d{14})-(\d)-(\d+)\/(\d{4})$/);return`https://pncp.gov.br/app/${m[2]==='1'?'editais':'contratos'}/${m[1]}/${m[4]}/${Number(m[3])}`};
async function procura(qual){
  const pronto=await busca(`${BASE}/dados/painel/${qual}.json`).then(r=>r.json()),G=await leva('indice'),t=qual==='radar'?'r-':'a-',ok=casos(BUSCA.palavras),nao=casos(BUSCA.menos),meus=new Set(pronto.clientes);
  const ufs=G.arquivos.filter(a=>a.startsWith(t)&&(!BUSCA.ufs.length||BUSCA.ufs.includes(a.slice(2)))),tem=(ps,x)=>ps.every(p=>p.test(x)),achados=[];
  for(const[n,ls]of(await Promise.all(ufs.map(async a=>[a.slice(2),await leva(a)]))))for(const l of ls){const x=dobra(l[4]),achou=ok.filter(([,p])=>tem(p,x)).map(([f])=>f);if(achou.length&&!nao.some(([,p])=>tem(p,x)))achados.push([n,l,achou])}
  /* palavra que os textos não usam ou quase não usam: as que começam parecido (assunto.trocas) */
  const trocas={},textos=[];for(const p of new Set(ok.filter(([f])=>!achados.some(a=>a[2].includes(f)&&(a[1][5]==null||a[1][5]>=BUSCA.minimo))).flatMap(([f])=>dobra(f).match(/[a-z0-9]+/g)))){if(p.length<6)continue;if(!textos.length)for(const a of ufs)for(const l of await leva(a))textos.push([dobra(l[4]),l[4]]);
    const usa=new RegExp('\\b'+p),usos=textos.filter(([x])=>usa.test(x)).length,c=new RegExp('\\b'+p.slice(0,Math.max(5,Math.ceil(p.length*.55)))+'[a-z]*','g'),v=new Map,forma={};
    for(const[x,o]of textos)for(const w of new Set((x.match(c)||[]).filter(w=>!w.startsWith(p)))){v.set(w,(v.get(w)||0)+1);forma[w]=forma[w]||((o.match(/\p{L}+/gu)||[]).find(y=>dobra(y)===w)||w).toLowerCase()}
    const teto=Math.max(0,...v.values()),W=[...v.keys()].filter(w=>v.get(w)*20>=teto),boas=W.filter(w=>!W.some(y=>y!==w&&w.startsWith(y))).map(w=>[forma[w],W.filter(y=>y.startsWith(w)).reduce((s,y)=>s+v.get(y),0)]).filter(y=>y[1]>Math.max(1,10*usos-1)).sort((a,b)=>b[1]-a[1]).slice(0,4);if(boas.length||!usos)trocas[p]=boas}
  const base={...pronto,trocas,busca:BUSCA,sugestoes:[],conferindo:false},dia=new Date(EU.hoje+'T12:00'),comum=(uf,l,achou)=>({controle:l[0],orgao:l[2],municipio:l[3],uf,objeto:l[4],valor:l[5],achou,cliente:meus.has(l[1]),pncp:endereco(l[0])});
  if(qual==='abertas'){const agora=new Date(Date.now()-108e5).toISOString().slice(0,19),L=achados.filter(([,l])=>l[9]>agora&&(l[5]==null||l[5]>=BUSCA.minimo)).map(([uf,l,a])=>({...comum(uf,l,a),unidade:'',modalidade:G.modalidades[l[6]]||'',srp:l[7],abre:l[8],fim:l[9],publicado:l[10],portal:'',itens:[],n_itens:0,parecida:0,com:null,analise:'',nao:false})).sort((a,b)=>a.fim<b.fim?-1:1);return{...base,total:L.length,itens:L.slice(0,600)}}
  /* o mesmo objeto, no mesmo órgão e com o mesmo fim, é um caso só */
  const grupos=new Map;for(const[uf,l,a]of achados){const k=[l[1],l[7],dobra(l[4]).slice(0,80)].join('|'),g=grupos.get(k)||[];g.push([uf,l,a]);grupos.set(k,g)}
  const L=[...grupos.values()].map(g=>{g.sort((a,b)=>(b[1][5]||0)-(a[1][5]||0));const[uf,l,a]=g[0],soma=Math.round(g.reduce((s,x)=>s+(x[1][5]||0),0)*100)/100||null;return{...comum(uf,l,a),valor:soma,unidade:'',nome:'omitido na demonstração',inicio:l[6],fim:l[7],dias:Math.round((new Date(l[7]+'T12:00')-dia)/864e5),conferido:false,conferir:[],aditivos:0,mais:g.length-1,segue:false,plano:null}}).filter(x=>x.valor==null||x.valor>=BUSCA.minimo).sort((a,b)=>a.fim<b.fim?-1:1);
  return{...base,total:L.length,itens:L.slice(0,200)}}
window.fetch=(u,o)=>{const me=(o&&o.method)||'GET';
  if(me!=='GET'&&/^\/api\/(resolver|licitacoes\/[\w-]+)$/.test(u))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='PUT'&&/\/abertas$/.test(u)||me==='PUT'&&/\/radar$/.test(u)&&/seguir/.test(o.body))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='PUT'&&/\/radar$/.test(u)){BUSCA=JSON.parse(o.body);return Promise.resolve(new Response('{"ok":true}'))}
  if(me==='POST'&&u==='/api/lote')return Promise.resolve(new Response('{"detail":"na demonstração não dá para mandar ler um edital; veja as licitações já analisadas em Exemplos"}',{status:400}));
  const pr=me==='GET'&&BUSCA&&u.match(/\/(radar|abertas)$/);if(pr)return procura(pr[1]).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não consegui baixar os dados da busca; tente de novo"}',{status:502}));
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
