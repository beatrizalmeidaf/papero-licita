'use strict';
const $=s=>document.querySelector(s),T=$('#tela');
let EU,R,A,vendo,relogio,aba='docs',filtro={q:'',falta:false};
function el(tag,at={},...f){const e=document.createElement(tag);for(const[k,v]of Object.entries(at)){if(k.startsWith('on'))e[k]=v;else if(k==='class')e.className=v;else if(k in{checked:1,value:1,disabled:1})e[k]=v;else if(v!==false&&v!=null)e.setAttribute(k,v===true?'':v)}e.append(...f.flat(9).filter(x=>x!=null&&x!==false));return e}
async function api(m,u,b,h={}){const cru=b instanceof Blob;let r;
  try{r=await fetch('/api/'+u,{method:m,body:b===undefined?undefined:cru?b:JSON.stringify(b),headers:{'X-Papero':'1',...(b!==undefined&&!cru?{'Content-Type':'application/json'}:{}),...h}})}catch{throw Error('sem conexão com o servidor')}
  const j=await r.json().catch(()=>({}));if(!r.ok){const e=Error(typeof j.detail==='string'?j.detail:'algo deu errado; tente de novo');e.codigo=r.status;throw e}return j}
const recado=t=>{const r=$('#recado');r.textContent=t;r.hidden=false;clearTimeout(recado.t);recado.t=setTimeout(()=>r.hidden=true,5000)};
const ops=f=>async(...a)=>{try{await f(...a)}catch(e){if(e.codigo===401){await quem();ir('/entrar')}else if(e.codigo===402)ir('/planos');recado(e.message[0].toUpperCase()+e.message.slice(1))}};
const reais=n=>n.toLocaleString('pt-BR',{style:'currency',currency:'BRL'}),pl=(n,a,b)=>`${n} ${n===1?a:b}`;
const dataBR=v=>v.split('-').reverse().join('/'),nomeArq=d=>d.split('/').pop().replace(/^(\d\d_)+/,'');
const valor=v=>Array.isArray(v)?(v.every(x=>/^\d{4}-/.test(x))?[...new Set(v)].map(valor).join(' ou '):v.join(' ')):typeof v==='number'?reais(v):/^\d{4}-\d\d-\d\d$/.test(v)?dataBR(v):String(v);
const vazio=t=>el('p',{class:'fraco'},t);
const lk=(h,...t)=>el('a',{href:h},...t);
document.addEventListener('click',e=>{const a=e.target.closest('a');if(a&&a.origin===location.origin&&!a.target&&!a.hasAttribute('download')&&!a.pathname.startsWith('/api/')&&!a.classList.contains('pular')&&!e.ctrlKey&&!e.metaKey){e.preventDefault();ir(a.pathname+a.hash)}});
function ir(u){history.pushState({},'',u);rota()}addEventListener('popstate',()=>rota());
const quem=async()=>{EU=await api('GET','eu')};
function por(classe,...f){T.className=classe;T.replaceChildren(...f.flat(9).filter(Boolean))}

const nv=(h,x)=>el('a',{class:'nv',href:h,'aria-current':location.pathname===h&&'page'},x);
function moldura(){const u=EU.usuario,ex=EU.exemplos.length>0&&nv('/exemplos','Exemplos'),cp=nv('/comparativo','Comparativo'),pn=nv('/planos','Planos');
  $('#topo').replaceChildren(el('a',{class:'marca',href:'/'},el('picture',{},el('source',{srcset:'/logo-escuro.svg',media:'(prefers-color-scheme: dark)'}),el('img',{src:'/logo-claro.svg',alt:'Papero Licita'}))),
    el('nav',{'aria-label':'Principal'},EU.local?null:u?[u.total!=null&&el('span',{class:'so fraco peq num'},`${u.usadas} de ${u.total} análises usadas`),ex,pn,nv('/conta','Conta')]:[ex,cp,pn,nv('/entrar','Entrar'),el('a',{class:'bt p so',href:'/entrar'},'Testar grátis')]));
  $('#rodape').hidden=EU.local;$('#rodape').replaceChildren(...[EU.responsavel&&el('span',{},EU.responsavel),EU.contato&&el('a',{href:'mailto:'+EU.contato},EU.contato),lk('/privacidade','Privacidade'),lk('/termos','Termos de uso')].filter(Boolean))}

async function rota(){clearTimeout(relogio);vendo=null;
  try{if(!EU)await quem()}catch(e){return por('estreita',el('p',{class:'erro'},'Não consegui abrir: '+e.message),el('button',{onclick:rota},'Tentar de novo'))}
  moldura();const p=location.pathname,u=EU.usuario;document.title='Papero Licita';scrollTo(0,0);
  const m=p.match(/^\/a\/([\w-]+)$/);
  if(m)await analise(m[1]);else if(p==='/entrar')u?ir('/'):entrar();else if(p==='/planos')planosTela();else if(p==='/exemplos')exemplosTela();else if(p==='/comparativo')comparativo();else if(p==='/conta')u?conta():ir('/entrar');
  else if(p==='/privacidade')privacidade();else if(p==='/termos')termos();else if(u)await painel();else capa();
  T.focus({preventScroll:true})}

/* ---------- fora da conta */
const PARA={teste:'Para ver se serve para você',individual:'Para quem disputa algumas licitações',escritorio:'Para consultoria ou equipe de licitação'};
function planos(){const P=EU.planos,u=EU.usuario,cart=k=>{const p=P[k],atual=u&&u.plano===k,tem=[k==='teste'?`${p.analises} análises no total`:`${p.analises} análises por mês`,'Documentos exigidos, com a página','Regras da disputa: quem pode, prazos, multas','O que mudou na retificação','Valores e prazos que não batem',p.llm&&'Alertas revistos por IA','Edital marcado, relatório em PDF e planilha',`Análises guardadas por ${p.dias} dias`];
  return el('section',{class:k==='individual'?'dest':''},el('div',{},el('h3',{},p.nome),el('p',{class:'fraco peq'},PARA[k])),
    el('div',{},el('p',{class:'preco num'},p.preco==null?'A definir':p.preco?reais(p.preco).replace(',00',''):'Grátis',p.preco?el('small',{},' por mês'):null),el('p',{class:'fraco peq num'},p.preco?`${reais(p.preco/p.analises)} por análise`:'Sem cartão')),
    atual?el('span',{class:'bt parado'},'Seu plano'):k==='teste'?(u?null:el('a',{class:'bt',href:'/entrar'},'Começar')):p.aberto?el('button',{class:k==='individual'?'p':'',disabled:!!(u&&u.assinante),onclick:ops(async()=>{if(!u)return ir('/entrar');location.href=(await api('GET','assinar/'+k)).url})},'Assinar'):EU.contato?el('a',{class:'bt',href:'mailto:'+EU.contato},'Quero ser avisado'):el('span',{class:'bt parado'},'Em breve'),
    el('ul',{},tem.filter(Boolean).map(x=>el('li',{},x))))};
  return el('div',{class:'planos'},cart('teste'),cart('individual'),cart('escritorio'))}
