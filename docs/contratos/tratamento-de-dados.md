# Acordo de tratamento de dados pessoais

> **Minuta. Não use sem revisão de um advogado.** Descreve o que o programa faz na versão de 28/12/2026. O que está entre [colchetes] depende de quem opera o servidor. Se o programa ou os fornecedores mudarem, o texto precisa mudar junto.

Anexo ao contrato entre **[RAZÃO SOCIAL, CNPJ]** ("Operadora") e **[RAZÃO SOCIAL, CNPJ]** ("Controladora"), nos termos da Lei nº 13.709/2018 (LGPD).

## 1. Papéis

1.1. A Controladora decide quais documentos envia e quem da sua equipe tem acesso. Nesses dados, a Operadora trata em nome dela e segundo as instruções dela (LGPD, art. 39), que são este acordo e o uso das funções do serviço.

1.2. A Operadora é controladora dos dados que usa para manter a conta e cobrar: e-mail de quem entra, registro de uso e identificador da assinatura.

1.3. A Operadora também mantém um índice de contratos e licitações públicos, lido do PNCP. **[O advogado deve confirmar a base legal desse índice.]** O índice não guarda contratos de fornecedor pessoa física.

## 2. O que é tratado

| Dado | De quem | Para quê | Por quanto tempo |
|---|---|---|---|
| E-mail | Pessoas da equipe | Entrar, receber avisos, identificar quem fez cada mudança | Até apagar a conta |
| Editais e anexos enviados ou baixados do PNCP | Servidores públicos e representantes citados nos documentos | Análise | Prazo do plano: 30 dias no teste, 180 no Individual, 1 ano no Escritório, 2 anos no Empresa |
| Contratos assinados, publicados no PNCP | Signatários citados | Ler prazo, reajuste e garantia | Enquanto a empresa estiver no painel |
| PDF de atestado | Quem assina o atestado | Mostrar o original e cruzar com o edital | Até apagar o atestado, a empresa ou a conta |
| PDF de certidão | Quem consta nela | Ler tipo e validade | Apagado logo depois da leitura; ficam só o tipo e a validade |
| Convenção coletiva e planilha de custos, para a repactuação | Signatários citados | Ler o aumento, a data e a parte da mão de obra | Apagado logo depois da leitura; nada fica guardado |
| Número de WhatsApp | Pessoas da equipe que ativarem | Mandar o resumo da semana | Até a pessoa desligar ou apagar a conta |
| Nome, contato, CNPJ e recado do formulário | Quem pede contato | Responder | 1 ano |
| Responsável e anotações | Pessoas indicadas pela Controladora | Organizar o trabalho | Até apagar o registro ou a conta |
| Papel timbrado: nome e cargo de quem assina, contato, endereço e logo | Pessoa indicada pela Controladora | Preencher os ofícios | Até mudar o cadastro, ou apagar a empresa ou a conta |
| Notas a receber: número, datas e valores | Empresa; o contrato pode citar pessoas | Calcular atraso e gerar a cobrança | Até apagar a nota, a empresa ou a conta. A planilha e o XML são lidos no navegador e não chegam ao servidor |
| Custos do lance | Empresa | Calcular o preço mínimo | Prazo da análise |
| CNPJ e nome de parceiros | Empresas indicadas pela Controladora | Conferir nos cadastros CEIS e CNEP | Até tirar da lista ou apagar a conta |
| Histórico de mudanças | Pessoas da equipe | Saber quem fez o quê | 2 anos, ou até apagar a conta |

2.1. O serviço não pede dados sensíveis (LGPD, art. 5º, II). A Controladora se compromete a não enviar documentos que os contenham sem necessidade.

2.2. Os dados não são vendidos nem usados para treinar modelos de inteligência artificial.

## 3. Quem mais participa

