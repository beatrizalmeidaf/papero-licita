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
const noPainel=p=>{if(/^\/(hoje|licitacoes|radar|abertas|contratos|documentos|atestados|balanco|pedidos|precos)/.test(p))veioDoPainel=true;else if(!p.startsWith('/a/'))veioDoPainel=false;return veioDoPainel};
const TELA_P=[[/^\/api\/empresas$/,'empresas'],[/^\/api\/painel\//,'painel'],[/^\/api\/empresas\/[^/]+\/(contratos|papeis|licitacoes|radar|abertas|atestados|balanco|pedidos)$/,1],[/^\/api\/contratos\/([\w-]+)\/reajuste$/,1,'r-'],[/^\/api\/contratos\/([\w-]+)$/,1,'c-']];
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
  function reajuste(c,ts,v,hoje){const base=dia(c.assinatura)||dia(c.inicio),fim=v.fim;if(!base||!fim||v.resc||fim<mais(anos(base,1),30))return null;let ult=null,req=null;
    for(const t of ts||[]){const d=dia(t.dataAssinatura);if(!d||d>hoje)continue;const x=texto(t,'objetoTermoContrato','informativoObservacao'),q=REQ.test(x);if(REA.test(x)||t.qualificacaoReajuste&&!q){if(!ult||d>ult)ult=d}else if(q&&(!req||d>req))req=d}
    let n=1;while(anos(base,n)<mais(hoje,-60))n++;let prox=anos(base,n),pas=n>1?anos(base,n-1):null;const tratado=a=>!!ult&&ult>=mais(a,-120);
    if(prox<=mais(hoje,120)&&tratado(prox)){prox=anos(base,n+1);pas=null}if(pas&&tratado(pas))pas=null;const data=mais(prox,30)<=fim?prox:null,ano=data&&data<=hoje?data:pas;return{data,de:contarDe(base,ult),passado:pas,ultimo:ult,reequilibrio:ano&&req&&req>anos(ano,-1)?req:null}}
  const somaMes=(d,n)=>{const[a,m,x]=d.split('-').map(Number),k=a*12+m-1+n,y=Math.floor(k/12),z=k%12;return`${y}-${String(z+1).padStart(2,'0')}-${String(Math.min(x,new Date(Date.UTC(y,z+1,0)).getUTCDate())).padStart(2,'0')}`};
  const cobre=c=>{const a=dia(c.inicio)||dia(c.assinatura),b=dia(c.fim);return a&&b&&b>a?Math.max(1,Math.round(entre(a,b)/30.4375)):0};
  /* reajuste.py: parcelas */
  function parcelas(dif,ms,desde,hoje,fim){const f=fim&&mais(fim,1),ints=ate=>{let n=0;while(somaMes(desde,n+1)<=ate)n++;return n},n=ints(f&&f<hoje?f:hoje),restam=f?ints(f):null,c=Math.floor(dif*100/ms+.5);return{mes:c/100,restam,ate_fim:f?c*restam/100:null,fim:fim||null,desde,meses_atraso:n,atrasado:c*n/100}}
  const fez=(r,hoje)=>!r?null:r.data&&r.data<=hoje?r.data:r.passado;
  function estima(c,ano,I,hoje,fim,req,de){const n=cobre(c);if(!ano||!n||!(c.valor>0&&c.valor<=1e10)||c.mao||req)return null;
    const r=conta(I,de,c.valor,ano);if(r.motivo||r.percentual<=0)return null;const i=dia(c.inicio),p=parcelas(r.diferenca,n,i&&i>ano?i:ano,hoje,fim);return{percentual:r.percentual,mes:p.mes,atrasado:p.atrasado}}
  function resumir(cs,termos,I,hoje){const out=[];for(const c of cs){const ts=termos[c.controle]??null,v=vigencia(c,ts);if(v.resc&&v.resc<=hoje||!v.fim||v.fim<hoje||dia(c.inicio)>hoje)continue;const r=reajuste(c,ts,v,hoje),ano=fez(r,hoje);
      out.push({controle:c.controle,orgao:c.orgao,objeto:c.objeto,valor:c.valor,inicio:c.inicio,fim:v.fim,conferido:!!ts,fez_ano:ano,vezes:c.vezes||1,mao:!!c.mao,proximo:r?.data>hoje?r.data:null,estimativa:ts?estima(c,ano,I,hoje,v.fim,r?.reequilibrio,r?.de):null,conferir:v.conferir.slice(0,1),reequilibrio:r?.reequilibrio||null})}
    const k=x=>[x.fez_ano&&x.conferido?0:1,-(x.estimativa?.mes||0),x.fim,x.controle];out.sort((a,b)=>{const p=k(a),q=k(b);for(let i=0;i<4;i++)if(p[i]!==q[i])return p[i]<q[i]?-1:1;return 0});
    const ok=out.filter(x=>x.fez_ano&&x.conferido),s=(L,f)=>Math.round(L.reduce((t,x)=>t+(f(x)||0),0)*100)/100;
    return{em_vigor:out.length,valor:s(out,x=>x.valor<=1e10?x.valor:0),fizeram_ano:ok.length,por_mes:s(ok,x=>x.estimativa?.mes),atrasado:s(ok,x=>x.estimativa?.atrasado),por_conferir:out.filter(x=>x.fez_ano&&!x.conferido).length,contratos:out.slice(0,60)}}
  const candidatos=(cs,hoje)=>cs.filter(c=>fez(reajuste(c,null,vigencia(c,null),hoje),hoje)).sort((a,b)=>(b.valor||0)-(a.valor||0)||(a.controle<b.controle?-1:1)).slice(0,12);
  /* reajuste.py: contar_de e conta */
  function contarDe(base,ult){let n=0;while(ult&&mais(anos(base,n+1),-120)<=ult)n++;return anos(base,n)}
  function conta(I,de,valor,hoje,fim){if(fim&&anos(de,1)<=mais(fim,-30)&&mais(fim,-30)<hoje)hoje=mais(fim,-30);let n=0;while(anos(de,n+1)<=hoje)n++;if(!n)return{motivo:'cedo',quando:anos(de,1)};
    const[y,m]=de.split('-').map(Number),us=[...Array(12*n)].map((_,k)=>{const j=y*12+m+k;return`${Math.floor(j/12)}-${String(j%12+1).padStart(2,'0')}`}),faltam=us.filter(k=>I[k]==null);us.length-=faltam.length;if(faltam.length&&(faltam.length>2||faltam[0]<=us.at(-1)))return{motivo:'falta',mes:faltam[0]};
    const f=us.reduce((s,k)=>s*(1+I[k]/100),1),o={anos:n,aniversario:anos(de,n),primeiro:us[0],ultimo:us.at(-1),percentual:Math.round((f-1)*1e6)/1e4};if(faltam.length)o.faltam=faltam;if(valor){o.valor=valor;o.novo=Math.round(valor*(1+o.percentual/100)*100)/100;o.diferenca=Math.round((o.novo-valor)*100)/100}return o}
  /* reajuste.py: periodos */
  function periodos(I,de,valor,ms,ini,hoje,fim,pro=[]){const c=conta(I,de,valor,hoje,fim),out=[];for(let k=1;k<=(c.anos||0);k++){const a=anos(de,k),b=k<c.anos?anos(de,k+1):null,ate=conta(I,de,valor,a),ano=conta(I,anos(de,k-1),null,a),x={aniversario:a,primeiro:ano.primeiro,ultimo:ano.ultimo,percentual:ano.percentual,acumulado:ate.percentual,mes:0,meses:0,atrasado:0,ate:b,prorrogou:[...pro].sort((p,q)=>p.data<q.data?-1:p.data>q.data?1:0).find(t=>t.data>=a&&t.data<=hoje)||null},d=ini&&ini>a?ini:a;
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
    const hoje=diaDe(),I=(await BASES).indices,vg=vigencia(x.c,x.ts),ult=reajuste(x.c,x.ts,vg,hoje)?.ultimo,ms=Math.max(0,+q.get('meses')||0)||cobre(x.c),ind=q.get('indice')||'';let de=dia(q.get('de')),onde='informada por você';
    if(!de){const b=dia(x.c.assinatura)||dia(x.c.inicio);de=b&&contarDe(b,ult);onde=de!==b?'aniversário do último reajuste publicado':'assinatura do contrato'}
    const valor=q.get('valor')?+q.get('valor'):x.c.valor,o={meses:ms||null,indices:Object.keys(I),lido:'',indice:ind,de,de_onde:onde,valor_pedido:valor,aditivo_valor:(x.ts||[]).some(t=>t.valorAcrescido||t.qualificacaoAcrescimoSupressao)};return!ind||!de?{...o,motivo:ind?'data':'indice'}:{...o,...comParcelas(conta(I[ind],de,valor,hoje,vg.fim),ms,dia(x.c.inicio),hoje,vg.fim,I[ind],de,vg.prorrogou)}}
  async function ver(n){const hoje=diaDe(),J=u=>busca(`${BASE}/dados/cnpj/${u}.json`).then(r=>{if(!r.ok)throw Error(u);return r.json()}),[B,S]=await Promise.all([BASES=BASES||J('base').catch(e=>{BASES=null;throw e}),J(n.slice(5,8))]);
    const cs=(S[n.slice(0,8)]||[]).map(([controle,orgao,objeto,valor,assinatura,inicio,fim,vezes,mao])=>({controle,orgao,objeto,valor,assinatura,inicio,fim,vezes,mao})).filter(c=>c.fim>=hoje),fila=candidatos(cs,hoje),termos={};
    await Promise.all([0,1,2].map(async()=>{for(let c;c=fila.shift();)termos[c.controle]=await um(c.controle)}));for(const c of cs)VISTOS[c.controle]={c,ts:termos[c.controle]};return{...resumir(cs,termos,B.indices.IPCA,hoje),cobertura:B.cobertura}}
  return{valido,ver,resumir,pede,conta,contarDe,parcelas,periodos,vigencia}})();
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
window.fetch=(u,o)=>{const me=(o&&o.method)||'GET';
  const rx=me==='GET'&&u.match(/^\/api\/raiox\/(\d*)$/);if(rx)return RX.valido(rx[1])?RX.ver(rx[1]).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não foi possível baixar os contratos; tente de novo"}',{status:502})):Promise.resolve(new Response('{"detail":"confira o CNPJ: os dígitos não batem"}',{status:400}));
  const rp=me==='GET'&&u.match(/^\/api\/raiox\/(\d{14})\/(reajuste|contrato|empresa)(?:\?(.*))?$/);if(rp)return RX.pede(rp[1],rp[2],new URLSearchParams(rp[3])).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não foi possível buscar agora; tente de novo"}',{status:502}));
  if(me==='PUT'&&/\/atribuir$/.test(u))return Promise.resolve(new Response(JSON.stringify({responsavel:JSON.parse(o.body).email})));
  const pd=me==='PUT'&&u.match(/^\/api\/contratos\/([\w-]+)\/pedido$/);if(pd)return mudaPedido(pd[1],JSON.parse(o.body)).then(x=>new Response(JSON.stringify(x)));
  if(me==='GET'&&Object.keys(MEXEU).length&&/^\/api\/(painel\/|contratos\/[\w-]+$|empresas\/[^/]+\/pedidos$)/.test(u))return comPedidos(u).then(x=>new Response(JSON.stringify(x)));
  if(me==='PUT'&&/\/balanco$/.test(u))return Promise.resolve(new Response('{"detail":"na demonstração os números do balanço não mudam"}',{status:400}));
  if(me==='PUT'&&/\/cadastro$/.test(u))return Promise.resolve(new Response('{"ok":true}'));
  if(me!=='GET'&&/^\/api\/(resolver|licitacoes\/[\w-]+)$/.test(u))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='PUT'&&/\/abertas$/.test(u)||me==='PUT'&&/\/radar$/.test(u)&&/seguir/.test(o.body))return Promise.resolve(new Response('{"ok":true}'));
  if(me==='PUT'&&/\/radar$/.test(u)){BUSCA=JSON.parse(o.body);return Promise.resolve(new Response('{"ok":true}'))}
  const rc=me==='POST'&&u.match(/^\/api\/repactuacao\/(convencao|planilha)$/);if(rc)return busca(`${BASE}/dados/painel/${rc[1]}.json`);
  if(me==='POST'&&u==='/api/lote')return Promise.resolve(new Response('{"detail":"na demonstração não dá para mandar ler um edital; veja os editais já analisados em Licitações"}',{status:400}));
  const pr=me==='GET'&&BUSCA&&u.match(/\/(radar|abertas)$/);if(pr)return procura(pr[1]).then(x=>new Response(JSON.stringify(x)),()=>new Response('{"detail":"não foi possível baixar os dados da busca; tente de novo"}',{status:502}));
  if(me==='GET'&&doPainel(u))return busca(`${BASE}/dados/${doPainel(u)}.json`);
  const pc=u.match(/^\/api\/empresas\/[^/]+\/precos(?:\?(.*))?$/);
  if(pc){const q=new URLSearchParams(pc[1]),t=(q.get('q')||'limpeza conservação').trim().toLowerCase(),n=['limpeza conservação','limpeza predial'].indexOf(t);return n<0||q.get('ufs')?Promise.resolve(new Response('{"detail":"na demonstração, só dá para ver “limpeza conservação” e “limpeza predial”, em todos os estados"}',{status:400})):busca(`${BASE}/dados/painel/precos${n?'-'+n:''}.json`)}
  const rj=u.match(/^\/api\/contratos\/([\w-]+)\/reajuste\?(.*)$/);
  if(rj){const q=new URLSearchParams(rj[2]);return busca(`${BASE}/dados/painel/r-${rj[1]}${q.get('indice')?'-'+q.get('indice'):''}.json`).then(async r=>{const d=await r.clone().json();
    return q.get('de')===d.de&&Math.abs(q.get('valor')-d.valor_pedido)<.01&&+q.get('meses')===d.meses?r:new Response('{"detail":"na demonstração, só dá para trocar o índice"}',{status:400})})}
  const m=u.match(/^\/api\/analises\/([\w-]+)(\/relatorio)?$/),f=u==='/api/eu'?'eu':m&&EXEMPLOS[m[1]]&&`${m[1]}/${m[2]?'relatorio':'analise'}`;
  return f?busca(`${BASE}/dados/${f}.json`):Promise.resolve(new Response('{"detail":"isto não funciona na demonstração"}',{status:400}))};
function entrarDemo(){document.title='Cadastro ainda fechado | Papero Licita';
  por('estreita',el('h1',{},'O cadastro ainda não abriu'),el('p',{},'Esta é uma demonstração, com licitações e contratos reais já lidos. O envio de arquivos fica pronto quando o site for para o servidor dele.'),
    el('div',{class:'lin'},el('a',{class:'bt p',href:'/hoje'},'Abrir o painel de exemplo')))}
/* o destaque, que no site vem desenhado na imagem */
new MutationObserver(()=>{const i=document.querySelector('.pag>img[src*="#"]:not([data-r])');if(!i)return;i.dataset.r=1;
  const[a,b,c,d]=i.src.split('#')[1].split(',').map(Number),x=200/i.naturalWidth,y=200/i.naturalHeight,m=document.createElement('div');m.className='risco';
  Object.assign(m.style,{left:(a-2)*x+'%',top:(b-1.5)*y+'%',width:(c-a+4)*x+'%',height:(d-b+3)*y+'%'});i.after(m)}).observe(document.body,{childList:true,subtree:true});