/* ---------- exemplos e comparação */
const frase=s=>s.length>20&&s===s.toUpperCase()?s[0]+s.slice(1).toLowerCase():s;
// tira do título a fórmula que todo edital repete, para o cartão mostrar o objeto
const objeto=s=>{const c=frase(s).replace(/^registro de preços? (para|visando) (a |o )?(futuras? (e|ou) eventua(l|is) )?/i,'').replace(/^contratação de (pessoas?\(?s?\)? jurídicas?|empresas?(\(s\))?)( especializadas?(\(s\))?)? (em|para|no|na|visando) (a |o )?/i,'');return c?c[0].toUpperCase()+c.slice(1):s};
const cartao=e=>el('a',{class:'cartao',href:'/a/'+e.id},el('span',{class:'et'},(e.modalidade||'Licitação').replace(' - ',' ').replace(/ (Eletrônic|Presencia)/,x=>x.toLowerCase())),el('b',{},objeto(e.nome)),el('span',{class:'fraco peq'},[e.local,pl(e.paginas,'página','páginas')].filter(Boolean).join(' · ')),
  el('span',{class:'acha'},[[e.documentos,'documento exigido','documentos exigidos'],[e.mudancas,'mudança na retificação','mudanças na retificação'],[e.divergencias,'divergência','divergências']].filter(x=>x[0]).map(x=>el('span',{},el('b',{class:'num'},x[0]),' '+(x[0]===1?x[1]:x[2])))));
const galeria=L=>el('div',{class:'galeria'},L.map(cartao));
function exemplosTela(){document.title='Exemplos | Papero Licita';por('',el('div',{class:'col'},el('h1',{},'Licitações reais, já analisadas'),el('p',{class:'fraco'},'Todas foram publicadas no PNCP. Abra uma e clique em qualquer item para ver a página do documento, com o trecho marcado.')),galeria(EU.exemplos))}
// medido em dezembro de 2026; ver docs/RESULTADOS.md
const barras=(t,sub,L,fmt)=>{const mx=Math.max(...L.map(x=>x[1]));return el('figure',{class:'barras'},el('figcaption',{},el('b',{},t),el('span',{class:'fraco peq'},sub)),el('dl',{},L.map(([n,v,nosso])=>{const b=el('span',{class:'barra-v'+(nosso?' nosso':'')});b.style.width=100*v/(fmt==='%'?100:mx)+'%';return[el('dt',{},n),el('dd',{},el('span',{class:'trilho','aria-hidden':'true'},b),el('b',{class:'num'},fmt==='%'?v+'%':v.toLocaleString('pt-BR',{minimumFractionDigits:1})+' s'))]})))};
const medidas=()=>el('div',{class:'tres'},
  barras('Exigências encontradas','do total que o edital pede',[['Papero Licita',91,1],['Buscar palavra no PDF',76],['LLM aberto sozinho',70]],'%'),
  barras('Acerto','dos itens que cada um apontou',[['Papero Licita',96,1],['Buscar palavra no PDF',73],['LLM aberto sozinho',80]],'%'),
  barras('Tempo de leitura','metade das licitações leva até',[['Dispensa',1.4,1],['Credenciamento',1.6,1],['Pregão presencial',2.3,1],['Pregão eletrônico',3.3,1],['Concorrência',5,1]],'s'));
const notaMedida=()=>el('p',{class:'fraco peq'},'Medição nossa. Acerto: 16 pregões que o programa nunca tinha visto; o LLM é o Qwen3-14B, e modelos comerciais maiores não foram testados. Tempo: 496 licitações, um núcleo de processador, sem LLM; página escaneada soma cerca de 1 s. O gabarito ainda não passou por revisão de especialista. ',el('a',{href:'https://github.com/beatrizalmeidaf/papero-licita/blob/main/docs/RESULTADOS.md'},'Método e erros conhecidos'));
const NI='não informado',MERC=[['','Papero Licita','Adjudica','ContrataX','KASISKI','Licita','LicitaCerto IA'],
  ['Lista os documentos exigidos','sim','sim','sim',NI,'sim','sim'],
  ['Mostra de onde tirou','página, com o trecho marcado','página',NI,'trecho e página','trecho e página','cláusula'],
  ['Compara as versões do edital','sim',NI,'pede para refazer a análise',NI,NI,NI],
  ['Cruza edital, anexos e contrato','sim',NI,NI,'só no produto para órgãos',NI,NI],
  ['Publica o erro da análise de edital','sim',NI,NI,'só do verificador de afirmações',NI,NI],
  ['Tempo por licitação','3 a 5 s (medido)','cerca de 1 minuto','poucos segundos (resumo)',NI,NI,NI],
  ['Lê PDF digitalizado','sim',NI,'pode ficar de fora',NI,'sim',NI],
  ['Avisa de licitações novas','não','sim','sim','sim','sim','sim'],
  ['Preço de entrada','R$ 49 por mês','R$ 49,90 por mês','R$ 59 por mês','R$ 49 por mês, no anual','R$ 197 por mês','R$ 79,90 por análise']];
