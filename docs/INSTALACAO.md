# Instalação

Para quem vai rodar o programa no próprio computador ou servidor. Para só usar, abra o [site](https://beatrizalmeidaf.github.io/papero-licita/).

```bash
pip install "papero-extract @ git+https://github.com/beatrizalmeidaf/papero-pdf-text-extractor@licitacao"
git clone https://github.com/beatrizalmeidaf/papero-licita && cd papero-licita
pip install -e ".[web]"

papero-licita interface                              # no navegador, só neste computador, com o painel
papero-licita auditar PASTA_OU_ZIP -o relatorio.pdf  # no terminal; também .md e .json
papero-licita auditar PASTA --llm URL --modelo NOME   # com revisão por IA
```

Lê PDF, Word, Excel, LibreOffice e RTF, soltos ou em ZIP, RAR ou 7Z. RAR e 7Z pedem a biblioteca `libarchive` no sistema. Para ler página escaneada, instale com `.[web,ocr]` e o português do Tesseract (`tesseract-ocr-por`), e use `--ocr` no terminal. No site e no Docker já vem ligado. Exemplo de saída: [relatorio_exemplo.md](../exemplos/relatorio_exemplo.md).

Para abrir o site com conta, teste grátis e cobrança, siga [Como lançar](COMO-LANCAR.md).

Feito sobre o [papero](https://github.com/beatrizalmeidaf/papero-pdf-text-extractor), que lê a estrutura dos PDFs.
