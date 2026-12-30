/* A leitura de edital fora da tela: um worker com o Python do servidor (Pyodide). Ver motor.py.
   Recebe {n, faz, ...} e responde {n, ok} ou {n, erro}; no meio, {n, etapa} conta o que está acontecendo. */
import{loadPyodide}from'./pyodide.mjs';
const AQUI=self.location.href.replace(/[^/]*$/,''),PNCP='https://pncp.gov.br',LIMITE=80e6;
let PY,LISTA,veio=0,mostra=()=>{};
/* conta o que chega do leitor, para a porcentagem; os tamanhos em pacotes.json são os dos arquivos abertos, como o corpo da resposta */
const andou=()=>{if(LISTA)mostra(`Preparando o leitor: ${Math.min(99,Math.round(veio/LISTA.total*100))}%. Só na primeira vez; depende da sua conexão.`)};
const busca=self.fetch.bind(self);
self.fetch=async(u,o)=>{const r=await busca(u,o);if(PY?.feito||!r.ok||!r.body||!/\.(wasm|zip|whl)$/.test(String(u?.url||u)))return r;
  return new Response(r.body.pipeThrough(new TransformStream({transform(b,c){veio+=b.length;andou();c.enqueue(b)}})),{status:r.status,headers:{'content-type':r.headers.get('content-type')||''}})};
const traz=p=>fetch(AQUI+p).then(async r=>{if(!r.ok)throw Error();return[p,await r.arrayBuffer()]});
const abre=(py,ps)=>{for(const[p,b]of ps)py.unpackArchive(b,p.endsWith('.whl')?'whl':'zip');py.runPython('import importlib; importlib.invalidate_caches()')};
/* só o que ler um PDF pede; o resto vem em grupos, quando for preciso (ver `junta`) */
const pronto=(etapa=()=>{})=>{mostra=etapa;andou();return PY=PY||(()=>{veio=0;const p=(async()=>{
  LISTA=await(await fetch(AQUI+'pacotes.json')).json();andou();
  const[py,...ps]=await Promise.all([loadPyodide({indexURL:AQUI,stdout:()=>{},stderr:()=>{}}),...LISTA.base.map(traz)]);
  abre(py,ps);py.FS.mkdirTree('/analises');py.runPython('import motor');p.feito=true;return py})().catch(e=>{PY=null;GRUPOS.clear();console.error(e);throw Error('não foi possível carregar o leitor; confira a conexão e tente de novo')});return p})()};
const GRUPOS=new Map;
const junta=(py,...quais)=>Promise.all(quais.map(q=>{if(!GRUPOS.has(q))GRUPOS.set(q,Promise.all(LISTA[q].map(traz)).then(ps=>abre(py,ps)).catch(()=>{GRUPOS.delete(q);throw Error('a conexão caiu ao carregar uma parte do leitor; tente de novo')}));return GRUPOS.get(q)}));
/* o recado que a pessoa vê: só o que escrevemos com ValueError */
const recado=e=>{const m=String(e?.message||e).match(/(?:^|\n)ValueError: (.+)\s*$/);return m?m[1]:e?.name==='PythonError'?(console.error(e),/MemoryError|memory/i.test(e.message)?'o pacote é grande demais para o navegador':'não foi possível ler este pacote'):e.message||'erro inesperado na leitura'};
const seguro=n=>(n.replace(/\\/g,'/').split('/').pop().replace(/[^\p{L}\p{N}_.\- ()]+/gu,'_').replace(/^\.+/,'').slice(-90))||'arquivo';
/* 20 segundos sem chegar nada e o pedido recomeça */
async function pega(u,chegou=()=>{},faixa=''){let erro;for(let n=0;n<4;n++){if(n)await new Promise(r=>setTimeout(r,700*n));const fim=new AbortController;let t;const vivo=()=>{clearTimeout(t);t=setTimeout(()=>fim.abort(),20e3)};vivo();
    try{const r=await fetch(PNCP+u,{signal:fim.signal,...(faixa&&{headers:{Range:faixa}})});if(faixa&&r.status===416)return{b:new ArrayBuffer(0),nome:''};if(faixa&&r.status!==206)throw Object.assign(Error('sem faixas'),{fim:1});if(r.ok){const ps=[];let q=0;for(const l=r.body.getReader();;){const{done,value}=await l.read();if(done)break;vivo();ps.push(value);q+=value.length;chegou(q)}const b=await new Blob(ps).arrayBuffer();return{b,nome:r.headers.get('content-disposition')||''}}if(r.status===404||r.status===204||r.status===400)throw Object.assign(Error('o PNCP não tem essa contratação, ou ela não tem arquivos'),{fim:1})}catch(e){if(e.fim)throw e;erro=e}finally{clearTimeout(t)}}
  throw Error('o PNCP não respondeu; tente de novo em alguns minutos')}