const FONTES=[['Adjudica','https://adjudica.com.br/analise-do-edital'],['ContrataX','https://www.contratax.com.br/blog/ia-para-analisar-edital-de-licitacao'],['KASISKI','https://kasiski.com.br/'],['Licita','https://licita.online/'],['LicitaCerto IA','https://licitacertoia.com.br/']];
function comparativo(){document.title='Comparativo | Papero Licita';por('',el('div',{class:'col'},el('h1',{},'Onde o Papero Licita é diferente'),el('p',{class:'fraco'},'Listar documentos e mostrar a página, outras ferramentas também fazem. O que não encontramos em nenhuma delas é comparar as versões do edital e publicar quanto a análise erra.')),
  el('div',{class:'rola',tabindex:0,role:'region','aria-label':'Tabela comparativa'},el('table',{class:'merc'},el('thead',{},el('tr',{},MERC[0].map(c=>el('th',{scope:'col'},c)))),el('tbody',{},MERC.slice(1).map(l=>el('tr',{},l.map((c,i)=>el(i?'td':'th',{scope:i?null:'row',class:c===NI?'fraco':i===1?'nos':''},c))))))),
  el('p',{class:'fraco peq'},'Consulta às páginas públicas em 27/12/2026: ',FONTES.map(([n,u],i)=>[i?', ':'',el('a',{href:u,rel:'noopener nofollow',target:'_blank'},n)]),'. "Não informado" quer dizer que a página não fala do assunto, não que o recurso falte. Não testamos esses produtos. Viu algo desatualizado? Avise e corrigimos.'),
  el('section',{class:'faixa'},el('h2',{},'O que ele não faz'),el('div',{class:'col'},el('p',{},'Não procura licitações e não dá lances. Use junto com o portal que você já tem: ele achou a licitação, o Papero Licita confere o edital.'))),
  el('section',{class:'col'},el('h2',{},'Desempenho medido'),medidas(),notaMedida()))}
function capa(){const t=EU.planos.teste.analises,X=EU.exemplos;
  por('',el('section',{class:'heroi'},el('div',{class:'col'},el('h1',{},'Ache o que pode tirar sua empresa da licitação'),
      el('p',{class:'fraco'},'O Papero Licita lê o pacote inteiro em segundos. Ele lista os documentos exigidos, mostra o que mudou na retificação e aponta onde os arquivos se contradizem, sempre com a página.'),
      el('div',{class:'lin'},el('a',{class:'bt p',href:'/entrar'},`Testar com ${t} editais grátis`),X.length>0&&el('a',{class:'bt',href:'/exemplos'},'Ver licitações analisadas')),
      el('p',{class:'fraco peq'},'Não pede cartão. Você entra com um código enviado por e-mail.')),
    el('figure',{class:'caso'},el('figcaption',{},el('b',{},'Um edital, dois valores'),el('span',{class:'fraco peq'},'Concorrência de pavimentação no Espírito Santo, 29 páginas')),
      el('div',{class:'folhas'},[['Página 2, item 2.3','28.116.397,65'],['Página 18, item 2.2','28.489.261,25']].map(([o,v])=>el('div',{class:'papel'},el('span',{},o),el('p',{},'O valor total estimado de referência […] é de ',el('mark',{},'R$ '+v))))),
      el('p',{},el('b',{class:'num'},'R$ 372.863,60'),' de diferença. ',X[0]&&el('a',{href:'/a/'+X[0].id},'Ver nas páginas')))),
    el('dl',{class:'numeros'},[['496','licitações reais lidas, de todos os estados'],['6','modalidades, do pregão ao credenciamento'],['5 s','bastam para metade das licitações, mesmo com página escaneada'],['94%','das exigências apontadas em teste cego, contando as que pedem revisão']].map(([n,x])=>el('div',{},el('dt',{},x),el('dd',{class:'num'},n)))),
    el('section',{class:'casos'},[['Saiu retificação? Leia só o que mudou','Pregão de material gráfico, Bahia','A republicação tirou os dois anos de experiência exigidos no atestado e passou a sessão de 12/06 para 15/07. São 44 páginas para reler, ou 12 trechos.'],
      ['Contradição vira pergunta antes do prazo','Pregão de lâmpadas, Rio Grande do Sul','Na página 14, o pagamento sai em 30 dias úteis. Na página 33, em 30 dias. Com os dois trechos em mãos, dá para pedir esclarecimento a tempo.'],
      ['Cada documento com a página','Dispensa de enfeites natalinos, Piauí','Até uma compra pequena, com 18 páginas, pede 17 documentos diferentes. A lista sai pronta para ir marcando.']].map(([h,o,x])=>el('div',{class:'col'},el('h2',{},h),el('p',{},x),el('p',{class:'fraco peq'},o)))),
    el('section',{class:'col'},el('div',{class:'lin'},el('h2',{},'Comparado com o que se usa hoje'),el('span',{class:'fim'},lk('/comparativo','Ver outras ferramentas'))),medidas(),notaMedida()),
    X.length>0&&el('section',{class:'col'},el('div',{class:'lin'},el('h2',{},'Veja em licitações reais'),X.length>3&&el('span',{class:'fim'},lk('/exemplos',`Ver as ${X.length}`))),galeria(X.slice(0,3))),
    el('section',{class:'col',id:'planos'},el('h2',{},'Planos'),planos()),
    el('section',{class:'faixa faq'},el('h2',{},'Perguntas'),el('div',{},[
      ['Serve para qualquer licitação?','Ele abre todas as modalidades da lei. A lista de documentos tem erro medido em pregão, concorrência, dispensa e credenciamento. Em leilão e concurso, que quase não pedem habilitação, o que mais ajuda são as regras: quem pode participar, comissão, visitação, inscrição e prêmio. Inexigibilidade não tem disputa, e costuma ser publicada sem edital.'],
      ['Ele diz se minha empresa está habilitada?','Não. Ele mostra o que o edital pede e onde. Quem decide é você.'],
      ['Ele erra?','Sim. No teste cego, de cada 100 exigências, cerca de 6 passaram em branco. Dos alertas de valores que não batem, de 5 a 8 em cada 10 procediam. Por isso todo item abre na página do original.'],
      ['Lê edital digitalizado?','Sim. Num teste com páginas escaneadas de propósito com má qualidade, achou 94% das exigências, contra 96% no texto digital. O que veio de imagem é avisado, e a página que não deu para ler entra em "Ler no original".'],
      ['Que arquivos posso enviar?',`PDF, Word, Excel, LibreOffice e RTF, soltos ou em ZIP, RAR ou 7Z, até ${EU.max_mb} MB por licitação.`],
      ['Meus arquivos ficam com quem?','Só na sua conta, pelo prazo do plano. Você pode apagar cada análise, ou a conta inteira, quando quiser.']].map(([q,a])=>el('details',{},el('summary',{},q),el('p',{},a))))))}
