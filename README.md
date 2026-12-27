# papero-licita

Lê o pacote completo de uma licitação (edital, termo de referência, minutas, planilhas, retificações) e diz **onde olhar**: exigências de habilitação, contradições, o que mudou entre versões e o que não foi lido com segurança. Todo apontamento cita arquivo, página, item e trecho literal.

Não diz se a empresa está apta. As respostas são três: **exigido**, **não encontrado** e **revisar**.

```bash
pip install "papero-extract @ git+https://github.com/beatrizalmeidaf/papero-pdf-text-extractor@licitacao"
pip install -e .
papero-licita auditar PASTA_OU_ZIP_OU_PDF -o relatorio.md     # ou .json
papero-licita auditar PASTA --ocr            # pip install -e ".[ocr]" e por.traineddata em TESSDATA_PREFIX
papero-licita auditar PASTA --llm http://localhost:8000/v1 --modelo NOME    # filtra os alertas
papero-licita interface                      # abre no navegador, só neste computador
```

**Interface.** Arraste o ZIP ou cole o endereço da contratação no PNCP. Ela mostra data, valor e prazos, a lista de documentos para ir marcando, o que mudou entre versões e a página original ao lado, com o trecho destacado. Exporta planilha e relatório. Precisa de `pip install -e ".[web]"`; os arquivos ficam numa pasta temporária, apagada ao fechar.

**Site.** `papero-licita servidor` é a mesma tela com conta (código por e-mail, sem senha), teste grátis, planos e cobrança por link do Stripe. Como colocar no ar: [implantacao/LEIA.md](implantacao/LEIA.md).

Precisa da versão do `papero-extract` com as correções de carimbo lateral, papel timbrado e células coladas (branch `licitacao`). Exemplo de saída: [exemplos/relatorio_exemplo.md](exemplos/relatorio_exemplo.md).

Não usa LLM nem GPU: são regras em Python, na CPU. O LLM é opcional: filtra os alertas de contradição e, com `--segunda-leitura`, procura exigências omitidas.

## Resultados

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
| Este projeto, "exigido" | 91,2% | 96,2% |
| Versão anterior das regras, "exigido" | 90,0% | 87,9% |
| Busca por palavra-chave (o Ctrl+F) | 75,7% | 72,5% |
| LLM local sozinho (Qwen3-14B, sem raciocínio) | 69,7% | 80,3% |
| Este projeto, "exigido" + "revisar" | 94,8% | 82,9% |
| Este projeto + Qwen3-14B como segunda leitura | 96,0% | 76,5% |

O LLM recebeu as mesmas cláusulas, a lista de tipos e uma instrução sem exemplos. Parte do que ele perdeu é convenção do gabarito, que conta cada forma jurídica como "ato constitutivo"; sem esse tipo, ele vai a 78,8% de recall e 77,5% de precisão, e as regras ficam em 91,3% e 95,5%. Como segunda leitura, achou 3 exigências a mais e trouxe 25 itens errados para revisar. **Isto vale para um modelo aberto de 14 B; modelos comerciais maiores não foram testados** e devem ir melhor. Saída completa em `benchmark/resultado_llm_qwen3-14b.txt`.

**Alertas de contradição: a parte mais fraca. De um quarto a metade é ruído, conforme o mês.** Cada linha é um mês que as regras daquela versão nunca tinham visto:

| Mês | Processos | Alertas que procediam | Processos com divergência real |
|---|---|---|---|
| Outubro | 45 | 10 de 21 (48%) | – |
| Setembro | 55 | 18 de 30 (60%) | 14 |
| Agosto | 59 | 12 de 23 (52%) | 11 |
| Julho | 60 | 11 de 23 (48%) | 11 |
| **Junho (versão atual)** | 59 | **16 de 22 (73%)** | – |

Dezembro, com 27 de 37, foi o primeiro mês medido. A variação entre meses é grande e as correções de regra não reduziram a proporção de ruído de forma consistente. Por isso o relatório agora tem dois níveis: **principal** (valor total, ou o mesmo número em unidades diferentes, como 30 dias e 30 dias úteis), com 6 de 10 em julho, e **a conferir** (outros prazos e datas), com 5 de 13. A amostra é pequena para afirmar que a diferença entre os níveis é real. Três dos 11 de julho são diferença de centavos ou arredondamento.

**Filtro por LLM (opcional).** O modelo diz, trecho por trecho, se ele afirma mesmo aquele fato; o código decide se ainda há divergência. O alerta recusado vai para o fim da lista, marcado, e nunca some. Com o Qwen3-14B:

| | Sem filtro | Com filtro | Divergências reais mantidas |
|---|---|---|---|
| Junho, às cegas | 16 de 22 (73%) | **15 de 18 (83%)** | 15 de 16 |
| Outubro, setembro, agosto e julho (usados no ajuste) | 51 de 75 (68%) | 49 de 60 (82%) | 49 de 51 |

São poucos casos: em junho o filtro tirou 3 dos 6 ruídos e perdeu 1 alerta real.

Com alterações inseridas em 28 editais reais de novembro (o gabarito é a própria alteração):

