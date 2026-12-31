# Como lançar o Papero Licita

O que falta entre a demonstração e as primeiras vendas, na ordem. Preços consultados em dezembro de 2026; confira antes de contratar.

| Passo | O que resolve | Quem faz |
|---|---|---|
| 1. Revisar o gabarito | os números de Resultados dos testes deixam de ser provisórios | alguém que trabalha com licitação |
| 2. Mostrar a 5 ou 10 consultorias | saber se alguém paga | você |
| 3. Escolher o LLM | ligar a versão com IA | você, com uma chave de API |
| 4. Servidor, domínio e e-mail | o site abre | você |
| 5. Cobrança | o site vende | você, com CNPJ |
| 6. Jurídico e conferência | vender sem risco desnecessário | advogado, contador e especialista em contratos |

Só passe do passo 2 se umas três pessoas aceitarem pagar. Até lá a demonstração basta.

## 1. Revisar o gabarito

Mande a página de revisão a quem trabalha com habilitação e calcule os números com o arquivo que voltar. O passo a passo está em [REVISAO.md](REVISAO.md).

Se mudar alguma regra depois disso, o número deixa de valer: colete um mês novo e meça de novo. Depois atualize `benchmark/imagem.py` e rode-o para refazer a imagem de RESULTADOS.md.

## 2. Mostrar a quem compra

**Comece por limpeza, vigilância e manutenção.** São contratos longos, com mão de obra, reajuste todo ano e muitas notas. O programa resolve mais para elas do que para quem só vende material.

**Antes da visita.** Deixe o painel da empresa pronto, para abrir na hora:

```bash
docker compose exec app papero-licita visita 00.000.000/0001-00 11.111.111/0001-11
```

Os CNPJs da lista e os dos clientes são lidos de novo toda madrugada. Abra `https://SEU-DOMINIO/consulta#CNPJ` no dia e confira dois contratos no PNCP antes de sair.

**A abertura.** Use o número que a tela mostra:

> "Vocês têm 6 contratos com um ano ou mais sem reajuste publicado. Pela conta do IPCA, dá perto de R$ 9 mil por mês. É estimativa: o índice certo está no contrato, e pode haver pedido que o órgão ainda não publicou. Posso mostrar um por um?"

Em limpeza e vigilância, a tela costuma dar o número de contratos sem valor: a mão de obra sobe pela convenção coletiva, e não por índice. Diga só quantos contratos são e peça a convenção em PDF para fazer a conta da repactuação na hora.

Não diga que a empresa perdeu dinheiro. Diga que não há reajuste publicado.

**Durante a conversa**, nesta ordem: abrir um contrato, baixar o ofício em Word, mostrar as notas a receber. Depois pergunte:

1. Falta algum contrato, ou alguma data está errada?
2. Quem controla hoje vencimento, reajuste e nota atrasada, e em quê?
3. Quanto vocês têm para receber de órgão público hoje, e há quanto tempo?
4. Até onde vocês baixam o lance, e quem decide?

**A oferta: piloto de 30 dias, sem pagar.** Em troca, os números reais e um depoimento, com o [termo do piloto](contratos/piloto.md). Libere e o programa encerra sozinho:

```bash
docker compose exec app papero-licita plano EMAIL empresa --dias 30
```

No fim do piloto, ofereça o plano: R$ 149 para consultoria ou equipe pequena, R$ 699 para empresa com muitos contratos, com implantação e suporte. Preço dito antes do piloto evita surpresa.