function planosTela(){const u=EU.usuario;document.title='Planos | Papero Licita';por('',el('div',{class:'col'},el('h1',{},'Planos'),u&&u.total!=null&&u.usadas>=u.total&&el('p',{class:'erro'},u.plano==='teste'?'Você já usou as análises do teste grátis. Assine para continuar.':'Você já usou as análises deste mês. Elas voltam no dia 1º.')),planos(),el('p',{class:'fraco'},'Só conta a análise que termina. Se a leitura falhar, ela não é descontada.'))}
function entrar(){document.title='Entrar | Papero Licita';let email='';const caixa=el('div',{class:'col'});por('estreita',caixa);
  const aviso=el('p',{class:'erro',role:'alert',hidden:true});const tenta=(f,b)=>async e=>{e.preventDefault();aviso.hidden=true;b.disabled=true;try{await f()}catch(x){aviso.textContent=x.message[0].toUpperCase()+x.message.slice(1)+'.';aviso.hidden=false}b.disabled=false};
  const um=()=>{const i=el('input',{type:'email',id:'email',required:true,autocomplete:'email',value:email}),b=el('button',{class:'p'},'Receber código');
    caixa.replaceChildren(el('h1',{},'Entrar ou criar conta'),el('p',{class:'fraco'},`Mandamos um código para o seu e-mail. Conta nova começa com ${EU.planos.teste.analises} análises grátis.`),el('form',{class:'col',onsubmit:tenta(async()=>{email=i.value.trim();await api('POST','codigo',{email});dois()},b)},el('label',{for:'email'},'E-mail'),i,b,aviso),el('p',{class:'fraco peq'},'Ao entrar, você aceita os ',lk('/termos','termos de uso'),' e a ',lk('/privacidade','política de privacidade'),'.'));i.focus()};
  const dois=()=>{const i=el('input',{type:'text',id:'cod',inputmode:'numeric',autocomplete:'one-time-code',maxlength:7,required:true}),b=el('button',{class:'p'},'Entrar'),f=el('form',{class:'col',onsubmit:tenta(async()=>{await api('POST','entrar',{email,codigo:i.value});await quem();ir('/')},b)},el('label',{for:'cod'},'Código de 6 dígitos'),i,b,aviso);
    i.oninput=()=>{if(i.value.replace(/\D/g,'').length===6)f.requestSubmit()};
    caixa.replaceChildren(el('h1',{},'Confira seu e-mail'),el('p',{class:'fraco'},`Enviamos o código para ${email}. Ele vale por 10 minutos.`),f,el('button',{class:'lk',onclick:um},'Usar outro e-mail ou pedir outro código'));aviso.hidden=true;i.focus()};um()}
function conta(){const u=EU.usuario,P=EU.planos[u.plano];document.title='Conta | Papero Licita';por('texto',el('h1',{},'Conta'),el('div',{class:'col'},el('p',{},u.email),el('p',{},`Plano ${P.nome}: ${u.usadas} de ${u.total} análises usadas`+(u.plano==='teste'?'.':' neste mês.')),
    el('div',{class:'lin'},u.assinante?(EU.portal?el('button',{onclick:ops(async()=>{location.href=(await api('GET','portal')).url})},'Cancelar ou trocar o cartão'):el('p',{},'Para mudar a assinatura, escreva para '+EU.contato+'.')):el('a',{class:'bt',href:'/planos'},'Ver planos'),el('button',{onclick:ops(async()=>{await api('POST','sair');await quem();ir('/')})},'Sair'))),
  el('div',{class:'col'},el('h2',{},'Apagar a conta'),el('p',{class:'fraco'},'Apaga o e-mail, os arquivos e todas as análises. Não dá para desfazer.'),el('div',{},el('button',{class:'perigo',onclick:ops(async()=>{if(!confirm('Apagar a conta e todas as análises? Não dá para desfazer.'))return;await api('DELETE','conta');await quem();ir('/');recado('Conta apagada')})},'Apagar minha conta'))))}
const secoes=(t,s)=>{document.title=t+' | Papero Licita';por('texto',el('h1',{},t),s.map(([h,...p])=>el('section',{class:'col'},el('h2',{},h),p.map(x=>el('p',{},x)))))};
const privacidade=()=>secoes('Privacidade',[['O que guardamos','Seu e-mail, os arquivos que você envia, o resultado de cada análise e a data de uso. Se você assina, também o identificador da assinatura. O cartão fica só com a empresa de pagamento.'],
  ['Para quê','Para identificar sua conta, fazer a análise, controlar o plano e responder a você. Não vendemos dados nem usamos seus arquivos para treinar modelos.'],
  ['Quem mais participa','O serviço de e-mail que entrega o código, a hospedagem e a empresa de pagamento. Quando você cola um endereço do PNCP, os arquivos são baixados de lá.'+(EU.llm?' Trechos do edital passam por um modelo de linguagem, que revisa os alertas.':'')],
  ['Por quanto tempo',`As análises são apagadas no prazo do plano (${EU.planos.teste.dias} dias no teste). Ao apagar a conta, tudo sai do sistema, menos um código irreversível do e-mail com o número de análises usadas, para o teste grátis não recomeçar.`],
  ['Cookies','Um só, para manter você conectado. Não há rastreadores.'],['Seus direitos',`Você pode ver, corrigir e apagar seus dados na conta${EU.contato?' ou escrevendo para '+EU.contato:''}.`]]);
const termos=()=>secoes('Termos de uso',[['O serviço','O Papero Licita lê documentos de licitação e aponta exigências, mudanças e divergências, com a fonte. É um apoio à leitura. Pode errar e deixar itens de fora.'],
  ['Sua parte','Confira no original antes de decidir ou enviar proposta. Envie só arquivos que você pode usar. Não tente sobrecarregar nem burlar o serviço.'],
  ['Planos','A cobrança é mensal e renova sozinha até o cancelamento, que pode ser feito a qualquer momento. O limite de análises volta no dia 1º de cada mês. Análise que falha não é descontada.'],
  ['Desistência','Quem contrata pela internet pode desistir em até 7 dias e receber o dinheiro de volta, como prevê o Código de Defesa do Consumidor.'],['Contato',EU.contato||'Fale com quem instalou este programa.']]);

/* ---------- painel */
const ET={fila:['Na fila',''],lendo:['Lendo',''],pronta:['Pronta','ok'],falhou:['Não deu certo','er']};
async function comecar(arqs,pncp){const st=$('#etapa'),bs=T.querySelectorAll('button,input');bs.forEach(b=>b.disabled=true);
  try{const{id}=await api('POST','analises');
    for(const[i,a]of arqs.entries()){st.hidden=false;st.textContent=`Enviando ${i+1} de ${arqs.length}: ${a.name}`;await api('PUT',`analises/${id}/arquivos`,new Blob([a]),{'X-Nome':encodeURIComponent(a.name)})}
    await api('POST',`analises/${id}/iniciar`,{pncp});await quem();ir('/a/'+id)}
  catch(e){st.hidden=true;bs.forEach(b=>b.disabled=false);throw e}}