| Suboperador | Função | O que recebe | País |
|---|---|---|---|
| [HOSPEDAGEM] | Servidor e cópias de segurança | Todos os dados do serviço | [PAÍS] |
| [SERVIÇO DE E-MAIL] | Entrega de códigos e avisos | E-mail e texto dos avisos | [PAÍS] |
| [META, se o WhatsApp for ligado] | Entrega do resumo da semana | Número, nome da empresa e texto do resumo | [PAÍS] |
| BrasilAPI (cadastro público do CNPJ) | Razão social, cidade e endereço da empresa, para o ofício | Só o número do CNPJ | **[confirmar]** |
| [PROVEDOR DE LLM, se ligado] | Revisão dos alertas | Só os trechos do edital ligados a cada alerta | [PAÍS] |

3.1. A empresa de pagamento recebe da própria Controladora os dados do cartão, que não passam pela Operadora.

3.2. Mudança de suboperador é avisada com **[30 dias]** de antecedência. A Controladora pode se opor e, sem acordo, encerrar sem multa.

3.3. **Transferência internacional.** Se algum suboperador estiver fora do Brasil, aplicam-se os arts. 33 a 36 da LGPD e a Resolução CD/ANPD nº 19/2024. **[Anexar as cláusulas-padrão da ANPD, sem alterar o texto, ou indicar outra hipótese legal.]**

3.4. Se a Controladora criar chaves de acesso ou webhook, os sistemas que os recebem são escolha e responsabilidade dela.

## 4. Segurança

4.1. O programa oferece hoje:

- a) entrada por código de uso único, enviado por e-mail, sem senha guardada;
- b) códigos, sessões e chaves de acesso guardados só como resumo criptográfico;
- c) níveis de acesso por pessoa (administra, edita, só vê) e restrição por empresa;
- d) histórico de quem mudou o quê, que a equipe não consegue editar;
- e) conexão cifrada (HTTPS) quando instalado com a configuração fornecida;
- f) separação entre contas, verificada em teste automático.

4.2. Cabe a quem opera o servidor: **[disco cifrado, atualizações do sistema, acesso restrito e registrado ao servidor, disco das cópias de segurança cifrado]**.

> *Nota para quem vende: os arquivos ficam no disco sem cifra própria do programa, e o segredo do webhook fica legível no banco, porque é preciso para assinar os envios. Não há segundo fator de autenticação nem certificação de segurança. Não prometa o que falta.*

## 5. Incidentes

5.1. A Operadora avisa a Controladora em até **[24 horas]** depois de saber de um incidente com dados pessoais dela, com o que já souber: natureza, dados e pessoas afetadas, medidas tomadas e riscos.

5.2. O prazo é curto porque a Controladora, quando houver risco ou dano relevante, tem **três dias úteis** para comunicar a ANPD e os titulares (LGPD, art. 48, e Resolução CD/ANPD nº 15/2024).

## 6. Direitos dos titulares

6.1. Pedido recebido pela Operadora sobre dados da Controladora é repassado a ela em até **[2 dias úteis]**, sem resposta direta ao titular.

6.2. A Controladora corrige e apaga dados pelo próprio serviço. O que não der para fazer por lá, a Operadora faz em até **[5 dias úteis]**.

6.3. Encarregado da Operadora: **[NOME E CONTATO]**. Da Controladora: **[NOME E CONTATO]**.

## 7. Verificação

7.1. A Operadora responde, até **[uma vez por ano]**, a questionário de segurança da Controladora e mostra evidências do que está neste acordo.

## 8. Fim do contrato

8.1. A Controladora pode baixar os dados antes de encerrar.

8.2. Ao apagar a conta, tudo sai do serviço na hora, exceto um código irreversível do e-mail com o número de análises usadas, que impede recomeçar o teste grátis. Das cópias de segurança, sai em até 14 dias.

8.3. Fica guardado só o que a lei exigir, pelo prazo que ela exigir.

## 9. Responsabilidade

9.1. **[A redigir pelo advogado, conforme os arts. 42 a 45 da LGPD.]**

**[LOCAL, DATA E ASSINATURAS]**
