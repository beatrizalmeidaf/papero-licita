# Resultados e método

Medições do Papero Licita, com o que elas não cobrem. O resumo está em [Resultados dos testes](https://beatrizalmeidaf.github.io/papero-licita/resultados/).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="imagens/benchmark-escuro.svg">
    <img src="imagens/benchmark-claro.svg" alt="Teste cego. Exigências encontradas: Papero Licita 91%, Qwen3-14B sozinho 70%, busca por palavra 76%. Acertos no que apontou: 96%, 80% e 73%. Alertas que procediam: 73% só com regras, 83% com revisão por IA." width="960">
  </picture>
</p>

O gabarito foi anotado por IA e **ainda precisa da revisão de um especialista**. Até lá, os números são provisórios. A [revisão está pronta para fazer](REVISAO.md): se você trabalha com habilitação, pode ajudar.

### Teste em massa: contratos e editais comparados com o PNCP

<!-- massa -->
O programa leu 1.007 documentos sorteados no PNCP em dezembro de 2026, 694 contratos e 313 editais, e comparamos cada dado com o cadastro do órgão. Datas contam com um dia de tolerância. Valores, com um centavo.

| Dado | Quando está escrito no arquivo | Em todos os documentos |
|---|:---:|:---:|
| Fornecedor do contrato | **99%** (650 de 653) | 94% (650 de 694) |
| Fim da vigência | **94%** (419 de 444) | 60% (419 de 693) |
| Valor do contrato | **93%** (581 de 622) | 84% (581 de 694) |
| Data da sessão | **87%** (155 de 178) | 75% (155 de 208) |
| Assinatura do contrato | **87%** (509 de 587) | 73% (509 de 694) |
| Início da vigência | **86%** (485 de 563) | 70% (485 de 694) |
| Valor estimado do edital | **86%** (176 de 205) | 58% (176 de 305) |

A segunda coluna conta só os casos em que o dado do PNCP aparece no arquivo, por busca automática. A terceira conta todos, inclusive o orçamento sigiloso, o prazo que corre da ordem de serviço e o arquivo que traz número diferente do cadastro.

Quando o prazo corre da publicação e a data dela não está no arquivo, o programa calcula pela data da assinatura e avisa na tela. Foram 45 contratos: o início ficou igual ao do PNCP em 24 e o fim em 28. A publicação vem depois da assinatura, então o fim calculado assim tende a cair antes do real, e não depois.

No valor estimado, a terceira coluna conta como erro também 8 editais em que a diferença é de arredondamento, 15 em que a soma da tabela de itens dá o valor que lemos, e não o do PNCP, e 7 em que o próprio edital diz que o orçamento é sigiloso.

**A tela avisa quando o dado é duvidoso?** Quando dois trechos se contradizem, o valor não tem o extenso que o confirme ou o prazo foi contado da assinatura, o programa pede para conferir aquele campo. A tabela separa os dados mostrados com e sem esse pedido, e quantos saíram iguais ao do PNCP em cada grupo. Diferença só de arredondamento conta como igual.

| Dado | Sem pedido de conferência | Com pedido de conferência |
|---|:---:|:---:|
| Valor do contrato | **94%** (474 de 503) | 79% (107 de 135) |
| Fim da vigência | **93%** (170 de 183) | 65% (249 de 385) |
| Data da sessão | **91%** (141 de 155) | 58% (14 de 24) |
| Valor estimado do edital | **90%** (172 de 191) | 64% (27 de 42) |
| Assinatura do contrato | **83%** (354 de 425) | 72% (155 de 214) |
| Início da vigência | **79%** (437 de 550) | 59% (48 de 81) |


<!-- fim massa -->
**Como foi feito.** O sorteio teve 4.000 documentos, em duas metades, e 2.860 puderam ser lidos. Com uma, corrigimos as regras. Da outra, que é a da tabela, só olhamos o placar, nunca os casos. Esse placar foi medido mais de uma vez, a cada versão das regras. Ficaram fora os que não baixaram e os escaneados sem texto. A tabela usa 1.007 dos 1.444 lidos dessa metade, tirados por sorteio e relidos com as regras de 31/12/2026.

**O que não prova.** O cadastro do PNCP também tem erro: igual ao PNCP não é o mesmo que certo. E o teste não mede a lista de documentos exigidos, que tem o teste próprio acima.

Para repetir: `python benchmark/massa.py rodar PASTA 4000` e `python benchmark/massa.py placar PASTA`. As contagens estão em [`resultado_massa.json`](../benchmark/resultado_massa.json).

### Tempo de leitura

O programa leu 496 licitações reais, de todos os estados, num núcleo de processador. Sem página escaneada, metade fica pronta em até 3 s. Com a leitura das escaneadas ligada, metade em até 5 s e 90% em até 42 s.

| Dispensa | Credenciamento | Pregão presencial | Pregão eletrônico | Concorrência presencial | Concorrência eletrônica |
|:---:|:---:|:---:|:---:|:---:|:---:|
| 1,4 s | 1,6 s | 2,3 s | 3,3 s | 4,6 s | 5,6 s |

### Com ou sem revisão por IA

| | Essencial | Com revisão por IA |
|---|---|---|
| Exigências encontradas · acerto | 91% · 96% | 91% · 96% |
| Alertas de divergência que procedem | 73% (16 de 22) | **83% (15 de 18)** |
| Para onde vai o texto do edital | nenhum serviço de fora | só os trechos dos alertas, para o modelo escolhido |
| Tempo por licitação | mediana de 3 a 5 s | mais 1 a 4 s por alerta, com modelo local |

A IA revisa só os alertas: o que ela recusa vai para o fim da lista, marcado. Na lista de documentos, as regras já ganham do modelo testado. Os números da IA são do Qwen3-14B, em poucos casos; no teste, ele rebaixou um alerta verdadeiro.

## Limites

- **Não diz se a empresa está habilitada** e não substitui a leitura do edital. Responde *exigido*, *não encontrado* ou *revisar*, e mostra onde conferir.
- **Não dá lances** e só procura licitações no PNCP.
- **Só conhece o que o órgão publicou no PNCP**, no período já carregado. Contrato que não está lá, você cadastra à mão. Quando o campo do PNCP e o texto do aditivo não batem, o aviso usa a data mais cedo e pede para conferir.
- **Os avisos não substituem** o controle de prazos da empresa, e o valor do reajuste é uma estimativa até você confirmar índice e data-base no contrato.
- **Leilão, concurso, diálogo competitivo, pré-qualificação e inexigibilidade** abrem e geram relatório, mas o erro neles não foi medido.

## Habilitação e alertas

Teste cego em 16 editais do PNCP de dezembro de 2026, de órgãos que não aparecem no material de ajuste. As regras foram congeladas por hash antes da leitura dos editais e rodaram uma vez. Intervalos de 95% por reamostragem de editais.

| O que | Resultado |
|---|---|
| Exigências de habilitação identificadas ("exigido" ou "revisar") | **238 de 251 (94,8%; 91–98)** |
| Idem, só com a resposta "exigido" | 229 de 251 (91,2%; 86–96) |
| "Exigido" que estava certo | **229 de 238 (96,2%; 94–98)** |
| Tipos de documento identificados por edital | 167 de 171 (97,7%; 96–99) |

Nas mesmas cláusulas, para comparar:

| Método | Recall | Precisão |
|---|---|---|
| Papero Licita, "exigido" | 91,2% | 96,2% |
| Versão anterior das regras, "exigido" | 90,0% | 87,9% |
| Busca por palavra-chave (o Ctrl+F) | 75,7% | 72,5% |
| LLM local sozinho (Qwen3-14B, sem raciocínio) | 69,7% | 80,3% |
| Papero Licita, "exigido" + "revisar" | 94,8% | 82,9% |
| Papero Licita + Qwen3-14B como segunda leitura | 96,0% | 76,5% |

O LLM recebeu as mesmas cláusulas, a lista de tipos e uma instrução sem exemplos. Parte do que ele perdeu é convenção do gabarito, que conta cada forma jurídica como "ato constitutivo"; sem esse tipo, ele vai a 78,8% de recall e 77,5% de precisão, e as regras ficam em 91,3% e 95,5%. Como segunda leitura, achou 3 exigências a mais e trouxe 25 itens errados para revisar. **Isto vale para um modelo aberto de 14 B; modelos comerciais maiores não foram testados** e devem ir melhor. Saída completa em [resultado_llm_qwen3-14b.txt](../benchmark/resultado_llm_qwen3-14b.txt).

### Outras modalidades

O teste acima é só de pregão eletrônico. Em dezembro de 2026 coletamos 118 contratações de novembro de outras modalidades e sorteamos 10 editais, dois de cada: concorrência eletrônica, concorrência presencial, pregão presencial, dispensa e credenciamento. As regras de habilitação foram as mesmas, sem ajuste.

| O que | Resultado |
|---|---|
| Exigências identificadas ("exigido" ou "revisar") | **175 de 186 (94,1%; 91–97)** |
| Idem, só "exigido" | 170 de 186 (91,4%) |
| "Exigido" que estava certo | **170 de 179 (95,0%; 92–98)** |
| Tipos de documento identificados por edital | 123 de 130 |
| Busca por palavra-chave: recall · precisão | 142 de 186 (76,3%) · 76,3% |

São dois editais por modalidade: serve para ver que não desaba, não para comparar modalidades. A janela anotada foi escolhida onde há lista de documentos, então este número não mede o edital em que o programa não acha a lista. **Inexigibilidade, leilão, concurso, diálogo competitivo e pré-qualificação não têm erro medido.** Abrimos 78 contratações dessas e de outras modalidades: diálogo competitivo e pré-qualificação geram lista de documentos; leilão e concurso pedem pouca habilitação; inexigibilidade quase sempre vem sem edital. A aba "Regras da disputa" foi feita para elas e **também não tem erro medido**.

A coleta mostrou uma falha que o teste não pegava: edital que começa com "Aviso de…", comum em dispensa, era tratado como mero aviso, e o relatório saía sem documentos. Corrigido, 14 contratações passaram a ter de 10 a 23 tipos cada. A correção é na classificação dos arquivos; o resultado do `cego4` não mudou.

**Sem lista de documentos: 16 de 483 contratações.** Eram 52 antes de o programa ler página escaneada, `.doc`, `.rar`, `.7z` e `.xls`. Com isso, 62 contratações ganharam tipos de documento e nenhuma perdeu. As 16 que restam são quase todas atas, revogações e pacotes publicados sem o edital.

### Alertas

**Alertas de contradição: a parte mais fraca. De um quarto a metade é ruído, conforme o mês.** Cada linha é um mês que as regras daquela versão nunca tinham visto:

| Mês | Processos | Alertas que procediam | Processos com divergência real |
|---|---|---|---|
| Outubro | 45 | 10 de 21 (48%) | – |
| Setembro | 55 | 18 de 30 (60%) | 14 |
| Agosto | 59 | 12 de 23 (52%) | 11 |
| Julho | 60 | 11 de 23 (48%) | 11 |
| Junho | 59 | 16 de 22 (73%) | – |
| **Maio** | 58 | **13 de 18 (72%)** | – |

Em maio, as regras anteriores davam 22 alertas nos mesmos 58 pregões, com os mesmos 13 que procediam (59%). Depois do teste, corrigimos mais quatro ruídos: hoje são 14 alertas nesses editais, com os mesmos 13 reais. Esse último número **não é cego**, porque as regras foram ajustadas olhando para eles.

**Em concorrência, cerca de 6 em cada 10 alertas procedem.** Em maio, em 22 concorrências, só 1 de 7 procedia. O programa não reconhecia editais e projetos básicos de obra, não achava o valor total em muitos deles e tomava prazos de etapa, garantia e consórcio pelo prazo do contrato. Corrigimos e testamos em lotes de 2026 que as regras daquela versão nunca tinham visto:

| Lote | Processos | Alertas que procediam |
|---|---|---|
| Abril, concorrência | 54 | 12 de 20 (60%) |
| Março, concorrência | 82 | 16 de 30 (53%) |
| Fevereiro, concorrência | 88 | 20 de 32 (62%) |
| **Janeiro, concorrência eletrônica, regras atuais** | 50 | **12 de 19 (63%)** |
| Abril, dispensa | 20 | 6 de 7 |

As regras mudaram entre um lote e outro. Depois do teste de fevereiro, mais correções deixaram 22 alertas naqueles editais, com os mesmos 20 reais; esse número **não é cego**. Com as mesmas regras, janeiro deu 63%: a melhora vista nos editais do ajuste não se repetiu nos novos. Dos 12 alertas reais de janeiro, 6 são a data da sessão diferente da que está no PNCP ou em outra versão do edital, o que pode ser só adiamento. O julgamento é de uma IA, sem revisão de especialista.

O programa passou a comparar também o **prazo de execução** da obra ou do serviço. O ruído que resta em obra vem de cotações de fornecedores juntadas aos anexos, de prazos de várias obras no mesmo edital e de prazos que contam de marcos diferentes. Trate o alerta como um ponto a olhar.

Nas outras modalidades há menos dados: 19 de 33 (58%) num lote antigo, e 3 de 3 em 19 pregões presenciais e credenciamentos de maio.

Dezembro, com 27 de 37, foi o primeiro mês medido. A variação entre meses é grande e as correções de regra não reduziram a proporção de ruído de forma consistente. Por isso o relatório agora tem dois níveis: **principal** (valor total, ou o mesmo número em unidades diferentes, como 30 dias e 30 dias úteis), com 6 de 10 em julho, e **a conferir** (outros prazos e datas), com 5 de 13. A amostra é pequena para afirmar que a diferença entre os níveis é real. Três dos 11 de julho são diferença de centavos ou arredondamento.

**Filtro por LLM (opcional).** O modelo diz, trecho por trecho, se ele afirma mesmo aquele fato; o código decide se ainda há divergência. O alerta recusado vai para o fim da lista, marcado, e nunca some. Com o Qwen3-14B:

| | Sem filtro | Com filtro | Divergências reais mantidas |
|---|---|---|---|
| Junho, às cegas | 16 de 22 (73%) | **15 de 18 (83%)** | 15 de 16 |
| Outubro, setembro, agosto e julho (usados no ajuste) | 51 de 75 (68%) | 49 de 60 (82%) | 49 de 51 |

São poucos casos: em junho o filtro tirou 3 dos 6 ruídos e perdeu 1 alerta real.

Em concorrência o ganho é menor. O mesmo modelo, com a mesma instrução, nos alertas já julgados sem ele:

| | Sem filtro | Com filtro | Divergências reais mantidas |
|---|---|---|---|
| Janeiro | 12 de 19 (63%) | **12 de 17 (71%)** | 12 de 12 |
| Fevereiro a abril | 48 de 82 (59%) | 46 de 66 (70%) | 46 de 48 |

Em janeiro ele tirou 2 dos 7 ruídos; no total, 18 de 41. Passam os que dizem mesmo o fato, mas de outra coisa: cotação de fornecedor, uma obra entre várias, valor usado só como base de multa. Os alertas de fevereiro a abril são os que as regras de cada época davam; parte desses ruídos as regras atuais já não dão.

**Dar mais contexto ao modelo não trouxe ganho claro.** Testamos mandar também o nome do arquivo, a página, a seção e o texto em volta. O pedido foi ajustado em fevereiro a abril e congelado antes de rodar em 100 concorrências novas, de novembro e dezembro de 2025:

| Concorrências novas, 33 alertas | Alertas que procediam | Divergências reais mantidas |
|---|---|---|
| Só com regras | 19 de 33 (58%) | – |
| **Filtro atual, só o trecho** | **19 de 26 (73%)** | **19 de 19** |
| Com contexto | 16 de 20 (80%) | 16 de 19 |
| Com contexto e motivo escrito | 16 de 21 (76%) | 16 de 19 |

Nos editais do ajuste o contexto ia de 70% para 85%. Nos novos, tira dois ou três ruídos a mais e perde três alertas reais, e com 33 alertas essa diferença pode ser acaso. Como perder uma divergência real custa mais do que ler um alarme falso, o produto continua com o filtro atual. O modelo com raciocínio foi interrompido na metade: era muito mais lento e perdia reais na mesma proporção.

Outros modelos abertos, nas mesmas perguntas (junho, 22 alertas; os quatro meses de ajuste, 75):

| Modelo | Junho: procedem | Junho: reais mantidos | Ajuste: procedem | Ajuste: reais mantidos |
|---|---|---|---|---|
| sem filtro | 16 de 22 (73%) | – | 51 de 75 (68%) | – |
| Qwen3-14B | 15 de 18 (83%) | 15 de 16 | 49 de 60 (82%) | 49 de 51 |
| Gemma-3-12B | 16 de 18 (89%) | 16 de 16 | 46 de 61 (75%) | 46 de 51 |
| Gemma-3-4B | 16 de 21 (76%) | 16 de 16 | 51 de 74 (69%) | 51 de 51 |
| Llama-3.1-8B | 13 de 15 (87%) | 13 de 16 | 39 de 53 (74%) | 39 de 51 |

A instrução foi ajustada com o Qwen nesses quatro meses, o que o favorece neles. Junho foi cego só para o Qwen, o primeiro a rodar. Com 22 alertas, a diferença entre Qwen e Gemma-3-12B em junho é de um alerta. Para medir outro modelo: `benchmark/llm_api.py`.

Com alterações inseridas em 28 editais reais de novembro (o gabarito é a própria alteração):

| O que | Resultado |
|---|---|
| Retificações detectadas | 334 de 335, nenhum alarme falso |
| Contradições detectadas | 86 de 94 (91,5%), nos 7 fatos testados |

### Página escaneada

219 páginas de 51 editais anotados viraram imagem com ruído, inclinação de 0,4° e JPEG 60. Tipos de documento por edital, só "exigido":

| | Encontrados | Certos |
|---|---|---|
| Texto digital | 502 de 523 (96,0%) | 502 de 531 (94,5%) |
| Imagem com OCR | **491 de 523 (93,9%)** | **491 de 517 (95,0%)** |

A confiança mínima do OCR para responder "exigido" (80 de 100) foi escolhida nestes mesmos editais, então o número é um pouco otimista. Abaixo dela, o trecho sai como "revisar". Digitalização real pode ser pior que a simulada.

Em 71 editais, de 272 valores e datas lidos no texto digital, 6 se perderam na versão em imagem; não vimos dígito trocado. Mesmo assim, alerta que depende de valor lido de imagem vai sempre para "a conferir".

Na retificação, se uma das versões é escaneada, o programa compara só valores, datas e tipos de documento. Comparar o texto inteiro dava cerca de 63 mudanças falsas por edital; assim, 30 de 37 não tiveram nenhuma e as outras tiveram 1 ou 2.

**Latência**, do arquivo ao relatório, um núcleo de CPU por contratação e 40 em paralelo na mesma máquina, em 492 contratações (48.058 páginas):

| | Tempo |
|---|---|
| Mediana | **3,1 s** |
| 90% terminam em até | 8,1 s |
| 95% terminam em até | 13,3 s |
| Pior caso | 68 s |
| Por página | 49 ms |

| Modalidade | Mediana |
|---|---|
| Dispensa | 1,4 s |
| Credenciamento | 1,6 s |
| Pregão presencial | 2,3 s |
| Pregão eletrônico | 3,3 s |
| Concorrência presencial | 4,6 s |
| Concorrência eletrônica | 5,6 s |

Ficaram fora da tabela quatro pacotes gigantes, de 664 a 3.371 páginas: 48 a 80 s com quatro processos. O tempo não inclui baixar os arquivos do PNCP. As tabelas são sem OCR.

Com OCR, cada página escaneada soma cerca de 1,1 s de processador. Na coleção inteira, um núcleo por contratação e 64 em paralelo: mediana de 4,5 s, 75% em até 10 s, 90% em até 42 s e 95% em até 88 s.

**Ressalvas**

- A anotação e o julgamento dos alertas foram feitos por IA e **ainda não foram revisados por alguém da área**. Os números são provisórios até lá.
- A anotação cobre uma janela de 60 cláusulas por edital, não o documento inteiro. Uma das 16 janelas caiu em trecho de contrato e conta só para a precisão.
- O recall melhorou pouco em relação à versão anterior e os intervalos se sobrepõem. O ganho claro foi na precisão.
- O teste cego anterior (26 editais, 92,0% de recall e 84,9% de precisão) virou material de ajuste. As saídas estão em `benchmark/`.
- "Procede" quer dizer que os documentos trazem mesmo valores diferentes. Pode haver explicação, como adiamento ou arredondamento.
- Nenhum produto comercial foi testado. O [comparativo do site](https://beatrizalmeidaf.github.io/papero-licita/comparativo/) usa só o que cada um anuncia na própria página. Na habilitação, a comparação com LLM cobre um só modelo aberto, com uma só instrução.
- Sem medição formal: alertas de anexo não encontrado e de campo em branco.
- Omissões conhecidas: frase partida em duas pelo PDF, autorização de agência reguladora com nome próprio, "não possui sanções vigentes".
- Falsos "exigido" conhecidos: documento citado dentro da regra de outro (balanço no patrimônio líquido, Receita Federal na escrituração digital).

## Painel de contratos

**Não há taxa de erro medida.** O que existe são conferências feitas durante o desenvolvimento, por IA, nos mesmos contratos usados para corrigir as regras:

- 44 contratos assinados: índice, data-base, garantia e pagamento comparados com o trecho citado. Os erros achados foram corrigidos.
- Aditivos de 110 contratos: três pediram conferência de data, e nos três o PNCP trazia mesmo informação que não fecha.
- Uma empresa com 53 contratos: aditivos conferidos em 18 s; oito editais baixados e lidos em 45 s. Medido uma vez, em 28/12/2026; depende do PNCP.

Como as datas são tratadas:

1. A vigência vem do contrato e dos aditivos que dizem prorrogar. Aditivo com data maior que não diz isso vira "conferir".
2. Se duas fontes discordam, o aviso usa a data mais cedo.
3. Aditivo sem data, assinado perto do fim, deixa o contrato como "confira se foi prorrogado", e não como encerrado.
4. A data do reajuste é um lembrete do aniversário do contrato. O programa faz a conta quando você pede, e não diz que há direito.
5. A data que a pessoa informa vale mais que a do PNCP.

**Reajuste.** A conta usa V × (I − I₀) / I₀, com I₀ no mês da data-base. Conferida com os acumulados anuais de 2020 a 2023 dos índices: a diferença chega a 0,01 ponto. Também comparada com o número-índice do IBGE (IPCA e INPC) em 95 janelas de doze meses desde 2018: no máximo 0,0004 ponto. Nos IGPs e no INCC-DI, contra as séries do Ipea, até 0,03 ponto, e até 0,11 no IGP-DI de novembro de 2025, porque o Banco Central publica a variação mensal com duas casas. O contrato pode usar outro mês. A repactuação é uma prévia: aplica o aumento da convenção à parte de mão de obra e o índice ao resto. O órgão analisa a planilha de custos, item a item.

**Leitura da convenção e da planilha.** Conferida em 14 convenções do Mediador e 9 planilhas de custos achadas na internet, as mesmas usadas para escrever as regras. Por isso não é uma taxa de acerto: falta medir em arquivos novos. Nas convenções, o registro e o início da vigência saíram em todas, e o aumento apareceu em todas, em quatro delas como mais de um percentual para a pessoa escolher. Em duas cópias da mesma convenção o percentual é só parte do aumento, e a tela avisa. Das planilhas, seis trazem o quadro da IN 5/2017 e foram lidas; nas outras três, de formato antigo ou só em texto, ele diz que não localizou. A parte da mão de obra é a média simples dos postos, só com colunas em que os módulos somam o subtotal. O Mediador bloqueia programas, então a pessoa baixa o PDF lá.

**Quanto o reajuste rende.** Ele só alcança o que for executado depois do aniversário: por isso a conta mostra o valor por mês, o que já atrasou e o que falta até o fim do contrato, e não o percentual sobre o contrato inteiro. Divide a diferença por igual nos meses que o valor cobre e conta os meses inteiros desde o aniversário, até hoje ou até o fim do contrato. O número exato sai das medições pagas com o preço antigo. Com mais de um aniversário, a conta separa um período para cada um, com o índice do ano, o acumulado e o atrasado; o painel soma só o último, que é o menos sujeito a discussão. Se houve prorrogação publicada depois do aniversário, a tela avisa e pede para conferir a ressalva: sem ela, o órgão pode alegar preclusão. Reequilíbrio publicado não é contado como reajuste, embora o PNCP marque os dois no mesmo campo: o contrato aparece, sem estimativa, para alguém conferir.

**Os meses que o valor cobre.** Até 29/12/2026 a conta dividia o valor pelo prazo inteiro do contrato. Quando o contrato é prorrogado, o PNCP costuma trocar o fim da vigência sem somar o valor, e o reajuste por mês saía de duas a quatro vezes menor que o devido. Agora o programa compara o valor por mês do termo que prorroga com o do primeiro período e usa só os meses que o valor cobre. Em 2.224 contratos com aditivos lidos, 48 ficam em dúvida: neles vale o prazo inteiro, que nunca infla a conta, e a tela pede para conferir os meses.

**Contas refeitas por outro caminho.** `benchmark/confere_calculos.py` refaz com frações exatas e datas ao acaso as contas de reajuste, atrasado, períodos, nota em atraso, preço mínimo, sobra do lance, inexequível, limite de aditivo e prazo para impugnar. Em cerca de 56.500 contas, nenhuma diferença. Isso prova a aritmética, não que o dado de entrada esteja certo.

**O fornecedor continuou.** O Raio-X do órgão liga cada serviço que acabou ao contrato seguinte de objeto parecido, no mesmo órgão, até quatro meses depois. Numa amostra de 40 pares, 36 eram mesmo a continuação, em julgamento feito por IA. No país foram 8.816 pares, e em 64% o fornecedor era o mesmo. Prorrogação por aditivo não entra, e o que o órgão não publicou não aparece.

**Consulta por CNPJ na página inicial.** Os contratos do CNPJ vêm da busca pública do PNCP, de qualquer data; os de outras filiais, do índice. As licitações parecidas saem da semelhança entre objetos, sem revisão humana: esse acerto ainda não foi medido. A projeção dos próximos reajustes repete o IPCA dos últimos 12 meses e não é valor devido. O valor do reajuste a pedir é estimativa: usa o IPCA desde a assinatura, ou desde o último reajuste publicado, até o último aniversário, e o valor do contrato dividido por igual nos meses. O índice e a data-base certos estão no contrato, e parte dos reajustes não é publicada no PNCP. Serviço que parece ter mão de obra dedicada fica sem valor, porque costuma ser repactuação; essa separação é por palavras do objeto e o erro dela não foi medido. A conta da demonstração, em JavaScript, deu igual à do servidor em 27.000 comparações, e em outras 3.000 da conta do reajuste nos sete índices, com os períodos: isso prova que as duas concordam, não que a estimativa acerta.

**Data-base.** A lei conta o ano da data do orçamento estimado (Lei 14.133/2021, art. 25, § 7º, e art. 92, § 3º), e o PNCP só traz a da assinatura. O programa procura a data no contrato e, se não achar, no edital publicado. Em 144 editais, achou a data em 29; lemos os 29 trechos e todos dizem a data que ele mostrou. Quantos editais traziam a data e escaparam não foi contado. Em cerca de 30 contratos de serviço sorteados, o edital trazia a data em 3. Quando ela não aparece, a conta usa a assinatura e diz isso: o direito pode ter começado antes. Sem índice no contrato, a conta usa o IPCA e pede a confirmação.

**Contrato enviado em PDF.** Comparamos a leitura com o cadastro do PNCP. O cadastro também erra, então igual ao PNCP não é o mesmo que certo. Este é o teste cego: 215 contratos sorteados que o programa nunca tinha visto, com as regras congeladas.

| Campo | Igual ao PNCP | Diferente | Não achado |
|---|---|---|---|
| Valor total | 184 (86%) | 18 | 13 |
| Fim da vigência | 91 (42%) | 59, sendo 27 por um dia | 65 |

O fim da vigência falta com frequência porque muitos contratos contam o prazo da publicação ou da ordem de serviço, data que não está no arquivo. Por isso a tela procura o contrato enviado no PNCP: achou o registro em 169 dos 215, e em outros 5 achou outro registro (4 são o mesmo contrato publicado em duplicidade; 1 tem o mesmo número e valor diferente). Com isso, preenche 43 dos 65 fins de vigência que faltavam. O que vem do PNCP aparece identificado, e o que difere aparece lado a lado, para a pessoa escolher.

Na amostra usada para corrigir as regras, de 312 contratos, o valor sai igual em 283 e o fim da vigência em 163. A pessoa confere cada campo, com a página ao lado, antes de salvar.

**Balanço.** Em 105 editais que não serviram para escrever as regras, o programa achou exigência de índice, patrimônio ou capital em 49. A leitura foi revista à mão, sem anotação independente, então a parte que escapa não foi medida. A conta diz se o número alcança o que o trecho pede. Não confere registro, assinatura nem prazo do balanço.

**Vale disputar?** O sinal junta o que o edital pede, os atestados e as certidões cadastradas. Compara também o balanço, quando cadastrado. Herda os erros dessas leituras e não foi medido em separado.

**Prazo para perguntar ao órgão.** Três dias úteis antes da sessão (Lei 14.133, art. 164), contando feriados nacionais e pontos facultativos comuns. Feriado local não entra na conta.

**Radar.** É busca por palavra no objeto do contrato: traz ruído e perde objeto mal descrito. Antes de mostrar como conferido, o programa consulta os aditivos. Não mede a chance de sair licitação.

**Atestados, o que o edital exige.** Em 50 editais que as regras não tinham visto, 16 das 20 quantidades, percentuais e tempos apontados estavam certos, e 16 das 18 exigências existentes foram achadas. São poucos casos, com leitura feita por IA. Os erros vistos ali foram corrigidos depois, então esses 50 já não servem de teste.

**Atestados, a leitura do PDF.** Só foi testada com atestados inventados, digitais e escaneados. **Nenhum atestado real foi lido até agora.** Por isso nada entra sem a pessoa confirmar cada campo.

**Atestados, a comparação.** É por palavras do objeto e por número com a mesma unidade. Não sabe se o serviço é equivalente: metro quadrado de asfalto soma num pedido de bloco. O programa mostra a conta e não diz que o atestado serve.

**Plano anual do órgão.** Em 24 contratos de limpeza e vigilância, 5 tinham a compra no plano, 5 tinham plano sem ela, 13 órgãos não publicaram plano no PNCP e 1 tinha unidades demais para procurar. Estar no plano não garante licitação.

**Preços praticados.** São os preços homologados no PNCP, das 36 compras mais recentes com as palavras buscadas. O preço típico só aparece com três compras ou mais na mesma unidade e quando os itens são parecidos. O erro da busca não foi medido.

Limites: só entra o que o órgão publicou, no período carregado e com CNPJ. Aditivo publicado com atraso aparece com atraso.

## Licitações abertas

A lista vem inteira do PNCP, modalidade por modalidade, e uma volta só vale quando lê pelo menos 98% do que o portal diz ter. Em 28/12/2026, somando as dez modalidades, o PNCP anunciava 24.055 licitações com proposta aberta e a leitura trouxe 24.053. Ela levou cerca de 50 minutos, porque o portal limita os pedidos.

A busca procura a palavra no objeto e nos itens. Olhei 12 resultados sorteados de cada busca, só pelo objeto, entre pregões, antes de ler as outras modalidades. **Quem julgou foi uma IA, a amostra é pequena** e o número só dá uma ideia:

| Busca | Achadas | Do ramo, na amostra |
|---|---|---|
| limpeza predial | 28 | 11 de 12 |
| vigilância | 84 | 5 de 12 |
| transporte | 610 | 5 de 12 |

Frase acerta mais que palavra solta. “Vigilância” traz compras da vigilância epidemiológica; “transporte” traz a secretaria de transportes. O filtro **Mais prováveis** fica com as que têm a palavra no começo do objeto ou em um item: em “vigilância”, 10 de 11 sorteadas eram do ramo. As outras continuam na lista, porque entre elas também há alguma que interessa.

Não medi quantas licitações do ramo a busca deixa de achar. Ela não acha sinônimo: “transportadora” não encontra “transporte”, e por isso a tela sugere a troca.

## Como o erro é contido

1. **Página insegura não vira resposta.** Se a conferência do papero acusa perda de texto, digitalização ou ordem duvidosa, a página é listada e o que vier dela sai como "revisar". A exceção é o parágrafo que o OCR leu com confiança: pode sair como "exigido", com o aviso de que veio de imagem. Arquivo que não abre também é listado.
2. **Citação conferida por código.** Trecho que não existe na cláusula indicada é rejeitado, venha da regra ou do LLM.
3. **Cobertura.** Toda cláusula com "deverá", "sob pena de" etc. recebe um destino; as sem destino são impressas.
4. **Conferência independente.** Valor e data de sessão são comparados com o PNCP.
5. **O LLM não apaga nada.** O que ele acrescenta entra como "revisar", e o alerta que ele recusa vai para o fim da lista, marcado.

Página de planta de engenharia (muitos objetos de desenho e pouco texto) tem só o texto corrido lido e sai como insegura; antes, uma delas travava a leitura por mais de 10 minutos. Seis pacotes de obra ainda travavam, por plantas com centenas de milhares de traços ou milhares de rótulos. Na página com mais de 20 mil traços, eles agora são ignorados e o texto continua sendo lido; os seis pacotes levam de 9 a 97 s.

Limites conhecidos: três assinaturas impressas umas sobre as outras (um termo de referência do TJGO) fazem o papero marcar a página como insegura com o texto íntegro. A ordem das versões é a do PNCP, a não ser que a data ou a palavra "retificado" no nome do arquivo diga o contrário; confira qual é a mais nova.

## Benchmark

```bash
python benchmark/coletar.py dados/pncp --de 20261101 --ate 20261130 --n 60
python benchmark/coletar.py dados/pncp_dez --de 20261201 --ate 20261220 --n 60
python benchmark/preparar.py dados/pncp CACHE && python benchmark/preparar.py dados/pncp_dez CACHE_DEZ
python benchmark/avaliar.py CACHE_DEZ cego          # os lotes de dezembro; só o cego4 é cego para as regras atuais
python benchmark/coletar.py dados/m8 --de 20261101 --ate 20261130 --n 30 --modalidade 8   # dispensa
python benchmark/avaliar.py CACHE_MOD modalidades   # o lote das outras modalidades
python benchmark/avaliar.py CACHE_DEZ comparar      # contra busca por palavra e LLM
python benchmark/filtro_alertas.py medir ENTRADA RESPOSTAS ROTULOS   # filtro dos alertas
python benchmark/avaliar.py CACHE retificacao       # ou contradicao
python benchmark/ocr_latencia.py ocr CACHE dados/pncp dados/pncp_dez   # e as outras pastas
python benchmark/ocr_latencia.py latencia dados/pncp
python benchmark/confere_calculos.py 6000            # refaz as contas de dinheiro e prazo
```

- `divisao.json`: os lotes. `cego4` é o teste; os outros já serviram para ajuste.
- `anotacao_habilitacao.json`: exigências anotadas em 67 editais.
- `julgamento_alertas_*.json`: quais alertas procedem.
- `regras_congeladas.sha256`: o código medido. Mexeu nas regras, o número deixa de valer e pede editais novos. O `modelo_llm.py` mudou depois disso só na chamada HTTP (repete sem `temperature` quando o modelo a recusa); as regras e as perguntas são as mesmas. Com a leitura de escaneados mudaram também `pacote.py`, `modelo.py`, `ocr.py` e `retificacao.py`; `habilitacao.py` é o mesmo do teste cego. O `fatos.py` mudou em 29/12/2026, para reduzir alarmes falsos, e foi medido de novo em maio. Em 30/12/2026 mudou outra vez, com o `pacote.py`, por causa das concorrências: habilitação, retificações, contradições e modalidades deram o mesmo resultado, e os alertas foram medidos em editais de janeiro. O pregão eletrônico não foi medido de novo com essa versão. A versão anterior repetiu todos os números das duas primeiras tabelas, das retificações e das contradições.

A coleta depende do que o PNCP servir no dia. Para repetir os números, guarde os PDFs.

O artigo da UFG no PROPOR 2026 (Campos, de Medeiros e de Araújo) trata das tabelas de itens. Este trata da habilitação, que ele não cobre. O [bidCorpus](https://huggingface.co/datasets/tcepi/bidCorpus) (TCE-PI) já rotula seções de habilitação, mas com outra tarefa: sete sinais de cláusula restritiva por seção. Aqui o rótulo é o documento exigido em cada cláusula.