const inicia=ops(comecar);
async function painel(){let L;try{L=await api('GET','analises')}catch(e){return por('estreita',el('p',{class:'erro'},e.message))}
  const u=EU.usuario,arqs=el('input',{type:'file',multiple:true,hidden:true,accept:'.pdf,.zip,.docx,.xlsx,.xlsm',onchange:e=>e.target.files.length&&inicia([...e.target.files],'')}),end=el('input',{type:'text',id:'end',placeholder:'https://pncp.gov.br/app/editais/…',autocomplete:'off'});
  const alvo=el('div',{id:'alvo'},el('p',{},'Arraste para cá o ZIP ou os arquivos da licitação'),el('button',{class:'p',onclick:()=>arqs.click()},'Escolher arquivos'),arqs,el('p',{class:'fraco peq'},`PDF, ZIP, DOCX e XLSX, até ${EU.max_mb} MB`+(EU.local?'. Os arquivos ficam neste computador.':'')));
  alvo.ondragover=e=>{e.preventDefault();alvo.classList.add('sobre')};alvo.ondragleave=()=>alvo.classList.remove('sobre');alvo.ondrop=e=>{e.preventDefault();alvo.classList.remove('sobre');if(e.dataTransfer.files.length)inicia([...e.dataTransfer.files],'')};
  const acabou=u.total!=null&&u.usadas>=u.total;
  const linha=a=>{const r=a.resumo,sub=[r.orgao,r.sessao&&'sessão '+dataBR(r.sessao.slice(0,10)),r.documentos!=null&&pl(r.documentos,'documento','documentos'),r.mudancas&&pl(r.mudancas,'mudança','mudanças')].filter(Boolean).join(', ');
    return el('div',{class:'item'},el('div',{},a.estado==='falhou'?el('b',{},a.nome):lk('/a/'+a.id,a.nome),el('p',{class:'fraco peq'},a.erro?a.erro:sub||new Date(a.criado*1e3).toLocaleString('pt-BR',{dateStyle:'short',timeStyle:'short'}))),
      el('span',{class:'et '+ET[a.estado][1]},ET[a.estado][0]),el('button',{class:'lk peq apaga','aria-label':'Apagar '+a.nome,onclick:ops(async()=>{if(!confirm('Apagar esta análise e os arquivos dela?'))return;await api('DELETE','analises/'+a.id);painel()})},'Apagar'))};
  por('',el('div',{class:'col'},el('h1',{},'Nova análise'),acabou?el('p',{class:'erro'},u.plano==='teste'?'Você já usou as análises do teste grátis. ':'Você já usou as análises deste mês. ',lk('/planos','Ver planos')):[alvo,el('form',{class:'col',onsubmit:e=>{e.preventDefault();end.value.trim()?inicia([],end.value.trim()):end.focus()}},el('label',{for:'end'},'Ou cole o endereço da licitação no PNCP'),el('div',{class:'linput'},end,el('button',{},'Analisar'))),el('p',{id:'etapa',role:'status',hidden:true})]),
    el('section',{class:'col'},el('h2',{},'Suas análises'),L.length?el('div',{class:'lista'},L.map(linha)):el('p',{class:'fraco'},'Nenhuma ainda.',EU.exemplos.length>0&&[' ',lk('/exemplos','Veja exemplos prontos'),'.'])));
  if(L.some(a=>a.estado==='fila'||a.estado==='lendo')){const vez=()=>{if(location.pathname!=='/')return;end.value||end.disabled||T.contains(document.activeElement)?relogio=setTimeout(vez,3000):painel()};relogio=setTimeout(vez,3000)}}

/* ---------- análise */
async function analise(id){try{A=await api('GET','analises/'+id)}catch(e){if(e.codigo===404&&!EU.usuario)return ir('/entrar');return por('estreita',el('p',{class:'erro'},e.message),lk('/','Voltar'))}
  if(A.estado==='falhou')return por('estreita',el('h1',{},'Não deu para ler este pacote'),el('p',{class:'erro'},A.erro),!EU.local&&el('p',{class:'fraco'},'Esta tentativa não foi descontada do seu plano.'),el('a',{class:'bt p',href:'/'},'Tentar com outros arquivos'));
  if(A.estado!=='pronta'){const seg=Math.round(Date.now()/1e3-A.criado);por('estreita',el('div',{class:'espera',role:'status'},el('h1',{},A.estado==='fila'?'Na fila':'Lendo os documentos'),el('progress',{}),el('p',{class:'fraco'},seg>45?'Este pacote é grande e está demorando mais. Você pode sair desta página: a análise continua e fica na sua lista.':'Costuma levar poucos segundos.')));relogio=setTimeout(()=>location.pathname==='/a/'+id&&analise(id),900);return}
  R=await api('GET',`analises/${id}/relatorio`);aba=R.exigencias.some(e=>e.situacao==='exigido')||!(R.regras||[]).length?'docs':'reg';filtro={q:'',falta:false};tela()}
