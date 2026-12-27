<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="src/papero_licita/web/telas/logo-escuro.svg">
    <img src="src/papero_licita/web/telas/logo-claro.svg" alt="Papero Licita" width="440">
  </picture>
</p>

<h3 align="center">Ache o que pode tirar sua empresa da licitação, com a página onde está escrito.</h3>

<p align="center">
  Envie o pacote da licitação ou cole o endereço do PNCP. Em segundos você recebe a lista de documentos,<br>
  o que mudou na retificação e os valores que não batem. Tudo com arquivo, página, item e trecho.
</p>

<p align="center">
  <a href="https://beatrizalmeidaf.github.io/papero-licita/exemplos/"><b>▶ Ver 7 licitações analisadas</b></a>
  &nbsp;·&nbsp;
  <a href="https://beatrizalmeidaf.github.io/papero-licita/comparativo/"><b>Comparativo</b></a>
  &nbsp;·&nbsp;
  <a href="#versões"><b>Versões</b></a>
  &nbsp;·&nbsp;
  <a href="#como-usar"><b>Como usar</b></a>
  &nbsp;·&nbsp;
  <a href="docs/RESULTADOS.md"><b>Resultados completos</b></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/imagens/benchmark-escuro.svg">
    <img src="docs/imagens/benchmark-claro.svg" alt="Teste cego. Exigências encontradas: Papero Licita 91%, Qwen3-14B sozinho 70%, busca por palavra 76%. Acertos no que apontou: 96%, 80% e 73%. Alertas que procediam: 73% só com regras, 83% com revisão por IA." width="960">
  </picture>
</p>

## O que você recebe

| | |
|---|---|
| **Documentos exigidos** | O que a empresa precisa apresentar: jurídico, fiscal, econômico, técnico e declarações. Você marca o que já tem e vê o que falta. |
| **Regras da disputa** | Quem pode participar, visita, garantia, prazos de recurso, pagamento e multas. |
| **O que mudou** | Saiu retificação? Prazo, data, valor e exigência que entrou, saiu ou mudou, lado a lado. |
| **Valores que não batem** | Valor total, sessão, prazos e vigência comparados entre edital, anexos, minuta e PNCP. |
| **Ler no original** | Páginas lidas de imagem ou duvidosas, anexos que faltam e campos em branco. Nada some sem aviso. |
| **Para baixar** | Relatório em PDF, com o trecho embaixo de cada documento e caixas que dá para marcar. O próprio edital, com os trechos destacados. Planilha. |

<p align="center">
  <a href="https://beatrizalmeidaf.github.io/papero-licita/a/exemplo-2/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/imagens/tela-escuro.png">
      <img src="docs/imagens/tela-claro.png" alt="Aba O que mudou: a republicação do edital retirou a exigência de dois anos de experiência no atestado, com o trecho destacado na página original" width="900">
    </picture>
  </a>
  <br>
  <sub>Edital real: a republicação retirou os dois anos de experiência exigidos no atestado e passou a sessão de 12/06 para 15/07.</sub>
</p>

O Papero Licita **não diz se a empresa está habilitada** e não substitui a leitura do edital. Ele responde *exigido*, *não encontrado* ou *revisar* e mostra onde conferir.

## O que ele tem de diferente

Listar os documentos com a página, outras ferramentas também fazem. Em cinco delas, consultadas em 27/12/2026, não encontramos:

- **Comparação entre as versões do edital.** Na retificação, você lê só o que mudou.
- **Erro medido e publicado** da análise de edital, com o método e as falhas conhecidas.