/* o portal limita a velocidade de cada conexão: o arquivo vem em pedaços, três por vez, até um chegar incompleto */
const PEDACO=1<<20;
async function pegaArquivo(u,chegou){const ps=[],n=[];let k=0,acabou=false;
  try{await Promise.all([0,1,2].map(async()=>{while(!acabou&&k*PEDACO<=LIMITE){const i=k++,r=await pega(u,q=>{n[i]=q;chegou(n.reduce((s,x)=>s+(x||0),0))},`bytes=${i*PEDACO}-${(i+1)*PEDACO-1}`);ps[i]=r.b;if(r.b.byteLength<PEDACO)acabou=true}}));
    /* pedaço do meio curto quer dizer resposta cortada */
    const fim=ps.findIndex(b=>b.byteLength<PEDACO);if(fim>=0&&ps.slice(fim+1).some(b=>b.byteLength))throw Error();if(ps[0].byteLength)return{b:await new Blob(ps).arrayBuffer(),nome:''}}catch{}
  return pega(u,chegou)}
async function baixa(end,etapa){const m=end.match(/(\d{14})\/(\d{4})\/(\d{1,6})(?!\d)/),k=!m&&end.match(/(\d{14})-1-(\d{1,6})\/(\d{4})/);if(!m&&!k)throw Error('não reconheci esse endereço do PNCP');
  const[c,a,s]=m?[m[1],m[2],+m[3]]:[k[1],k[3],+k[2]],js=b=>JSON.parse(new TextDecoder().decode(b));etapa('Procurando a licitação no PNCP');
  const dados=pega(`/api/consulta/v1/orgaos/${c}/compras/${a}/${s}`);dados.catch(()=>{});const arquivos=js((await pega(`/api/pncp/v1/orgaos/${c}/compras/${a}/${s}/arquivos`)).b),out=[],veio=[];
  if(!arquivos.length)throw Error('essa contratação não tem arquivos publicados');
  let feitos=0;const soma=()=>veio.reduce((s,x)=>s+(x||0),0),conta=()=>etapa(`Baixando do PNCP: ${feitos} de ${arquivos.length} ${arquivos.length===1?'arquivo':'arquivos'}, ${(soma()/1e6).toLocaleString('pt-BR',{maximumFractionDigits:1})} MB. A velocidade depende do portal do governo.`);conta();const fila=arquivos.map((x,i)=>[x,i]);
  await Promise.all([0,1].map(async()=>{for(let v;v=fila.shift();){const[x,i]=v,r=await pegaArquivo(`/api/pncp/v1/orgaos/${c}/compras/${a}/${s}/arquivos/${x.sequencialDocumento||i+1}`,q=>{veio[i]=q;conta()});if(soma()>LIMITE)throw Error('os arquivos passam de 80 MB, o limite no navegador');
    let nome=((r.nome.match(/filename="?([^";]+)/)||[])[1]||x.titulo||'arquivo'+(i+1)).replace(/[^\p{L}\p{N}_.\- ]+/gu,'_');const h=new Uint8Array(r.b,0,Math.min(4,r.b.byteLength)),q=String.fromCharCode(...h);
    if(!nome.slice(-6).includes('.'))nome+=q==='%PDF'?'.pdf':q==='PK\x03\x04'?'.zip':'';out.push([`${String(i).padStart(2,'0')}_${nome.slice(-90)}`,r.b]);feitos++;conta()}}));const contratacao=js((await dados).b);
  out.push(['processo.json',new TextEncoder().encode(JSON.stringify({contratacao,arquivos}))]);return out}