const GR={juridica:'Habilitação jurídica',fiscal:'Regularidade fiscal e trabalhista',economica:'Situação econômico-financeira',tecnica:'Capacidade técnica',declaracao:'Declarações',cadastro:'Cadastro',outro:'Outros'};
const EF={numero_data_ou_valor:'Número, data ou valor',sessao:'Data da sessão',valor_total:'Valor total',prazo_entrega:'Prazo de entrega',prazo_pagamento:'Prazo de pagamento',validade_proposta:'Validade da proposta',vigencia_contrato:'Vigência do contrato',vigencia_ata:'Vigência da ata',garantia_execucao:'Garantia de execução',impugnacao:'Prazo para impugnar',negacao_ou_excecao:'Negação ou exceção',obrigacao:'Obrigação'};
const MOT={text_loss:'parte do texto pode ter se perdido',garbled_text:'texto embaralhado',scanned_no_text:'página digitalizada, sem texto',sem_texto:'página sem texto',reading_order:'ordem de leitura duvidosa',unmapped_pages:'página não conferida',lida_por_ocr:'página digitalizada, lida pelo programa; confira números e nomes',desenho:'planta ou desenho'};
const tipos=()=>{const m=new Map;for(const e of R.exigencias){if(!m.has(e.tipo))m.set(e.tipo,{tipo:e.tipo,nome:e.nome.replace(/^Declaração: ./,x=>x.slice(-1).toUpperCase()),grupo:e.grupo,ex:[],rv:[]});m.get(e.tipo)[e.situacao==='exigido'?'ex':'rv'].push(e)}return[...m.values()]};
const efeito=a=>{const k=a.replace(/^(habilitacao|fato):/,'').replace(/ /g,'_'),t=R.exigencias.find(e=>e.tipo===k)||R.nao_encontrados.find(e=>e.tipo===k);return EF[k]||(t?t.nome:k.replace(/_/g,' '))};
function onde(f){const t=nomeArq(f.documento)+', '+(f.local||'página '+f.pagina)+(f.item?', item '+f.item:'')+(f.imagem?' (lido de imagem)':'');return f.pagina&&/\.pdf$/i.test(f.documento)||f.pagina&&!f.local?el('button',{class:'lk peq',onclick:e=>abrir(f,e.currentTarget)},t):el('span',{class:'fraco peq'},t)}
const fonte=(f,...antes)=>el('div',{class:'fonte'},antes,el('span',{class:'cita'},f.trecho),onde(f));
const mais=(n,a,b,f)=>n>0&&el('details',{},el('summary',{class:'fraco peq'},'Mais '+pl(n,a,b)),el('div',{class:'col'},f()));
const contras=()=>R.contradicoes.filter(c=>c.nivel==='principal'&&!c.provavel_ruido);
const ABAS={docs:['Documentos exigidos',()=>tipos().filter(t=>t.ex.length).length,docs],reg:['Regras da disputa',()=>(R.regras||[]).length,regras],mud:['O que mudou',()=>R.retificacoes.reduce((s,r)=>s+r.relevantes,0),mudancas],div:['Valores que não batem',()=>contras().length,divergencias],conf:['Talvez exigidos',()=>tipos().filter(t=>!t.ex.length).length,talvez],ler:['Ler no original',()=>new Set(R.nao_lido_com_seguranca.filter(x=>x.motivo!=='lida_por_ocr').map(x=>x.documento+x.pagina)).size+R.anexos_nao_encontrados.length+R.campos_em_branco.length,original]};
const temMarca=()=>R.exigencias.some(e=>e.fonte.bbox);
function tela(){const c=R.contratacao||{},F=R.fatos||{},itens=[];document.title=A.nome.slice(0,60)+' | Papero Licita';
  const s=(F.sessao&&F.sessao.valor)||(c.encerramento||'').slice(0,10);if(s){const d=Math.ceil((new Date(s+'T23:59')-Date.now())/864e5)-1;itens.push([F.sessao?'Sessão pública':'Propostas até',dataBR(s),d<0?'já passou':d===0?'é hoje':d===1?'é amanhã':`faltam ${d} dias`,F.sessao&&F.sessao.fonte])}
  if(F.valor_total||c.valor)itens.push(['Valor estimado',reais(F.valor_total?F.valor_total.valor:c.valor),F.valor_total?(F.valor_total.outros?'há outros valores no pacote':null):'do PNCP',F.valor_total&&F.valor_total.fonte]);
  for(const k of['prazo_entrega','prazo_pagamento','validade_proposta','vigencia_contrato'])if(F[k])itens.push([F[k].nome,valor(F[k].valor),F[k].outros?'há outros valores no pacote':null,F[k].fonte]);
  por('larga',el('div',{class:'col'},!!EU.usuario&&el('span',{},lk('/','‹ Suas análises')),A.id.startsWith('exemplo')&&!EU.usuario&&el('p',{class:'lin'},el('span',{class:'et av'},'Exemplo'),'Edital real, publicado no PNCP. ',lk('/entrar','Analise o seu de graça')),
      el('div',{class:'lin'},el('div',{},el('h1',{class:A.nome.length>90?'longo':null},frase(A.nome)),el('p',{class:'fraco'},[c.orgao,c.local,c.numero&&'nº '+c.numero].filter(Boolean).join(', '))),el('div',{class:'lin fim acoes'},el('a',{class:'bt p',href:`/api/analises/${A.id}/relatorio.pdf`,download:'relatorio.pdf'},'Baixar relatório'),temMarca()&&el('a',{class:'bt',href:`/api/analises/${A.id}/marcado`,download:'',title:'O documento original, com os trechos destacados e comentados'},'Baixar edital marcado'),el('button',{onclick:planilha},'Planilha'),!EU.local&&!!EU.usuario&&!A.id.startsWith('exemplo')&&el('button',{onclick:ops(async e=>{const b=e.currentTarget;b.disabled=true;try{recado('PDF enviado para '+(await api('POST',`analises/${A.id}/email`)).email)}finally{b.disabled=false}})},'Receber por e-mail')))),
    itens.length>0&&el('dl',{class:'fatos'},itens.map(([n,v,o,f])=>el('div',{},el('dt',{},n),el('dd',{},v),o&&el('dd',{class:'peq fraco'},o),f&&f.pagina&&el('dd',{},el('button',{class:'lk peq',onclick:e=>abrir(f,e.currentTarget)},'ver na página '+f.pagina))))),
    el('div',{class:'abas',role:'tablist'}),el('div',{class:'divide'},el('div',{class:'col',id:'painel',role:'tabpanel'})),el('p',{class:'fraco peq'},R.aviso));pintar()}