O cruzamento entre edital, anexos e contrato também é raro: na [concorrência do exemplo](https://beatrizalmeidaf.github.io/papero-licita/a/exemplo/), o valor estimado é R$ 28.116.397,65 na página 2 e R$ 28.489.261,25 na página 18.

O que ele **não** faz: procurar licitações e dar lances. A tabela completa, com as fontes, está no [comparativo](https://beatrizalmeidaf.github.io/papero-licita/comparativo/). Não testamos os outros produtos; a comparação é do que cada um anuncia.

## Onde foi testado

Leu 496 licitações reais, de todos os estados. Sem página escaneada, metade fica pronta em até 3 s, num núcleo de processador. Com a leitura das escaneadas ligada, metade fica pronta em até 5 s e 90% em até 42 s.

| Modalidade | Tempo mediano |
|---|---|
| Dispensa | 1,4 s |
| Credenciamento | 1,6 s |
| Pregão presencial | 2,3 s |
| Pregão eletrônico | 3,3 s |
| Concorrência presencial · eletrônica | 4,6 s · 5,6 s |

No teste cego fora do pregão eletrônico (10 editais), encontrou 170 de 186 exigências (91%), com 95% de acerto.

**Página escaneada.** Transformamos 219 páginas de 51 editais em digitalizações ruins. O programa achou 94% dos documentos exigidos, contra 96% no texto digital, com o mesmo acerto (95%). Valor ou prazo lido de imagem vem marcado para conferir.

**Leilão, concurso, diálogo competitivo, pré-qualificação e inexigibilidade** abrem e geram relatório, mas o erro neles **não foi medido**. Leilão e concurso quase não pedem habilitação: ali o que mais serve são as regras da disputa. Inexigibilidade costuma ser publicada sem edital.

## Versões

| | Essencial | Com revisão por IA |
|---|---|---|
| Documentos exigidos, retificações, divergências e fonte destacada | ✓ | ✓ |
| Exigências encontradas · acerto | 91% · 96% | 91% · 96% |
| Alertas de divergência que procedem | 73% (16 de 22) | **83% (15 de 18)** |
| Alerta que a IA recusa | – | vai para o fim da lista, marcado |
| Para onde vai o texto do edital | nenhum serviço de fora | só os trechos dos alertas, para o modelo escolhido |
| Tempo por licitação | mediana de 3 a 5 s | mais 1 a 4 s por alerta, com modelo local |

A IA melhora os **alertas**, e só eles. Na lista de documentos as regras já ganham do modelo testado, e usá-lo como segunda leitura achou 3 exigências a mais em 251, com 25 itens errados. Os números da IA são do Qwen3-14B, em poucos casos; no teste, ele rebaixou um alerta verdadeiro.

## Por que confiar

- **Teste cego.** Regras congeladas antes de abrir os editais e rodadas uma vez, em 16 pregões de órgãos novos e, depois, em 10 editais de outras modalidades.
- **Erros publicados.** De 437 exigências, 24 passaram em branco. Intervalos, ressalvas e falhas conhecidas estão em [Resultados](docs/RESULTADOS.md).
- **Citação conferida.** Trecho que não existe na página indicada é recusado pelo código, venha da regra ou da IA.

O gabarito foi anotado por IA e **ainda precisa da revisão de um especialista**. Até lá, os números são provisórios.

## Como usar

```bash
pip install "papero-extract @ git+https://github.com/beatrizalmeidaf/papero-pdf-text-extractor@licitacao"
git clone https://github.com/beatrizalmeidaf/papero-licita && cd papero-licita
pip install -e ".[web]"

papero-licita interface                              # no navegador, só neste computador
papero-licita auditar PASTA_OU_ZIP -o relatorio.pdf  # no terminal; também .md e .json
papero-licita auditar PASTA --llm URL --modelo NOME   # com revisão por IA
```

Lê PDF, Word, Excel, LibreOffice e RTF, soltos ou em ZIP, RAR ou 7Z. RAR e 7Z pedem a biblioteca `libarchive` no sistema. Para ler página escaneada, instale com `.[web,ocr]` e o português do Tesseract (`tesseract-ocr-por`), e use `--ocr` no terminal. No site e no Docker já vem ligado. Exemplo de saída: [relatorio_exemplo.md](exemplos/relatorio_exemplo.md).

Para abrir o site com conta, teste grátis e cobrança, siga [Como lançar](docs/COMO-LANCAR.md).

## Licença

Uso livre para estudo, pesquisa e outros fins não comerciais ([PolyForm Noncommercial 1.0.0](LICENSE.md)). **Para uso comercial**, abra uma [issue](https://github.com/beatrizalmeidaf/papero-licita/issues) e combine a licença.

Feito sobre o [papero](https://github.com/beatrizalmeidaf/papero-pdf-text-extractor), que lê a estrutura dos PDFs.
