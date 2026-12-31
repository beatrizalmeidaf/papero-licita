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
const troca_=history.replaceState.bind(history);history.replaceState=(a,b,u)=>troca_(a,b,u==null?u:comBase(String(u)));
const busca=window.fetch.bind(window);
/* o painel: a análise aberta a partir dele continua com o menu dele */
let veioDoPainel=(()=>{try{return sessionStorage.getItem('papero-painel')==='1'}catch{return false}})();const anotaPainel=()=>{try{sessionStorage.setItem('papero-painel',veioDoPainel?'1':'')}catch{}};
const noPainel=p=>{if(/^\/(hoje|indicadores|orgaos|licitacoes|radar|abertas|contratos|documentos|atestados|balanco|pedidos|precos|recebimentos|concorrentes|sancoes)/.test(p))veioDoPainel=true;else if(!p.startsWith('/a/'))veioDoPainel=false;anotaPainel();return veioDoPainel};
const TELA_P=[[/^\/api\/empresas$/,'empresas'],[/^\/api\/painel\//,'painel'],[/^\/api\/empresas\/[^/]+\/(contratos|papeis|licitacoes|radar|abertas|atestados|balanco|pedidos|recebimentos|concorrentes|sancoes|indicadores)$/,1],[/^\/api\/orgaos\/(\d{14})/,1,'orgao-'],[/^\/api\/contratos\/([\w-]+)\/cobranca$/,1,'n-'],[/^\/api\/contratos\/([\w-]+)\/reajuste$/,1,'r-'],[/^\/api\/contratos\/([\w-]+)$/,1,'c-']];
const doPainel=u=>{for(const[p,n,a='']of TELA_P){const m=u.match(p);if(m)return'painel/'+a+(n===1?m[1]:n)}};
/* a busca com as palavras de quem visita: roda no navegador, sobre um recorte do PNCP por estado (recorte.py).
   Mesmas regras do servidor (radar.py e abertas.py), menos o que ele confere na hora: aditivos, plano anual e itens. */
let BUSCA_=null;const LIDOS={};
const leva=n=>LIDOS[n]=LIDOS[n]||busca(`${BASE}/dados/busca/${n}.json`).then(r=>{if(!r.ok)throw Error(n);return r.json()}).catch(e=>{delete LIDOS[n];throw e});
const dobra=t=>t.normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase().replace(/\s+/g,' ').trim();
const casos=fs=>fs.map(f=>[f,(dobra(f).match(/[a-z0-9]+/g)||[]).map(p=>new RegExp('\\b'+p))]).filter(([,p])=>p.length);
const endereco=c=>{const m=c.match(/^(\d{14})-(\d)-(\d+)\/(\d{4})$/);return`https://pncp.gov.br/app/${m[2]==='1'?'editais':'contratos'}/${m[1]}/${m[4]}/${Number(m[3])}`};
async function procura(qual,BUSCA){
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
/* o CNPJ na página inicial. As mesmas contas de gestao.py e raiox.py (conferidas uma contra a outra em benchmark/confere_raiox.py):
   os contratos vêm do recorte publicado aqui; os aditivos, do PNCP, na hora. */
const RX=(()=>{
  const dia=v=>{v=String(v||'').slice(0,10);return/^\d{4}-\d\d-\d\d$/.test(v)&&!isNaN(new Date(v+'T12:00Z'))&&new Date(v+'T12:00Z').toISOString().startsWith(v)&&v>='1950'&&v<'2151'?v:null};
  const mais=(d,n)=>new Date(Date.parse(d+'T12:00Z')+n*864e5).toISOString().slice(0,10),entre=(a,b)=>Math.round((Date.parse(b+'T12:00Z')-Date.parse(a+'T12:00Z'))/864e5);
  const anos=(d,n)=>{const[a,m,x]=d.split('-').map(Number),u=new Date(Date.UTC(a+n,m,0)).getUTCDate();return`${String(a+n).padStart(4,'0')}-${String(m).padStart(2,'0')}-${String(Math.min(x,u)).padStart(2,'0')}`};
  const br=d=>d.split('-').reverse().join('/'),PRO=/prorrog|vigencia|prazo (do contrato|contratual|de execucao)|renova(cao|r)\b|dilacao/,REA=/reajust|repactua|\bipca\b|\binpc\b|\bigp-?m\b/,REQ=/reequilibrio|revisao (?:dos? |de )?(?:preco|valor)/,RES=/rescis|extincao|distrato/,SAL=/ressalv|sem prejuizo d[oe][^.;]{0,40}reajust/;
  const texto=(t,...ks)=>dobra(ks.map(k=>String(t[k]||'')).join(' '));
  function noTexto(x,novo,ass){const ds=[...x.matchAll(/\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b/g)].map(m=>dia(`${m[3]}-${m[2].padStart(2,'0')}-${m[1].padStart(2,'0')}`)).filter(Boolean).sort(),d=ds.at(-1),p=d&&Math.abs(entre(d,novo));return d&&p>3&&p<=200&&d>(ass?mais(ass,60):'0001-03-02')?d:null}
  function vigencia(c,ts){const base=dia(c.fim),pro=[];let fim=base,resc=null,duv=[],pend=null;
    const ord=t=>[String(t.dataAssinatura||t.dataPublicacaoPncp||'').slice(0,10),t.sequencialTermoContrato||0];
    for(const t of[...(ts||[])].sort((a,b)=>{const[x,m]=ord(a),[y,n]=ord(b);return x<y?-1:x>y?1:m-n})){
      const nome=`${t.tipoTermoContratoNome||'termo'} ${t.numeroTermoContrato||t.sequencialTermoContrato||''}`.trim(),x=texto(t,'objetoTermoContrato','informativoObservacao','informacaoComplementar'),novo=dia(t.dataVigenciaFim),ass=dia(t.dataAssinatura),diz=!!t.qualificacaoVigencia;
      if(RES.test(dobra(t.tipoTermoContratoNome||''))){resc=novo||ass||dia(t.dataPublicacaoPncp);continue}
      if(ass&&(diz||novo&&PRO.test(x))&&!(novo&&base&&novo<base))pro.push({nome,data:ass,ressalva:SAL.test(x)});
      if(novo&&(!fim||novo>=fim)){if(diz||PRO.test(x)){fim=novo;duv=[];pend=null;const d=noTexto(x,novo,ass);if(d)duv.push([`o ${nome} tem ${br(novo)} no campo da data, mas ${br(d)} no texto`,d])}else if(novo!==fim)duv.push([`o ${nome} traz a data ${br(novo)}, mas não diz que prorroga`,novo])}
      else if(novo&&diz)duv.push([`o ${nome} traz uma data anterior, ${br(novo)}`,novo]);
      else if(!novo&&diz){duv.push([`o ${nome} muda o prazo, mas o PNCP não traz a nova data`,null]);pend=ass||fim}
      else if(!novo&&fim&&ass&&entre(ass,fim)>=-30&&entre(ass,fim)<=90&&!t.qualificacaoAcrescimoSupressao&&dobra(nome).includes('aditivo'))duv.push([`o ${nome} foi assinado perto do fim e não traz data: pode ser prorrogação`,null])}
    return{fim,resc,prorrogou:pro,conferir:duv.map(d=>d[0])}}
  /* gestao.py: valor_atual */
  function valorAtual(c,ts,ult,hoje){const v=c.valor||0,o=t=>[String(t.dataAssinatura||'').slice(0,10),t.sequencialTermoContrato||0];let a=null;for(const t of[...(ts||[])].sort((p,q)=>{const[x,m]=o(p),[y,n]=o(q);return x<y?-1:x>y?1:m-n})){const d=dia(t.dataAssinatura),n=t.valorGlobal||0;if(ult&&d&&ult<=d&&d<=hoje&&v>0&&.7*v<=n&&n<=1.3*v)a=n}return a!==v?a:null}
  function reajuste(c,ts,v,hoje){const base=dia(c.assinatura)||dia(c.inicio),fim=v.fim;if(!base||!fim||v.resc||fim<mais(anos(base,1),30))return null;let ult=null,req=null;
    for(const t of ts||[]){const d=dia(t.dataAssinatura);if(!d||d>hoje)continue;const x=texto(t,'objetoTermoContrato','informativoObservacao'),q=REQ.test(x);if(REA.test(x)||t.qualificacaoReajuste&&!q){if(!ult||d>ult)ult=d}else if(q&&(!req||d>req))req=d}
    let n=1;while(anos(base,n)<mais(hoje,-60))n++;let prox=anos(base,n),pas=n>1?anos(base,n-1):null;const tratado=a=>!!ult&&ult>=mais(a,-120);
    if(prox<=mais(hoje,120)&&tratado(prox)){prox=anos(base,n+1);pas=null}if(pas&&tratado(pas))pas=null;const data=mais(prox,30)<=fim?prox:null,ano=data&&data<=hoje?data:pas;return{data,de:contarDe(base,ult),passado:pas,ultimo:ult,valor:valorAtual(c,ts,ult,hoje),reequilibrio:ano&&req&&req>anos(ano,-1)?req:null}}
  const somaMes=(d,n)=>{const[a,m,x]=d.split('-').map(Number),k=a*12+m-1+n,y=Math.floor(k/12),z=k%12;return`${y}-${String(z+1).padStart(2,'0')}-${String(Math.min(x,new Date(Date.UTC(y,z+1,0)).getUTCDate())).padStart(2,'0')}`};
  /* gestao.py: meses_do_valor */
  function cobre(c,ts){const a=dia(c.inicio)||dia(c.assinatura),b=dia(c.fim);if(!a||!b||b<=a)return[0,false];const ms=(x,y)=>entre(x,y)/30.4375,todo=Math.max(1,Math.round(ms(a,b))),v=c.valor||0,o=t=>[String(t.dataAssinatura||'').slice(0,10),t.sequencialTermoContrato||0];
    for(const t of[...(ts||[])].sort((p,q)=>{const[x,m]=o(p),[y,n]=o(q);return x<y?-1:x>y?1:m-n})){const de=dia(t.dataVigenciaInicio),ate=dia(t.dataVigenciaFim),ass=dia(t.dataAssinatura);if(!ate||!(t.qualificacaoVigencia||PRO.test(texto(t,'objetoTermoContrato'))))continue;if(ate>mais(b,5))return[todo,false];
      if(!de||ms(a,de)<1||ms(de,ate)<1){if(todo>12&&ass&&ms(a,ass)>=5)return[todo,true];continue}
      const n=t.valorGlobal||0,r=v>0&&n>0?n/ms(de,ate)/(v/ms(a,de)):0;if(r>=.7&&r<=1.5)return[Math.max(1,Math.round(ms(a,de))),false];return[todo,todo>12&&!(v>0&&n>0&&n/v>=.7&&n/v<=1.5)]}return[todo,false]}
  /* reajuste.py: parcelas */
  function parcelas(dif,ms,desde,hoje,fim){const f=fim&&mais(fim,1),ints=ate=>{let n=0;while(somaMes(desde,n+1)<=ate)n++;return n},n=ints(f&&f<hoje?f:hoje),restam=f?ints(f):null,c=Math.floor((2*Math.round(dif*100)+ms)/(2*ms));return{mes:c/100,restam,ate_fim:f?c*restam/100:null,fim:fim||null,desde,meses_atraso:n,atrasado:c*n/100}}
  const fez=(r,hoje)=>!r?null:r.data&&r.data<=hoje?r.data:r.passado;
  function estima(c,ano,I,hoje,fim,req,de,atual,n){const valor=atual||c.valor;if(!ano||!n||!(valor>0&&valor<=1e10)||c.mao||req)return null;
    const r=conta(I,de,valor,ano);if(r.motivo||r.percentual<=0)return null;const i=dia(c.inicio),p=parcelas(r.diferenca,n,i&&i>ano?i:ano,hoje,fim);return{percentual:r.percentual,mes:p.mes,atrasado:p.atrasado}}
  const doze=I=>{const k=Object.keys(I).sort().slice(-12);return k.length<12?0:Math.floor((k.reduce((f,m)=>f*(1+ +I[m]/100),1)-1)*1e6+.5)/1e4};
  const projeta=(c,p,atual,n)=>{const v=atual||c.valor;return p>0&&n&&v>0&&v<=1e10&&!c.mao?Math.floor(v*p/n+.5)/100:null};
  function resumir(cs,termos,I,hoje){const out=[],pc=doze(I),ate=mais(hoje,365);for(const c of cs){const ts=termos[c.controle]??null,v=vigencia(c,ts);if(v.resc&&v.resc<=hoje||!v.fim||v.fim<hoje||dia(c.inicio)>hoje)continue;const r=reajuste(c,ts,v,hoje),ano=fez(r,hoje);
      out.push({controle:c.controle,orgao:c.orgao,objeto:c.objeto,valor:c.valor,inicio:c.inicio,uf:c.uf??null,municipio:c.municipio??null,fim:v.fim,conferido:!!ts,fez_ano:ano,vezes:c.vezes||1,mao:!!c.mao,proximo:r?.data>hoje?r.data:null,estimativa:ts?estima(c,ano,I,hoje,v.fim,r?.reequilibrio,r?.de,r?.valor,cobre(c,ts)[0]):null,conferir:v.conferir.slice(0,1),reequilibrio:r?.reequilibrio||null,projecao:r?.data>hoje&&r.data<=ate&&!ano?projeta(c,pc,r.valor,cobre(c,ts)[0]):null})}
    const k=x=>[x.fez_ano&&x.conferido?0:1,-(x.estimativa?.mes||0),x.fim,x.controle];out.sort((a,b)=>{const p=k(a),q=k(b);for(let i=0;i<4;i++)if(p[i]!==q[i])return p[i]<q[i]?-1:1;return 0});
    const ok=out.filter(x=>x.fez_ano&&x.conferido),s=(L,f)=>Math.round(L.reduce((t,x)=>t+(f(x)||0),0)*100)/100;
    return{em_vigor:out.length,valor:s(out,x=>x.valor<=1e10?x.valor:0),fizeram_ano:ok.length,por_mes:s(ok,x=>x.estimativa?.mes),atrasado:s(ok,x=>x.estimativa?.atrasado),por_conferir:out.filter(x=>x.fez_ano&&!x.conferido).length,projecao:{contratos:out.filter(x=>x.projecao).length,mes:s(out,x=>x.projecao),percentual:pc},contratos:out.slice(0,1000)}}
  const candidatos=(cs,hoje)=>cs.filter(c=>fez(reajuste(c,null,vigencia(c,null),hoje),hoje)).sort((a,b)=>(b.valor||0)-(a.valor||0)||(a.controle<b.controle?-1:1)).slice(0,12);
  /* reajuste.py: contar_de e conta */
  function contarDe(base,ult){let n=0;while(ult&&mais(anos(base,n+1),-120)<=ult)n++;return anos(base,n)}
  function conta(I,de,valor,hoje,fim){if(fim&&anos(de,1)<=mais(fim,-30)&&mais(fim,-30)<hoje)hoje=mais(fim,-30);let n=0;while(anos(de,n+1)<=hoje)n++;if(!n)return{motivo:'cedo',quando:anos(de,1)};
    const[y,m]=de.split('-').map(Number),us=[...Array(12*n)].map((_,k)=>{const j=y*12+m+k;return`${Math.floor(j/12)}-${String(j%12+1).padStart(2,'0')}`}),faltam=us.filter(k=>I[k]==null);us.length-=faltam.length;if(faltam.length&&(faltam.length>2||faltam[0]<=us.at(-1)))return{motivo:'falta',mes:faltam[0]};
    const f=us.reduce((s,k)=>s*(1+I[k]/100),1),o={anos:n,aniversario:anos(de,n),primeiro:us[0],ultimo:us.at(-1),percentual:Math.round((f-1)*1e6)/1e4};if(faltam.length)o.faltam=faltam;if(valor){o.valor=valor;o.novo=Math.round(valor*(1+o.percentual/100)*100)/100;o.diferenca=Math.round((o.novo-valor)*100)/100}return o}
  /* reajuste.py: periodos */
  function periodos(I,de,valor,ms,ini,hoje,fim,pro=[]){const c=conta(I,de,valor,hoje,fim),out=[];for(let k=1;k<=(c.anos||0);k++){const a=anos(de,k),b=k<c.anos?anos(de,k+1):null,ate=conta(I,de,valor,a),ano=conta(I,anos(de,k-1),null,a),x={aniversario:a,primeiro:ano.primeiro,ultimo:ano.ultimo,percentual:ano.percentual,acumulado:ate.percentual,mes:0,meses:0,atrasado:0,ate:b,prorrogou:[...pro].sort((p,q)=>p.data<q.data?-1:p.data>q.data?1:0).find(t=>t.data>=a&&t.data<=hoje)||null},d=ini&&ini>a?ini:a;x.desde=d;
    if(ms&&ate.diferenca>0&&(!b||d<b)){const p=parcelas(ate.diferenca,ms,d,b&&b<hoje?b:hoje,fim);Object.assign(x,{mes:p.mes,meses:p.meses_atraso,atrasado:p.atrasado})}out.push(x)}return out}
  const valido=n=>{if(!/^\d{14}$/.test(n)||/^(\d)\1+$/.test(n))return false;for(const k of[12,13]){const p=(k===12?[]:[6]).concat([5,4,3,2,9,8,7,6,5,4,3,2]);let s=0;for(let i=0;i<k;i++)s+=n[i]*p[i];if(+n[k]!==(s%11<2?0:11-s%11))return false}return true};
  const comParcelas=(r,ms,ini,hoje,fim,I,de,pro)=>{if(ms&&r.diferenca>0)r={...r,...parcelas(r.diferenca,ms,ini&&ini>r.aniversario?ini:r.aniversario,hoje,fim)};if(r.anos){const ps=periodos(I,de,r.valor,ms,ini,hoje,fim,pro);r={...r,periodos:ps,atrasado_total:Math.round(ps.reduce((s,p)=>s+p.atrasado,0)*100)/100}}return r};
  async function um(k){const m=k.match(/^(\d{14})-2-(\d+)\/(\d{4})$/);if(!m)return null;const fim=new AbortController,t=setTimeout(()=>fim.abort(),12e3);
    try{const r=await busca(`https://pncp.gov.br/api/pncp/v1/orgaos/${m[1]}/contratos/${m[3]}/${+m[2]}/termos`,{signal:fim.signal});if(!r.ok)return null;const x=await r.text(),L=x?JSON.parse(x):[];return Array.isArray(L)?L:null}catch{return null}finally{clearTimeout(t)}}
  const diaDe=()=>new Date(Date.now()-108e5).toISOString().slice(0,10),VISTOS={};let BASES;
  /* o contrato aberto na lista: a conta, os dados que a lista encurta e o cadastro da empresa para o ofício */
  async function pede(n,qual,q){
    if(qual==='empresa'){const d=await busca('https://brasilapi.com.br/api/cnpj/v1/'+n).then(r=>r.ok?r.json():{}),MI=['de','da','do','das','dos','e'],s=k=>String(d[k]||'').trim().replace(/\s+/g,' '),bom=t=>t.toLowerCase().split(' ').map((p,i)=>i&&MI.includes(p)?p:p&&p[0].toUpperCase()+p.slice(1)).join(' '),rua=bom((s('descricao_tipo_de_logradouro')+' '+s('logradouro')).trim()),cep=/^\d+$/.test(s('cep'))?s('cep').padStart(8,'0'):'';
      return d.razao_social?{razao:s('razao_social'),cidade:bom(s('municipio')),uf:s('uf'),endereco:[rua+(rua&&s('numero')?', '+s('numero'):''),bom(s('bairro')),+cep?`CEP ${cep.slice(0,5)}-${cep.slice(5)}`:''].filter(Boolean).join(', ')}:{}}
    const x=VISTOS[q.get('controle')];if(!x)throw Error();
    if(qual==='contrato'){const m=x.c.controle.match(/^(\d{14})-2-(\d+)\/(\d{4})$/),d=await busca(`https://pncp.gov.br/api/pncp/v1/orgaos/${m[1]}/contratos/${m[3]}/${+m[2]}`).then(r=>r.ok?r.json():{}).catch(()=>({}));if(!x.ts)x.ts=await um(x.c.controle);
      return{numero:d.numeroContratoEmpenho||'',unidade:d.unidadeOrgao?.nomeUnidade||'',objeto:d.objetoContrato||x.c.objeto,assinatura:x.c.assinatura,fornecedor:d.nomeRazaoSocialFornecedor||'',aditivos:x.ts?x.ts.length:null}}
    const hoje=diaDe(),I=(await BASES).indices,vg=vigencia(x.c,x.ts),rea=reajuste(x.c,x.ts,vg,hoje),ult=rea?.ultimo,dado=Math.max(0,+q.get('meses')||0),[cb,duvida]=cobre(x.c,x.ts),ms=dado||cb,ind=q.get('indice')||'';let de=dia(q.get('de')),onde='informada por você';
    if(!de){const b=dia(x.c.assinatura)||dia(x.c.inicio);de=b&&contarDe(b,ult);onde=de!==b?'aniversário do último reajuste publicado':'assinatura do contrato'}
    const valor=q.get('valor')?+q.get('valor'):rea?.valor||x.c.valor,o={meses:ms||null,meses_duvida:!dado&&duvida,indices:Object.keys(I),lido:'',indice:ind,de,de_onde:onde,valor_pedido:valor,valor_termo:rea?.valor===valor?valor:null,aditivo_valor:(x.ts||[]).some(t=>t.valorAcrescido||t.qualificacaoAcrescimoSupressao)};return!ind||!de?{...o,motivo:ind?'data':'indice'}:{...o,...comParcelas(conta(I[ind],de,valor,hoje,vg.fim),ms,dia(x.c.inicio),hoje,vg.fim,I[ind],de,vg.prorrogou)}}
  /* vendas.py: a busca pública do PNCP, por CNPJ, de qualquer data. Ela derruba parte das conexões: repete com pausa */
  const espera=ms=>new Promise(r=>setTimeout(r,ms)),R=()=>leva('regras');
  async function pncp(q){const u='https://pncp.gov.br/api/search/?'+new URLSearchParams({tipos_documento:'contrato',ordenacao:'-data',pagina:1,tam_pagina:500,status:'todos',...q});
    for(let n=0;;n++){const fim=new AbortController,t=setTimeout(()=>fim.abort(),15e3);try{const r=await busca(u,{signal:fim.signal});if(r.ok)return await r.json();if(r.status<500&&r.status!==429)throw Object.assign(Error(),{fim:1})}catch(e){if(e.fim||n>5)throw e}finally{clearTimeout(t)}if(n>5)throw Error();await espera(400*(n+1))}}
  const curta=(v,n)=>String(v||'').split(/\s+/).filter(Boolean).join(' ').slice(0,n),so=v=>String(v||'').replace(/\D/g,'');
  function daBusca(x,E){const ni=so(x.fornecedor_ni);if(ni.length!==14||!x.numero_controle_pncp||x.cancelado)return null;const o=curta(x.description,500),d=dobra(String(x.description||''));
    return{controle:x.numero_controle_pncp,cnpj:ni,orgao_cnpj:x.orgao_cnpj,orgao:curta(x.orgao_nome,160),municipio:curta(x.municipio_nome,80),uf:x.uf??null,tipo:x.tipo_contrato_nome,objeto:o,valor:x.valor_global,assinatura:dia(x.data_assinatura),inicio:dia(x.data_inicio_vigencia),fim:dia(x.data_fim_vigencia),compra:x.numero_contratacao,receita:E.receita.test(d)&&!E.nao.test(d)?1:0,mao:E.mao.test(dobra(o))}}
  async function buscar(n,E){let j=await pncp({q:n,ordenacao:'relevancia',tam_pagina:100}),compras=0,total=j.total||0;const meu=x=>so(x.fornecedor_ni)===n;let L=(j.items||[]).filter(meu);
    if(total>L.length){let todos=0;if(L.length){const f=L[0].fornecedor_id;j=await pncp({q:n,fornecedores:f});todos=j.total||0;L=j.items||[];for(let p=2;L.length<Math.min(todos,1000)&&j.items?.length;p++){j=await pncp({q:n,fornecedores:f,pagina:p});L.push(...j.items||[])}L=L.filter(meu)}compras=Math.max(0,total-todos);total=todos}
    return{linhas:L.map(x=>daBusca(x,E)).filter(Boolean),total,compras}}
  /* raiox.py: chave e em_vigor */
  const eContrato=c=>!/^(empenho|nota)/.test(dobra(c.tipo||'')),chave=c=>c.compra&&c.valor?[c.cnpj.slice(0,8),c.orgao_cnpj,c.compra,c.valor,c.assinatura,c.fim].join('|'):c.controle,porControle=L=>[...L].sort((a,b)=>a.controle<b.controle?-1:1);
  function emVigor(L,hoje){const v=new Map;for(const c of porControle(L)){const g=vigencia(c,null);if(!eContrato(c)||c.receita||!g.fim||g.fim<hoje||dia(c.inicio)>hoje)continue;const k=chave(c);if(!v.has(k))v.set(k,{...c,vezes:0});v.get(k).vezes++}return[...v.values()]}
  function historia(L,hoje){const v=new Map,anos=new Map,orgaos=new Map;for(const c of porControle(L)){const d=dia(c.assinatura||c.inicio);if(!c.receita&&d&&d<=hoje&&!v.has(chave(c)))v.set(chave(c),[+d.slice(0,4),c.orgao||'',c.valor>0&&c.valor<=1e10?c.valor:0])}
    for(const[a,o,x]of v.values())for(const[m,k]of[[anos,a],[orgaos,o]]){const y=m.get(k)||[0,0];m.set(k,[y[0]+1,y[1]+x])}const c2=x=>Math.round(x*100)/100,arr=m=>[...m].map(([k,[n,x]])=>[k,n,c2(x)]);
    return{contratos:v.size,valor:c2([...anos.values()].reduce((s,x)=>s+x[1],0)),orgaos:orgaos.size,por_ano:arr(anos).sort((a,b)=>a[0]-b[0]),por_orgao:arr(orgaos).sort((a,b)=>b[2]-a[2]||(a[0]<b[0]?-1:1)).slice(0,8)}}
  /* assunto.py e ramo.py */
  let AS;const assunto=async()=>AS=AS||R().then(r=>{const C=new Set(r.comum),pr=r.praxe.map(p=>new RegExp(p,'g')),ca=new RegExp(r.cauda,'g'),f=new RegExp(r.fim),M=new Map;
    const rz=t=>(t.match(/[a-z]{4,}/g)||[]).filter(d=>!C.has(d)).map(d=>{const x=d.replace(f,'');return(x.length>=4?x:d).slice(0,8)}),nucleo=o=>{let t=dobra(o);for(const p of pr)t=t.replace(p,' ');for(const m of t.matchAll(ca))if(rz(t.slice(0,m.index)).length)return t.slice(0,m.index);return t};
    return{r,raizes:o=>{let x=M.get(o);if(!x)M.set(o,x=new Set(rz(nucleo(o))));return x},peso:k=>Math.log((r.n+1)/(1+(r.vezes[k]||1)))+.1}});
  const ligam=(x,y,peso)=>{const s=z=>{let t=0;for(const k of z)t+=peso(k);return t},c=[...x].filter(k=>y.has(k));if(!c.length)return 0;const a=s(c)/s(x),b=s(c)/s(y);return(Math.max(a,b)+Math.min(a,b))/2};
  async function parecidos(L,cs,A){const meus=[...new Map(cs.filter(c=>c.objeto).map(c=>[c.objeto,c]))].slice(0,A.r.objetos).map(([o,c])=>[A.raizes(o),c]).filter(([r])=>r.size>1),onde=new Map,out=[];meus.forEach(([r],n)=>{for(const k of r)onde.set(k,[...onde.get(k)||[],n])});
    for(const[i,x]of L.entries()){if(i%1500===1499)await espera(0);const r=A.raizes(x.objeto||''),v=new Map;for(const k of r)for(const n of onde.get(k)||[])v.set(n,(v.get(n)||0)+1);let nota=0,q=0;for(const[n,k]of v)if(k>1){const y=ligam(r,meus[n][0],A.peso);if(y>nota||y===nota&&n<q){nota=y;q=n}}if(nota>=A.r.parece)out.push({...x,parecida:Math.round(nota*100)/100,com:meus[q][1].orgao})}return out}
  async function ramo(n){const L=(TUDO[n]||[]).filter(c=>!c.receita).sort((a,b)=>(a.assinatura||'')===(b.assinatura||'')?a.controle<b.controle?1:-1:(a.assinatura||'')<(b.assinatura||'')?1:-1),A=await assunto(),v={};for(const c of L)if(c.uf)v[c.uf]=(v[c.uf]||0)+1;
    const ufs=Object.keys(v).sort((a,b)=>v[b]-v[a]||(a<b?-1:1)).slice(0,A.r.estados),nada={ufs:[],brasil:false,abertas:[],n_abertas:0,acabando:[],n_acabando:0};if(!ufs.length)return nada;
    const G=await leva('indice'),agora=new Date(Date.now()-108e5).toISOString().slice(0,19),cli=new Set(L.map(c=>c.orgao_cnpj)),ord=(a,b)=>b.parecida-a.parecida||(a.fim<b.fim?-1:a.fim>b.fim?1:a.controle<b.controle?-1:1),le=async(t,us)=>(await Promise.all(us.filter(u=>G.arquivos.includes(t+u)).map(async u=>(await leva(t+u)).map(l=>({controle:l[0],orgao_cnpj:l[1],orgao:l[2],municipio:l[3],uf:u,objeto:l[4],valor:l[5],...t==='a-'?{modalidade:G.modalidades[l[6]]||'',fim:l[9]}:{fim:l[7]}}))))).flat();
    const abre=async us=>parecidos((await le('a-',us)).filter(x=>x.fim>agora),L,A);let la=await abre(ufs);const brasil=la.length<A.r.poucas;if(brasil)la=await abre(G.arquivos.filter(a=>a.startsWith('a-')).map(a=>a.slice(2)));la.sort(ord);
    const meusC=new Set(L.map(c=>c.controle)),g=new Map;for(const c of(await parecidos((await le('r-',ufs)).filter(c=>!meusC.has(c.controle)),L,A)).sort(ord)){const k=[c.orgao_cnpj,c.fim,c.objeto.slice(0,80).toLowerCase()].join('|');if(!g.has(k))g.set(k,{...c,valor:0});const y=g.get(k);y.valor=Math.round((y.valor+(c.valor||0))*100)/100}
    const sai=x=>({...x,valor:x.valor||null,cliente:cli.has(x.orgao_cnpj)});return{ufs,brasil,abertas:la.slice(0,A.r.mostra).map(x=>({...sai(x),pncp:endereco(x.controle)})),n_abertas:la.length,acabando:[...g.values()].slice(0,A.r.mostra).map(sai),n_acabando:g.size}}
  const TUDO={};
  async function ver(n){const hoje=diaDe(),J=u=>busca(`${BASE}/dados/cnpj/${u}.json`).then(r=>{if(!r.ok)throw Error(u);return r.json()}),[B,S,E]=await Promise.all([BASES=BASES||J('base').catch(e=>{BASES=null;throw e}),J(n.slice(5,8)),R().then(r=>({receita:RegExp(r.receita),nao:RegExp(r.nao_receita),mao:RegExp(r.mao)}))]),P=await buscar(n,E).catch(()=>null);
    /* do recorte, só o que a busca não trouxe: filiais, ou tudo se ela não respondeu */
    const L=P?.linhas||[],tem=new Set(L.flatMap(c=>[c.controle,[c.orgao_cnpj,c.valor,c.assinatura,c.fim].join('|')])),resto=(S[n.slice(0,8)]||[]).map(([controle,orgao,objeto,valor,assinatura,inicio,fim,vezes,mao,uf,municipio])=>({controle,cnpj:n,orgao_cnpj:controle.slice(0,14),orgao,objeto,valor,assinatura,inicio,fim,vezes,mao,uf,municipio})).filter(c=>c.fim>=hoje&&!tem.has(c.controle)&&!tem.has([c.orgao_cnpj,c.valor,c.assinatura,c.fim].join('|')));
    TUDO[n]=[...L,...resto];const cs=[...emVigor(L,hoje),...resto],fila=candidatos(cs,hoje),termos={};
    await Promise.all([0,1,2].map(async()=>{for(let c;c=fila.shift();)termos[c.controle]=await um(c.controle)}));for(const c of cs)VISTOS[c.controle]={c,ts:termos[c.controle]};return{...resumir(cs,termos,B.indices.IPCA,hoje),historico:historia(TUDO[n],hoje),fonte:{pncp:!!P,total:P?.total||0,lidos:L.length,compras:P?.compras||0},cobertura:B.cobertura}}
  return{valido,termos:um,ver,ramo,resumir,emVigor,historia,daBusca,parecidos,assunto,pede,conta,contarDe,parcelas,periodos,vigencia,cobre}})();
/* os pedidos mudam de etapa só nesta visita */
const MEXEU={};
async function comPedidos(u){const le=n=>busca(`${BASE}/dados/painel/${n}.json`).then(r=>r.json()),D=await le('pedidos'),m=u.match(/^\/api\/contratos\/([\w-]+)$/),soma=(L,k)=>Math.round(L.reduce((s,x)=>s+(x[k]||0),0)*100)/100;
  const ficha=x=>({contrato:x.contrato,orgao:x.orgao,numero:x.numero,objeto:x.objeto,fim:x.fim}),P=new Map(D.pedidos.map(x=>[x.contrato,x]));let Z=D.a_pedir;
  for(const[i,p]of Object.entries(MEXEU)){const x=P.get(i)||Z.find(y=>y.contrato===i);Z=Z.filter(y=>y.contrato!==i);p?P.set(i,{...x&&ficha(x),...p}):P.delete(i)}
  const L=[...P.values()].sort((a,b)=>b.parado-a.parado),funil={a_pedir:{n:Z.length,mes:soma(Z,'mes'),parado:soma(Z,'parado')}};for(const k in D.etapas){const v=L.filter(x=>x.estado===k);funil[k]={n:v.length,mes:soma(v,'mes'),parado:soma(v,'parado')}}
  if(m){const c=await le('c-'+m[1]);return m[1]in MEXEU?{...c,pedido:MEXEU[m[1]]}:c}
  if(u.startsWith('/api/painel/'))return{...await le('painel'),pedidos:funil};return{...D,a_pedir:Z,pedidos:L,funil}}
async function mudaPedido(i,d){const c=await comPedidos('/api/contratos/'+i),a=c.pedido||{};if(!d.estado){MEXEU[i]=null;return{pedido:null}}
  const p={processo:'',nota:'',antes:0,percentual:0,protocolado:EU.hoje,contrato:i,...a,...d};p.protocolado=p.protocolado||EU.hoje;if(!a.mes)p.parado=RX.parcelas(p.mes,1,p.desde,EU.hoje,c.s.fim).atrasado+p.antes;return{pedido:MEXEU[i]=p}}
/* o que a pessoa faz no exemplo vale até fechar a aba */
const SESSAO={lidos:new Set,contratos:{},mesas:{}},FEITO=[],anota=(link,fez)=>FEITO.unshift({id:FEITO.length+1,quando:Date.now()/1e3,quem:'você, nesta visita',empresa:'',link,fez});
const pronta=x=>Promise.resolve(new Response(JSON.stringify(x))),recusa=(c,t)=>Promise.resolve(new Response(JSON.stringify({detail:t}),{status:c})),doExemplo=n=>busca(`${BASE}/dados/${n}.json`).then(r=>{if(!r.ok)throw Error('não foi possível carregar o exemplo');return r.json()});
async function ajusta(i,d){const c=await doExemplo('painel/c-'+i),a=SESSAO.contratos[i]||{},L={responsavel:'responsável',nota:'anotação'};
  for(const k in d)if(!(k in L)&&k!=='fora'&&String(d[k]||'')!==String(c.ajustes[k]||''))throw Error('no exemplo, as datas e os valores não mudam. Dá para mudar o responsável, a anotação e ocultar o contrato');
  const n={...a,...Object.fromEntries(Object.keys(L).filter(k=>k in d).map(k=>[k,d[k]])),...('fora'in d?{fora:d.fora}:{})};SESSAO.contratos[i]=n;
  for(const k in L)if(k in d&&String(d[k]||'')!==String((a[k]??c.ajustes[k])||''))anota('/contratos/'+i,L[k]+': '+(d[k]||'vazio'));if('fora'in d)anota('/contratos/'+i,d.fora?'ocultou da lista':'voltou a mostrar');return{ok:true}}
/* os aditivos de cada contrato do exemplo, perguntados ao PNCP agora e comparados com os que estão aqui */
async function confereContratos(){const D=await doExemplo('painel/contratos'),fila=[...D.contratos],novos=[];let ok=0;
  await Promise.all([0,1,2].map(async()=>{for(let c;c=fila.shift();){const[o,ano,n]=(c.pncp||'').split('/').slice(-3),t=await RX.termos(`${o}-2-${n}/${ano}`);if(!t)continue;ok++;if(t.length>c.n_termos)novos.push(nomeProprio(c.orgao))}}));
  if(!ok)throw Error('o PNCP não respondeu; tente de novo em alguns minutos');const falta=D.contratos.length-ok;
  return{ok:true,recado:`${ok===1?'1 contrato conferido':ok+' contratos conferidos'} no PNCP agora: `+(novos.length?`há aditivo novo em ${novos.join(', ')}.`:'nenhum aditivo novo.')+(falta?` O PNCP não respondeu sobre ${falta}.`:'')}}
async function confereEdital(i){const tinha=await doExemplo(i+'/arquivos'),[c,a,s]=EXEMPLOS[i].pncp.split('/').slice(-3);let L;
  try{const r=await busca(`https://pncp.gov.br/api/pncp/v1/orgaos/${c}/compras/${a}/${s}/arquivos`,{signal:AbortSignal.timeout(15e3)});if(!r.ok)throw 0;L=await r.json()}catch{throw Error('o PNCP não respondeu; tente de novo em alguns minutos')}
  const agora=new Set(L.map(x=>x.sequencialDocumento)),nomes=L.filter(x=>!tinha.some(t=>t[0]===x.sequencialDocumento)).map(x=>'arquivo novo, '+x.titulo),sairam=tinha.filter(t=>!agora.has(t[0])).map(t=>'saiu o arquivo '+t[1]);
  SESSAO.mesas[i]={...SESSAO.mesas[i],conferida:Date.now()/1e3};return{mudou:[...nomes,...sairam]}}
/* as respostas prontas, com o que foi mexido nesta visita */
const ANDA_P=['protocolado','analise'];
async function comSessao(u,r){let m;if(!r.ok)return r;
  if(u.startsWith('/api/painel/')&&SESSAO.lidos.size){const d=await r.json();return pronta({...d,novidades:d.novidades.filter(x=>!SESSAO.lidos.has(x.id))})}
  if(/^\/api\/empresas\/[^/]+\/contratos$/.test(u)&&(Object.keys(SESSAO.contratos).length||Object.keys(MEXEU).length)){const d=await r.json();
    return pronta({...d,contratos:d.contratos.map(c=>{const s=SESSAO.contratos[c.id],p=MEXEU[c.id],x=c.id in MEXEU?{...c,a_pedir:p?false:!!c.fez_ano,pedido_anda:!!p&&ANDA_P.includes(p.estado)}:c;return s?{...x,fora:s.fora??c.fora,ajustes:{...c.ajustes,...s}}:x})})}
  if((m=u.match(/^\/api\/contratos\/([\w-]+)$/))&&SESSAO.contratos[m[1]]){const c=await r.json(),s=SESSAO.contratos[m[1]];return pronta({...c,fora:s.fora??c.fora,ajustes:{...c.ajustes,...s}})}
  if(/^\/api\/empresas\/[^/]+\/licitacoes$/.test(u)&&Object.keys(SESSAO.mesas).length){const d=await r.json();return pronta({...d,licitacoes:d.licitacoes.map(x=>({...x,...SESSAO.mesas[x.id]}))})}
  if((m=u.match(/^\/api\/analises\/([\w-]+)$/))&&SESSAO.mesas[m[1]]){const a=await r.json();return pronta(a.mesa?{...a,mesa:{...a.mesa,...SESSAO.mesas[m[1]]}}:a)}return r}
const responde_=(u,o)=>{const me=(o&&o.method)||'GET';
  const rx=me==='GET'&&u.match(/^\/api\/raiox\/(\d*)(?:\?rapido=1)?$/);if(rx)return RX.valido(rx[1])?RX.ver(rx[1]).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não foi possível baixar os contratos; tente de novo"}',{status:502})):Promise.resolve(new Response('{"detail":"confira o CNPJ: os dígitos não batem"}',{status:400}));
  const ra=me==='GET'&&u.match(/^\/api\/raiox\/(\d{14})\/ramo$/);if(ra)return RX.ramo(ra[1]).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não foi possível buscar agora; tente de novo"}',{status:502}));
  const rp=me==='GET'&&u.match(/^\/api\/raiox\/(\d{14})\/(reajuste|contrato|empresa)(?:\?(.*))?$/);if(rp)return RX.pede(rp[1],rp[2],new URLSearchParams(rp[3])).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não foi possível buscar agora; tente de novo"}',{status:502}));
  const h=u.match(/^\/api\/historico(?:\?link=(.*))?$/);if(h){const l=h[1]&&decodeURIComponent(h[1]);return pronta({itens:FEITO.filter(x=>!l||x.link===l),empresas:{},dias:730})}
  if(u==='/api/avisos/lidos'){for(const i of JSON.parse(o.body).ids)SESSAO.lidos.add(i);return pronta({ok:true})}
  const ct=me==='PUT'&&u.match(/^\/api\/contratos\/([\w-]+)$/);if(ct)return ajusta(ct[1],JSON.parse(o.body)).then(x=>pronta(x),e=>recusa(400,e.message));
  if(me==='POST'&&/^\/api\/empresas\/[^/]+\/atualizar$/.test(u))return confereContratos().then(pronta,e=>recusa(502,e.message));
  const lc=u.match(/^\/api\/licitacoes\/(exemplo[\w-]*)(\/conferir)?$/);
  if(lc&&lc[2])return confereEdital(lc[1]).then(pronta,e=>recusa(502,e.message));
  if(lc&&me==='PUT'){const d=JSON.parse(o.body);SESSAO.mesas[lc[1]]={...SESSAO.mesas[lc[1]],...d};if('decisao'in d)anota('/a/'+lc[1],'decisão: '+({vamos:'vamos disputar',talvez:'em estudo',nao:'não vamos'}[d.decisao]||'em aberto'));else anota('/a/'+lc[1],'mudou '+Object.keys(d).map(k=>({responsavel:'o responsável',nota:'a anotação',sessao:'a data informada',acompanha:'o aviso de mudança'}[k]||k)).join(', '));return pronta({ok:true})}
  if(me==='PUT'&&/\/atribuir$/.test(u))return Promise.resolve(new Response(JSON.stringify({responsavel:JSON.parse(o.body).email})));
  const pd=me==='PUT'&&u.match(/^\/api\/contratos\/([\w-]+)\/pedido$/);if(pd)return mudaPedido(pd[1],JSON.parse(o.body)).then(x=>new Response(JSON.stringify(x)));
  if(me==='GET'&&Object.keys(MEXEU).length&&/^\/api\/(painel\/|contratos\/[\w-]+$|empresas\/[^/]+\/pedidos$)/.test(u))return comPedidos(u).then(x=>new Response(JSON.stringify(x)));
  if(me==='PUT'&&/\/balanco$/.test(u))return Promise.resolve(new Response('{"detail":"na demonstração os números do balanço não mudam"}',{status:400}));
  if(me==='PUT'&&/\/cadastro$/.test(u))return Promise.resolve(new Response('{"ok":true}'));
  if(me!=='GET'&&/^\/api\/resolver$/.test(u))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='PUT'&&/\/abertas$/.test(u)||me==='PUT'&&/\/radar$/.test(u)&&/seguir/.test(o.body))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='PUT'&&/\/radar$/.test(u)){BUSCA_=JSON.parse(o.body);return Promise.resolve(new Response('{"ok":true}'))}
  const rc=me==='POST'&&u.match(/^\/api\/repactuacao\/(convencao|planilha)$/);if(rc)return busca(`${BASE}/dados/painel/${rc[1]}.json`);
  const pr=me==='GET'&&BUSCA_&&u.match(/\/(radar|abertas)$/);if(pr)return procura(pr[1],BUSCA_).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não foi possível baixar os dados da busca; tente de novo"}',{status:502}));
  if(me==='GET'&&doPainel(u))return busca(`${BASE}/dados/${doPainel(u)}.json`);
  const pc=u.match(/^\/api\/empresas\/[^/]+\/precos(?:\?(.*))?$/);
  if(pc){const q=new URLSearchParams(pc[1]),t=(q.get('q')||'limpeza conservação').trim().toLowerCase(),n=['limpeza conservação','limpeza predial'].indexOf(t);return n<0||q.get('ufs')?Promise.resolve(new Response('{"detail":"na demonstração, só dá para ver “limpeza conservação” e “limpeza predial”, em todos os estados"}',{status:400})):busca(`${BASE}/dados/painel/precos${n?'-'+n:''}.json`)}
  const cb=u.match(/^\/api\/contratos\/([\w-]+)\/cobranca\?(.*)$/);
  if(cb){const q=new URLSearchParams(cb[2]);return+q.get('juros')||+q.get('multa')?Promise.resolve(new Response('{"detail":"na demonstração, só dá para trocar o índice"}',{status:400})):busca(`${BASE}/dados/painel/n-${cb[1]}-${q.get('indice')}.json`)}
  const rj=u.match(/^\/api\/contratos\/([\w-]+)\/reajuste\?(.*)$/);
  if(rj){const q=new URLSearchParams(rj[2]);return busca(`${BASE}/dados/painel/r-${rj[1]}${q.get('indice')?'-'+q.get('indice'):''}.json`).then(async r=>{const d=await r.clone().json();
    const igual=(k,f)=>!q.get(k)||f(q.get(k));/* em branco é o que a pessoa não informou */
    return igual('de',v=>v===d.de)&&igual('valor',v=>Math.abs(v-d.valor_pedido)<.01)&&igual('meses',v=>+v===d.meses)?r:new Response('{"detail":"na demonstração, só dá para trocar o índice"}',{status:400})})}
  const m=u.match(/^\/api\/analises\/([\w-]+)(\/relatorio)?$/),f=u==='/api/eu'?'eu':m&&EXEMPLOS[m[1]]&&`${m[1]}/${m[2]?'relatorio':'analise'}`;
  return f?busca(`${BASE}/dados/${f}.json`):Promise.resolve(new Response('{"detail":"isto não funciona na demonstração"}',{status:400}))};
window.fetch=(u,o)=>{const r=responde_(u,o);return o&&o.method&&o.method!=='GET'?r:r.then(x=>comSessao(String(u),x))};
/* o destaque, que no site vem desenhado na imagem */
new MutationObserver(()=>{const i=document.querySelector('.pag>img[src*="#"]:not([data-r])');if(!i)return;i.dataset.r=1;
  const[a,b,c,d]=i.src.split('#')[1].split(',').map(Number),x=200/i.naturalWidth,y=200/i.naturalHeight,m=document.createElement('div');m.className='risco';
  Object.assign(m.style,{left:(a-2)*x+'%',top:(b-1.5)*y+'%',width:(c-a+4)*x+'%',height:(d-b+3)*y+'%'});i.after(m)}).observe(document.body,{childList:true,subtree:true});