const FAZ={
  async le({id,arquivos,endereco,titulo},etapa){
    const rede=endereco?baixa(endereco,etapa):null;pronto(rede?undefined:etapa).catch(()=>{});
    const L=rede?await rede:await Promise.all(arquivos.map(async(a,i)=>[`${String(i).padStart(2,'0')}_${seguro(a.nome)}`,await a.blob.arrayBuffer()])),py=await pronto(etapa),pasta=`/analises/${id}/pacote`;
    /* Word, Excel, RTF e ZIP pedem mais bibliotecas; sem elas o arquivo ficaria de fora calado */
    if(L.some(([n,b])=>n!=='processo.json'&&String.fromCharCode(...new Uint8Array(b,0,Math.min(4,b.byteLength)))!=='%PDF'))await junta(py,'escritorio');
    py.FS.mkdirTree(pasta);for(const[n,b]of L)py.FS.writeFile(`${pasta}/${n}`,new Uint8Array(b));
    etapa('Lendo os documentos');const ini=performance.now(),f=py.pyimport('motor').ler,le=()=>JSON.parse(f(id,(k,nome)=>etapa(`Lendo o documento ${k}: ${nome.replace(/^(\d\d_)+/,'')}`)));let r;
    try{r=le()}catch(e){if(!/FaltaBiblioteca/.test(e.message))throw e;await junta(py,'escritorio','relatorio');r=le()}f.destroy();
    const pdfs=Object.entries(r.indice).map(([nome,n])=>[nome,n,new Blob([py.FS.readFile(`/analises/${id}/pdf/${n}`)],{type:'application/pdf'})]);
    junta(py,'relatorio').catch(()=>{});
    return{nome:r.nome,resumo:r.resumo,relatorio:JSON.stringify(r.relatorio),pdfs,segundos:Math.max(1,Math.round((performance.now()-ini)/1e3))}},
  async compara({relatorio,nome,exemplo,hoje,informada},etapa){const py=await pronto(etapa);return JSON.parse(py.pyimport('motor').comparar(relatorio,nome,JSON.stringify(exemplo),hoje,informada||''))},
  async folha({id,pdfs,qual,pagina,caixa},etapa){const py=await pronto(etapa);await poe(py,id,pdfs);return bytes(py.pyimport('motor').folha(id,qual,pagina,caixa),'image/png')},
  async relatorio({relatorio,marcas},etapa){const py=await pronto(etapa);await junta(py,'relatorio');return bytes(py.pyimport('motor').relatorio(relatorio,JSON.stringify(marcas)),'application/pdf')},
  async marcado({id,pdfs,relatorio},etapa){const py=await pronto(etapa);await junta(py,'relatorio');await poe(py,id,pdfs);const r=py.pyimport('motor').marcado(id,relatorio);if(!r)throw Error('este pacote não tem PDF para marcar');const fim=r.get(0),b=bytes(r.get(1),fim==='.pdf'?'application/pdf':'application/zip');r.destroy();return{fim,b}},
  async apaga({id}){if(PY){const py=await PY;py.runPython(`import shutil; shutil.rmtree('/analises/${id.replace(/[^\w-]/g,'')}', ignore_errors=True)`)}}};
const bytes=(p,type)=>{const b=new Blob([p.toJs()],{type});p.destroy();return b};
/* depois de recarregar a página, os PDFs voltam do armazenamento do navegador */
async function poe(py,id,pdfs){const d=`/analises/${id}/pdf`;if(py.FS.analyzePath(d+'/indice.json').exists)return;py.FS.mkdirTree(d);for(const[,n,b]of pdfs)py.FS.writeFile(`${d}/${n}`,new Uint8Array(await b.arrayBuffer()));py.FS.writeFile(d+'/indice.json',JSON.stringify(Object.fromEntries(pdfs.map(([nome,n])=>[nome,n]))))}
/* um pedido de cada vez: a memória do Python é uma só */
let vez=Promise.resolve();
/* `prepara` não entra na fila: a leitura pedida no meio dela já vai baixando o edital */
onmessage=({data:m})=>{if(m.faz==='prepara')return void pronto().catch(()=>{});vez=vez.then(async()=>{const etapa=t=>postMessage({n:m.n,etapa:t});try{postMessage({n:m.n,ok:await FAZ[m.faz](m,etapa)})}catch(e){postMessage({n:m.n,erro:recado(e)})}})};