Para consultorias, mande a [demonstração](https://beatrizalmeidaf.github.io/papero-licita/) e ofereça analisar um edital que elas já leram: o que ele deixou passar, o que apontou à toa e quanto tempo levaria à mão.

## 3. Escolher o LLM

**Comece sem LLM.** A lista de documentos não depende dele. Ele serve para revisar os alertas de divergência, e o ganho medido foi de 73% para 83% de acerto, em 22 alertas de um mês.

**De quem é a chave:** sua, de um serviço comercial, e o custo entra no preço. São centavos por mês por cliente. Pedir a chave do cliente complica o cadastro, obriga a guardar segredo de terceiros e deixa a qualidade depender de um modelo que ninguém mediu. Servidor próprio com GPU custa muito mais do que esse volume justifica. Chave do cliente só faz sentido para quem instala o sistema na própria empresa, e isso já funciona pelo `.env`.

Medidos aqui, todos abertos:

| Modelo | Junho: alertas que procedem | Alertas reais mantidos (5 meses) |
|---|---|---|
| sem LLM | 16 de 22 (73%) | – |
| Qwen3-14B | 15 de 18 (83%) | 64 de 67 |
| Gemma-3-12B | 16 de 18 (89%) | 62 de 67 |
| Gemma-3-4B | 16 de 21 (76%) | 67 de 67 |
| Llama-3.1-8B | 13 de 15 (87%) | 52 de 67 |

O Qwen3-14B é o melhor equilíbrio entre estes, mas pede uma GPU ligada, que custa mais que uma API no começo. **Nenhum modelo comercial foi testado: falta uma chave de API.** Candidatos baratos, em dólar por milhão de tokens:

| Modelo | Entrada | Saída | Endereço (`PAPERO_LLM`) |
|---|---|---|---|
| `claude-haiku-5-5` | 0,10 | 0,50 | `https://api.anthropic.com/v1` |
| `gpt-6-luna` | 0,10 | 0,50 | `https://api.openai.com/v1` |
| `gemini-2.5-flash-lite` | 0,10 | 0,40 | `https://generativelanguage.googleapis.com/v1beta/openai` |
| `gemini-3.8-flash` (preço a partir de 01/2027) | 1,50 | 7,50 | idem |

Preços: [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing), [OpenAI](https://developers.openai.com/docs/pricing), [Google](https://ai.google.dev/gemini-api/docs/pricing). A Anthropic descreve o endereço compatível dela como [feito para testar e comparar](https://platform.claude.com/docs/en/api/openai-sdk); se ela ganhar, troque pela API própria.

**O custo não decide.** Em junho, 59 licitações geraram 22 alertas: 13 mil tokens de entrada e 830 de saída. Mesmo no modelo mais caro da tabela são cerca de US$ 0,03 pelo mês inteiro. Modelo que raciocina gasta mais saída, e ainda assim fica em centavos.

Para medir um modelo, com a chave dele em `PAPERO_LLM_CHAVE`:

```bash
export PAPERO_LLM_CHAVE=...
# monta as perguntas; precisa dos editais coletados e do cache (ver RESULTADOS.md)
python benchmark/filtro_alertas.py entrada alertas.json CACHE_JUN=dados/pncp_jun
python benchmark/llm_api.py alertas.json haiku.json https://api.anthropic.com/v1 claude-haiku-5-5 0.10 0.50
python benchmark/filtro_alertas.py medir alertas.json haiku.json ROTULOS.json
```

**Como decidir:** fique com o mais barato que mantenha todos os alertas reais, ou perca no máximo um, e passe de 83%. Depois confirme num mês que nenhum modelo viu, com pelo menos 50 alertas julgados. Se nenhum passar, venda só a versão sem IA.

Para ligar, preencha no `.env` `PAPERO_LLM`, `PAPERO_LLM_MODELO`, `PAPERO_LLM_CHAVE` e os planos que têm a revisão em `PAPERO_LLM_PLANOS`. A página de planos mostra a diferença sozinha. A página de privacidade passa a dizer que trechos vão para um modelo de linguagem.

## 4. Servidor, domínio e e-mail

**Servidor.** Linux com Docker, 4 núcleos e 12 GB de memória ou mais, para duas análises ao mesmo tempo. Com 8 GB, use `PAPERO_SIMULTANEAS=1`. Uma máquina de 4 núcleos dedicados e 16 GB na Hetzner estava em torno de € 86 por mês ([comparação](https://www.bitdoze.com/hetzner-cloud-cost-optimized-plans/)); as de núcleo compartilhado custam menos e servem para começar. Não use servidor da universidade: é compartilhado e não foi feito para vender serviço. Para testar nele só com você, veja [Testar antes, sem abrir para a internet](#testar-antes-sem-abrir-para-a-internet).

**Domínio.** Registre no [Registro.br](https://registro.br) (cerca de R$ 40 por ano) e aponte um registro `A` para o IP do servidor.

**E-mail.** O login depende dele. Contrate um serviço de envio com SMTP, cadastre o domínio e publique os registros SPF, DKIM e DMARC que ele indicar. Sem isso o código cai no spam.

```bash
git clone https://github.com/beatrizalmeidaf/papero-licita && cd papero-licita/implantacao
cp exemplo.env .env                                   # preencha
python3 -c "import secrets; print(secrets.token_hex(32))"   # vai em PAPERO_SEGREDO
docker compose up -d --build
docker compose logs -f app
```

O Caddy cuida do HTTPS. Se faltar segredo, SMTP, contato ou responsável, o servidor não abre e diz o que falta.

Confira antes de divulgar:

- [ ] o código chega no Gmail e no Outlook, fora do spam;
- [ ] uma análise por ZIP e outra por endereço do PNCP terminam;
- [ ] um CNPJ conhecido traz os contratos, com as mesmas datas da página do PNCP;
- [ ] a conta do reajuste de um contrato bate com a [Calculadora do Cidadão](https://www3.bcb.gov.br/CALCIDADAO/publico/corrigirPorIndice.do?method=corrigirPorIndice), do Banco Central (o servidor precisa alcançar `api.bcb.gov.br`);
- [ ] o ofício baixado abre no Word com o timbre, a razão social e a cidade (vêm de `brasilapi.com.br`; sem resposta, a pessoa digita);
- [ ] a tela de licitações abertas mostra a hora da última leitura e nenhuma modalidade faltando;
- [ ] uma pessoa com acesso “só vê” não consegue mudar nada;
- [ ] o radar de um CNPJ conhecido traz contratos do ramo dele;
- [ ] o resumo por e-mail chega e o link da agenda abre no Google Agenda;
- [ ] a página abre no celular;
- [ ] "Apagar minha conta" funciona;
- [ ] a cópia de segurança foi restaurada uma vez.

**Cópia de segurança.** O programa copia o banco, os atestados e as análises todo dia para `/dados/copias` e guarda 14 dias. Isso protege de erro, não da perda do servidor. Para isso, monte outro disco ou uma pasta de outra máquina no `compose.yaml` e aponte `PAPERO_COPIAS` para ela:

```yaml
    volumes: [dados:/dados, /mnt/copias:/copias]   # e PAPERO_COPIAS=/copias no .env
```

Use um disco cifrado: a cópia tem os dados dos clientes. O índice do PNCP fica de fora, porque pode ser carregado de novo. Para testar a volta, sem mexer nos dados em uso:

```bash
docker compose exec app papero-licita copia
docker compose exec app papero-licita restaurar /dados/copias/papero-AAAA-MM-DD.tar.gz /tmp/volta
```

**Sanções.** Uma vez por dia o servidor baixa as listas CEIS e CNEP do Portal da Transparência. Ele precisa alcançar `portaldatransparencia.gov.br`. A tela mostra a data da lista.

**Exemplos do site.** `PAPERO_EXEMPLOS` recebe endereços do PNCP separados por espaço. O servidor analisa cada um ao subir e eles aparecem sem login. Mantenha a concorrência do Espírito Santo em primeiro: o destaque da página inicial aponta para ela.

**Contratos do PNCP.** A consulta grátis pede à busca pública do portal os contratos do CNPJ, de qualquer data, e guarda a resposta por 12 horas. Essa busca derruba parte das conexões: o programa repete com pausa e, sem resposta, usa o índice e avisa na tela. O radar, as filiais e os preços dependem do índice. Para isso o servidor lê todos os contratos publicados, dia a dia, e monta um índice próprio. Só guarda fornecedor com CNPJ.

- A carga começa sozinha ao subir, do dia mais novo para trás. Leva de 3 a 4 horas por ano de contratos, estimativa feita com cerca de um mês carregado. O site funciona enquanto isso e mostra desde quando os contratos aparecem.
- Reserve de 2 a 3 GB de disco por ano carregado, com folga.
- `PAPERO_CONTRATOS_DESDE` é a data mais antiga. Contrato ainda em vigor publicado antes dela não aparece. Os de serviço contínuo podem durar até 10 anos: para clientes com contratos antigos, recue a data.
- O índice fica em `/dados/contratos.db`. Não precisa de cópia de segurança, porque pode ser carregado de novo.
- `PAPERO_CONTRATOS=nao` desliga a busca. Sobra o cadastro à mão.

**Licitações abertas.** O servidor relê a lista inteira do PNCP de 4 em 4 horas e depois lê os itens de cada licitação nova. O PNCP limita os pedidos por máquina: a primeira leitura leva mais de uma hora, e a dos itens, várias. A tela diz o que ainda falta. Usa o mesmo arquivo do índice de contratos.

**Integração.** `PAPERO_API_PLANOS` diz quais planos têm chaves e webhook (de fábrica, `teste,empresa`). O webhook só aceita endereços públicos.

**Contato.** O formulário da página inicial manda o pedido para `PAPERO_CONTATO` e guarda uma cópia por um ano. Com `PAPERO_WHATSAPP`, aparece também o botão “Falar no WhatsApp”.

**Resumo por WhatsApp (opcional).** Segunda de manhã, cada pessoa que ativou recebe o que mais pesa na semana, com o reajuste em primeiro. Usa a API oficial da Meta, que cobra por mensagem ([preços](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing?locale=pt_BR)). Foi testado só com uma Meta simulada: mande um resumo para você antes de oferecer.

1. Crie a conta do WhatsApp Business na Meta, com um número que não esteja em uso no aplicativo.
2. Crie o modelo `resumo_semanal`, categoria utilidade, idioma português (BR). O texto tem três campos:

   ```text
   Resumo da semana do Papero Licita para {{1}}:

   {{2}}

   No painel: {{3}}.
   Para não receber mais, responda SAIR.
   ```

   Acrescente um botão de site com endereço dinâmico: `https://SEU-DOMINIO/{{1}}`.

   Crie também o `aviso_prazo`, com o mesmo botão. Ele sai dois dias antes de cada prazo (na sexta, se o dia cair no fim de semana), só para quem cuida dele:

   ```text
   Prazo perto, de {{1}}:

   {{2}}

   No painel: {{3}}.
   Para não receber mais, responda SAIR.
   ```

3. Preencha no `.env`: `PAPERO_ZAP_TOKEN` (token permanente), `PAPERO_ZAP_ID` (Phone number ID), `PAPERO_ZAP_NUMERO` (com 55), `PAPERO_ZAP_SEGREDO` (App secret) e `PAPERO_ZAP_VERIFICA` (uma palavra sua).
4. Cadastre o webhook `https://SEU-DOMINIO/api/zap/webhook` com essa palavra e assine o campo `messages`.
5. No painel, em Conta, ative e mande a mensagem que ele abre no WhatsApp. É ela que prova que o número é da pessoa. “SAIR” desliga.

**Avisos.** As licitações em aberto são conferidas no PNCP de 4 em 4 horas, e de hora em hora na véspera e no dia. Os e-mails saem pelo mesmo SMTP do login: confira o limite diário do seu plano de envio.

**Limites.** É um processo só: não suba duas cópias sobre os mesmos dados. Pacote com milhares de páginas leva mais de um minuto. Página escaneada soma cerca de 1 s de processador cada; `PAPERO_OCR_PAGINAS` limita quantas são lidas por licitação (400 de fábrica; 0 desliga).

**O que já foi testado.** `implantacao/teste/rodar.sh` sobe tudo em Docker com um servidor de e-mail falso e faz o caminho do cliente: HTTPS, código por e-mail, análise, PDF, relatório por e-mail e painel, com contrato, certidão e agenda. Nele a busca de contratos no PNCP fica desligada. Roda no GitHub a cada mudança na `main`. Falta testar com o seu serviço de e-mail e o seu domínio: chegar à caixa de entrada depende deles.

### Testar antes, sem abrir para a internet

Serve para usar o sistema completo, com os seus dados, em qualquer Linux a que você tenha acesso por SSH. Só responde dentro da máquina.

```bash
# no servidor
mkdir -m 700 -p ~/papero-dados
PAPERO_DADOS=~/papero-dados PAPERO_CONTRATOS_DESDE=2026-10-01 papero-licita servidor --porta 8790

# no seu computador; depois abra http://127.0.0.1:8790
ssh -L 8790:127.0.0.1:8790 USUARIO@SERVIDOR
```

Sem SMTP, o código de entrada aparece no terminal do servidor. Use `servidor`, não `interface`: a `interface` não pede login, e outras pessoas da mesma máquina conseguiriam abri-la. O site fecha junto com o terminal. Se já houver um índice de contratos, aponte `PAPERO_CONTRATOS` para o arquivo.

## 5. Cobrança (Stripe)

1. Crie um **Payment Link** de assinatura mensal para cada plano, com o mesmo preço do `.env`.
2. Em cada link, ponha o metadado `plano` com o valor `individual`, `escritorio` ou `empresa`. Sem ele o pagamento não libera o plano.
3. Crie um webhook para `https://SEU_DOMINIO/api/pagamento` com os eventos `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `customer.subscription.updated` e `customer.subscription.deleted`. O segredo `whsec_…` vai em `PAPERO_STRIPE_WEBHOOK`.
4. Ative o portal do cliente e ponha o link em `PAPERO_STRIPE_PORTAL`: é onde a pessoa cancela.
5. **Faça uma compra em modo de teste, cancele e confira se o plano muda nas duas vezes.** Isso ainda não foi feito com o Stripe de verdade.

Quem pagar por Pix ou boleto fora do Stripe: `docker compose exec app papero-licita plano EMAIL individual`.

**Planos sugeridos** (nenhum preço foi testado com cliente):

| Plano | Preço | Análises | IA |
|---|---|---|---|
| Teste | grátis | 3 no total | sim |
| Individual | R$ 49 por mês | 20 | não |
| Escritório | R$ 149 por mês | 100 | sim |
| Empresa | R$ 699 por mês, com implantação e suporte | 500 | sim |

O painel existe em todos. Teste e Individual têm 1 CNPJ e 2 pessoas; Escritório, 5 e 5; Empresa, 20 e 20.

O Individual fica na faixa de quem já vende isso: [Adjudica](https://adjudica.com.br/analise-do-edital) a partir de R$ 49,90. Com esses preços, o servidor de € 86 se paga com cerca de 11 assinantes do Individual, ou 4 do Escritório, sem contar imposto, taxa do cartão e o seu tempo.

Se muita gente disser que participa de poucas licitações, teste também uma análise avulsa por cerca de R$ 15; o site ainda não vende avulso.

Enquanto o ganho da IA não estiver confirmado com mais casos, não a use como motivo principal do preço. O que separa os planos é o volume.

## 6. Jurídico e conferência

- CNPJ e nota fiscal de serviço: veja com um contador o enquadramento.
- **Contratos:** há minutas do [contrato de uso](contratos/servico.md), do [termo do piloto](contratos/piloto.md), do [acordo de suporte](contratos/suporte.md) e do [acordo de tratamento de dados](contratos/tratamento-de-dados.md). Um advogado precisa revisar as quatro. Preencha os colchetes com o que você consegue cumprir: cópia de segurança, monitoramento e horário de atendimento dependem de você, não do programa.
- **Contas e ofícios:** entregue [VALIDACAO.md](VALIDACAO.md) a quem trabalha com contratos públicos, antes de cobrar de alguém. São cinco contas para refazer e quatro ofícios para ler.
- Peça a um advogado que revise as páginas de privacidade e termos. Elas descrevem o que o programa faz, mas não passaram por revisão.
- O contrato precisa dizer que é apoio à leitura e que a decisão é do cliente. O site já diz.
- **Licença:** o código é público, para uso não comercial. Quem quiser copiar para vender precisa da sua permissão, mas consegue ler tudo. Se isso incomodar, torne o repositório privado antes do lançamento. Na conta gratuita do GitHub, a demonstração no Pages sai do ar junto.

## Atualizar a demonstração

```bash
export PAPERO_INDICE=/caminho/contratos.db              # de onde sai o recorte da busca
python implantacao/demo.py pagina PACOTE [PACOTE ...]   # pastas baixadas do PNCP, com processo.json
```

A demonstração oferece 10 análises grátis do edital de quem visita. A leitura roda no navegador da pessoa, com o mesmo código do servidor (`implantacao/motor.js`, `motor.py` e `gratis.js`), e o arquivo não sai do computador dela. Para montar, `PAPERO_MOTOR` aponta para a pasta com os arquivos de `implantacao/motor.sha256`: o núcleo do Pyodide 314.0.8 e as bibliotecas, cerca de 20 MB. No navegador não há leitura de página escaneada, RAR nem 7Z, e a contagem das 10 fica no próprio navegador: quem limpar os dados recomeça.

A consulta por CNPJ da demonstração usa um recorte do índice: publique de novo quando ele andar. `PAPERO_WHATSAPP` mostra o botão de contato.

**Domínio próprio na demonstração.** Rode com `PAPERO_DEMO_DOMINIO=licita.exemplo.com.br`: as páginas passam para a raiz e o arquivo `CNAME` sai junto. No Registro.br, aponte um `CNAME` do subdomínio para `beatrizalmeidaf.github.io`. O fim do vídeo mostra o e-mail de `CONTATO` (em `implantacao/demo.py`), e não o endereço do site.

O vídeo sai de `implantacao/video.py`, com a demonstração aberta num endereço local. Grave de novo quando as telas mudarem:

```bash
FONTE=/caminho/Inter.ttf SOFFICE=/caminho/soffice python implantacao/video.py http://127.0.0.1:8765/papero-licita docs/video
```

A música é sintetizada por `implantacao/trilha.py`: não usa gravação de ninguém e não pede licença. `SOFFICE` (LibreOffice) serve para mostrar a folha do Word como ela sai; sem ele, aparece o texto do ofício.

O conteúdo de `pagina` vai para a branch `gh-pages`. Ela é só de leitura: não recebe arquivos nem cria conta.