function pintar(){$('.abas').replaceChildren(...Object.entries(ABAS).map(([k,[t,n]])=>el('button',{role:'tab','aria-selected':String(k===aba),onclick:()=>{aba=k;pintar();$('.abas [aria-selected=true]').focus()}},t,el('span',{class:'num'},n()))));$('#painel').replaceChildren(...ABAS[aba][2]().flat(9).filter(Boolean))}
const salvar=ops(()=>A.id.startsWith('exemplo')?null:api('PUT',`analises/${A.id}/marcas`,A.marcas));
function docs(){const todos=tipos().filter(t=>t.ex.length),caixa=el('div',{class:'col'}),conta=el('p',{role:'status'});
  const listar=()=>{const n=todos.filter(t=>A.marcas[t.tipo]).length;conta.replaceChildren(el('b',{},`${n} de ${todos.length}`),' documentos que você já tem');
    const q=filtro.q.toLowerCase(),ts=todos.filter(t=>(!filtro.falta||!A.marcas[t.tipo])&&(!q||(t.nome+t.ex.map(e=>e.fonte.trecho).join()).toLowerCase().includes(q)));
    caixa.replaceChildren(...[...Object.keys(GR),...new Set(ts.map(t=>t.grupo).filter(g=>!GR[g]))].filter(g=>ts.some(t=>t.grupo===g)).flatMap(g=>[el('h3',{},GR[g]||g),el('div',{class:'grupo'},ts.filter(t=>t.grupo===g).map(t=>{const id='d-'+t.tipo,d=el('div',{class:'doc'+(A.marcas[t.tipo]?' feito':'')},el('b',{class:'nome'},t.nome),el('label',{class:'tenho',for:id},el('input',{type:'checkbox',id,'aria-label':'Já tenho: '+t.nome,checked:!!A.marcas[t.tipo],onchange:e=>{if(e.target.checked)A.marcas[t.tipo]=true;else delete A.marcas[t.tipo];salvar();d.classList.toggle('feito',e.target.checked);const k=todos.filter(t=>A.marcas[t.tipo]).length;conta.firstChild.textContent=`${k} de ${todos.length}`}}),'Já tenho'),el('div',{class:'corpo'},fonte(t.ex[0].fonte),mais(t.ex.length-1,'trecho','trechos',()=>t.ex.slice(1).map(e=>fonte(e.fonte)))));return d}))]));
    if(!ts.length)caixa.replaceChildren(vazio(todos.length?'Nada com esse filtro.':'Nenhum documento identificado com segurança. Veja "Talvez exigidos" e "Ler no original".'))};
  listar();return[el('p',{class:'fraco'},'É a lista do que o edital pede. Marque “Já tenho” em cada documento que estiver pronto; o que sobrar é o que falta providenciar.'+(A.id.startsWith('exemplo')?'':' As marcas ficam salvas e saem no relatório.')),conta,el('div',{class:'filtro'},el('input',{type:'search',placeholder:'Buscar na lista','aria-label':'Buscar na lista',value:filtro.q,oninput:e=>{filtro.q=e.target.value;listar()}}),el('label',{},el('input',{type:'checkbox',checked:filtro.falta,onchange:e=>{filtro.falta=e.target.checked;listar()}}),'Só o que ainda falta')),caixa,
    R.nao_encontrados.length>0&&el('details',{},el('summary',{},`${R.nao_encontrados.length} documentos comuns que não achei neste edital`),el('p',{class:'fraco peq'},'Não quer dizer que não sejam exigidos.'),el('ul',{},R.nao_encontrados.map(x=>el('li',{},x.nome))))]}
const bloco=(t,et,...f)=>el('div',{class:'doc sem'},el('div',{class:'corpo'},el('div',{class:'lin'},el('b',{},t),et),f));
function talvez(){const so=tipos().filter(t=>!t.ex.length),mis=tipos().filter(t=>t.ex.length&&t.rv.length),b=t=>bloco(t.nome,null,t.rv.slice(0,2).map(e=>fonte(e.fonte,el('span',{class:'fraco peq'},e.motivo))),mais(t.rv.length-2,'trecho','trechos',()=>t.rv.slice(2).map(e=>fonte(e.fonte))));
  return[el('p',{},'O edital fala destes documentos, mas não ficou claro se exige. Confira cada um.'),so.length?el('div',{class:'grupo'},so.map(b)):vazio('Nenhum caso em dúvida.'),mis.length>0&&el('details',{},el('summary',{},`Trechos duvidosos de ${pl(mis.length,'documento que já está','documentos que já estão')} na lista`),el('div',{class:'grupo'},mis.map(b)))]}
function divergencias(){const a=contras(),b=R.contradicoes.filter(c=>!a.includes(c)),car=c=>bloco(c.nome,c.gravidade==='baixa'?el('span',{class:'et'},'deve ser arredondamento'):null,c.pncp!=null&&el('p',{},'No PNCP: ',el('span',{class:'valor'},valor(c.pncp))),c.valores.map(v=>fonte(v.fontes[0],el('span',{class:'valor'},valor(v.valor)))));
  return[el('p',{},'Parte destes alertas compara coisas diferentes. Leia os dois trechos antes de pedir esclarecimento.'),a.length?el('div',{class:'grupo'},a.map(car)):vazio('Nenhuma divergência importante.'),b.length>0&&el('details',{},el('summary',{},`Outros ${b.length}, com mais chance de ser engano`),el('div',{class:'grupo'},b.map(car)))]}
// habilitação e prazos primeiro; número que mudou sem outro efeito, depois
const pesa=m=>m.afeta.some(a=>a.startsWith('habilitacao:'))?2:m.afeta.some(a=>a.startsWith('fato:'))?1:0;
const efeitos=m=>{const e=m.afeta.filter(a=>a.includes(':'));return[...new Set((e.length?e:m.afeta).map(efeito))].join(', ')};
function regras(){const L=R.regras||[];return L.length?[el('p',{},'Onde o edital trata de cada assunto que pesa na decisão de participar. Leia o trecho: o programa mostra, não interpreta.'),[...new Set(L.map(x=>x.grupo))].map(g=>[el('h3',{},g),el('div',{class:'grupo'},L.filter(x=>x.grupo===g).map(x=>bloco(x.nome,null,fonte(x.fontes[0]),mais(x.fontes.length-1,'trecho','trechos',()=>x.fontes.slice(1).map(f=>fonte(f))))))])]:[vazio('Não achei as regras da disputa neste pacote.')]}
function mudancas(){return R.retificacoes.length?R.retificacoes.map(r=>[el('div',{},el('h3',{},nomeArq(r.antes)+' → '+nomeArq(r.depois)),el('p',{class:'fraco'},`${pl(r.mudancas.length,'trecho mudou','trechos mudaram')}; ${r.relevantes} com efeito provável. Confira qual versão é a mais nova.`),r.por_imagem&&el('p',{class:'fraco'},'Uma das versões é digitalizada: só comparei valores, prazos, datas e documentos exigidos.')),
  el('div',{class:'grupo'},r.mudancas.filter(m=>m.afeta.length).sort((a,b)=>pesa(b)-pesa(a)).map(m=>bloco(efeitos(m),null,['antes','depois'].map(k=>m[k]?fonte(m[k],el('b',{class:k+' peq'},k==='antes'?'Antes':'Depois')):el('p',{class:'fraco peq'},k==='antes'?'Não existia antes.':'Foi retirado.')))))]):[vazio('O pacote só tem uma versão de cada documento.')]}