| O que | Resultado |
|---|---|
| Retificações detectadas | 334 de 335, nenhum alarme falso |
| Contradições detectadas | 86 de 94 (91,5%), nos 7 fatos testados |

Leitura de página digitalizada (52 páginas de novembro convertidas em imagem com ruído, inclinação de 0,4° e JPEG 60): 99,5% das palavras e 109 de 109 tipos de documento, sempre como "revisar". Digitalização real costuma ser pior.

**Latência**, um núcleo de CPU por processo, do arquivo ao relatório: mediana de 3 s, p95 de 14 a 16 s e pior caso de 31 s, em 99 processos (9.275 páginas). São 42 a 50 ms por página, 93% disso na leitura do PDF. Com OCR, mais 1,2 s por página digitalizada.

**Ressalvas**

- A anotação e o julgamento dos alertas foram feitos por IA e **ainda não foram revisados por alguém da área**. Os números são provisórios até lá.
- A anotação cobre uma janela de 60 cláusulas por edital, não o documento inteiro. Uma das 16 janelas caiu em trecho de contrato e conta só para a precisão.
- O recall melhorou pouco em relação à versão anterior e os intervalos se sobrepõem. O ganho claro foi na precisão.
- O teste cego anterior (26 editais, 92,0% de recall e 84,9% de precisão) virou material de ajuste. As saídas estão em `benchmark/`.
- "Procede" quer dizer que os documentos trazem mesmo valores diferentes. Pode haver explicação, como adiamento ou arredondamento.
- Não há comparação com produto comercial. A comparação com LLM cobre um só modelo aberto, com uma só instrução.
- Sem medição formal: alertas de anexo não encontrado e de campo em branco.
- Omissões conhecidas: frase partida em duas pelo PDF, autorização de agência reguladora com nome próprio, "não possui sanções vigentes".
- Falsos "exigido" conhecidos: documento citado dentro da regra de outro (balanço no patrimônio líquido, Receita Federal na escrituração digital).

## Como o erro é contido

1. **Página insegura não vira resposta.** Se a conferência do papero acusa perda de texto, digitalização sem OCR ou ordem duvidosa, a página é listada e o que vier dela sai como "revisar". Arquivo que não abre também é listado.
2. **Citação conferida por código.** Trecho que não existe na cláusula indicada é rejeitado, venha da regra ou do LLM.
3. **Cobertura.** Toda cláusula com "deverá", "sob pena de" etc. recebe um destino; as sem destino são impressas.
4. **Conferência independente.** Valor e data de sessão são comparados com o PNCP.
5. **O LLM não apaga nada.** O que ele acrescenta entra como "revisar", e o alerta que ele recusa vai para o fim da lista, marcado.

Página de planta de engenharia (mais de 30 mil objetos) tem só o texto corrido lido e sai como insegura; antes, uma delas travava a leitura por mais de 10 minutos.

Limites conhecidos: três assinaturas impressas umas sobre as outras (um termo de referência do TJGO) fazem o papero marcar a página como insegura com o texto íntegro. `.rar` não é lido. A ordem das versões é a do PNCP, a não ser que a data ou a palavra "retificado" no nome do arquivo diga o contrário; confira qual é a mais nova.

## Benchmark

```bash
python benchmark/coletar.py dados/pncp --de 20261101 --ate 20261130 --n 60
python benchmark/coletar.py dados/pncp_dez --de 20261201 --ate 20261220 --n 60
python benchmark/preparar.py dados/pncp CACHE && python benchmark/preparar.py dados/pncp_dez CACHE_DEZ
python benchmark/avaliar.py CACHE_DEZ cego          # os lotes de dezembro; só o cego4 é cego para as regras atuais
python benchmark/avaliar.py CACHE_DEZ comparar      # contra busca por palavra e LLM
python benchmark/filtro_alertas.py medir ENTRADA RESPOSTAS ROTULOS   # filtro dos alertas
python benchmark/avaliar.py CACHE retificacao       # ou contradicao
python benchmark/ocr_latencia.py ocr dados/pncp CACHE
python benchmark/ocr_latencia.py latencia dados/pncp
```

- `divisao.json`: os lotes. `cego4` é o teste; os outros já serviram para ajuste.
- `anotacao_habilitacao.json`: exigências anotadas em 57 editais.
- `julgamento_alertas_*.json`: quais alertas procedem.
- `regras_congeladas.sha256`: o código medido. Mexeu nas regras, o número deixa de valer e pede editais novos.

A coleta depende do que o PNCP servir no dia. Para repetir os números, guarde os PDFs.

O artigo da UFG no PROPOR 2026 (Campos, de Medeiros e de Araújo) trata das tabelas de itens. Este trata da habilitação, que ele não cobre. O [bidCorpus](https://huggingface.co/datasets/tcepi/bidCorpus) (TCE-PI) já rotula seções de habilitação, mas com outra tarefa: sete sinais de cláusula restritiva por seção. Aqui o rótulo é o documento exigido em cada cláusula.

## Licença

[PolyForm Noncommercial 1.0.0](LICENSE.md): uso livre para estudo, pesquisa e outros fins não comerciais. Uso comercial depende de licença à parte, a combinar pelo GitHub.