function original(){const por=new Map;for(const x of R.nao_lido_com_seguranca){const k=x.documento+'\n'+x.motivo;por.set(k,[...(por.get(k)||[]),x])}const S=R.cobertura.sem_destino;
  return[el('p',{},'O que o programa não leu com segurança ou não soube classificar. Leia estes pontos você.'),por.size?el('div',{class:'grupo'},[...por.values()].map(v=>bloco(nomeArq(v[0].documento),null,el('p',{},MOT[v[0].motivo]||v[0].motivo),v[0].pagina&&el('div',{class:'lin'},v.map(x=>el('button',{class:'lk',onclick:e=>abrir({documento:x.documento,pagina:x.pagina},e.currentTarget)},'página '+x.pagina)))))):vazio('Todas as páginas foram lidas com segurança.'),
    R.anexos_nao_encontrados.length>0&&[el('h3',{},'Anexos citados que não estão no pacote'),el('div',{class:'grupo'},R.anexos_nao_encontrados.map(a=>bloco(`Anexo ${a.anexo}: ${a.titulo}`,null,onde(a.citado_em))))],
    R.campos_em_branco.length>0&&[el('h3',{},'Campos que ficaram em branco'),el('div',{class:'grupo'},R.campos_em_branco.map(c=>bloco(c.campo.slice(0,90),null,fonte(c.fonte))))],
    S.length>0&&el('details',{},el('summary',{},pl(S.length,'outra obrigação','outras obrigações')+' sem tema definido'),el('div',{class:'grupo'},S.map(c=>el('div',{class:'doc sem'},fonte(c)))))]}
const urlDoc=(q,f)=>`/api/analises/${A.id}/${q}?nome=${encodeURIComponent(f.documento)}`;
let olho;
function abrir(f,de){fechar();const n=(R.documentos.find(d=>d.nome===f.documento)||{}).paginas||f.pagina;vendo={...f,p:f.pagina,n,de};const fo=de&&de.closest('.fonte');if(fo)fo.classList.add('vendo');
  const folhas=Array.from({length:n},(_,i)=>el('div',{class:'pag','data-p':i+1},el('span',{},`Página ${i+1}`)));
  const v=el('aside',{id:'ver','aria-label':'Documento original'},el('div',{class:'barra'},el('span',{class:'peq'},nomeArq(f.documento)),el('b',{class:'peq num',title:'Página'}),el('button',{id:'ant','aria-label':'Página anterior',onclick:()=>irPag(vendo.p-1)},'‹'),el('button',{id:'prox','aria-label':'Próxima página',onclick:()=>irPag(vendo.p+1)},'›'),el('a',{class:'bt so',target:'_blank',rel:'noopener'},'PDF'),el('button',{onclick:fechar},'Fechar')),el('div',{id:'folha',tabindex:0,role:'region','aria-label':'Páginas do documento'},folhas));
  $('.divide').classList.add('aberta');$('.divide').append(v);if(matchMedia('(min-width:62.01rem)').matches&&$('.divide').getBoundingClientRect().top>68)scrollBy(0,$('.divide').getBoundingClientRect().top-68);
  // só carrega a página que está perto da vista e parou ali
  olho=new IntersectionObserver(es=>es.forEach(({target:g,isIntersecting:s})=>{clearTimeout(g.espera);if(s&&!g.pronta)g.espera=setTimeout(()=>carrega(g),120)}),{root:$('#folha'),rootMargin:'700px 0px'});
  $('#folha').onscroll=()=>{const a=$('#folha'),m=a.scrollTop+a.clientHeight/3,g=[...a.children].findLast(x=>x.offsetTop<=m);if(g)marca(+g.dataset.p)};
  carrega(folhas[f.pagina-1]);irPag(f.pagina);folhas.forEach(g=>olho.observe(g))}
const marca=p=>{vendo.p=p;$('#ver .barra b').textContent=`${p} de ${vendo.n}`;$('#ant').disabled=p<=1;$('#prox').disabled=p>=vendo.n;$('#ver a').href=urlDoc('pdf',vendo)+'#page='+p};
function irPag(p){const a=$('#folha'),g=a.children[p-1];if(!g)return;a.scrollTop=g.offsetTop;marca(p)}
function carrega(g){if(g.pronta)return;g.pronta=true;const v=vendo,p=+g.dataset.p,alvo=p===v.pagina&&v.bbox;
  const i=el('img',{alt:`Página ${p} do documento`,src:urlDoc('folha',v)+'&p='+p+(alvo?'&caixa='+v.bbox.join(','):'')});
  i.onload=()=>{if(vendo!==v)return;g.style.aspectRatio=i.naturalWidth+'/'+i.naturalHeight;g.replaceChildren(i);if(p===v.pagina&&!v.foi){v.foi=true;const a=$('#folha');a.scrollTop=g.offsetTop+(alvo?Math.max(0,v.bbox[1]*2*g.clientHeight/i.naturalHeight-a.clientHeight/3):0)}};
  i.onerror=()=>g.replaceChildren(vazio('Não consegui mostrar esta página. Abra o PDF.'))}
function fechar(){const v=$('#ver');if(!v)return;olho.disconnect();v.remove();$('.divide').classList.remove('aberta');T.querySelector('.fonte.vendo')?.classList.remove('vendo');if(vendo?.de?.isConnected)vendo.de.focus({preventScroll:true});vendo=null}
addEventListener('keydown',e=>{if(e.key==='Escape')fechar()});
function planilha(){const q=v=>{v=String(v??'');if(/^[=+\-@\t\r]/.test(v))v="'"+v;return'"'+v.replace(/"/g,'""')+'"'};
  const l=[['Documento','Situação','Separado','Arquivo','Página','Item','Trecho'],...R.exigencias.map(e=>[e.nome,e.situacao==='exigido'?'exigido':'conferir',A.marcas[e.tipo]?'sim':'',nomeArq(e.fonte.documento),e.fonte.pagina||e.fonte.local,e.fonte.item,e.fonte.trecho])];
  const a=el('a',{href:URL.createObjectURL(new Blob(['\ufeff'+l.map(x=>x.map(q).join(';')).join('\r\n')],{type:'text/csv'})),download:'habilitacao.csv'});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1e3)}
rota();
