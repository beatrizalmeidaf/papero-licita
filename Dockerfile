FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git libarchive13 tesseract-ocr-por && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN pip install --no-cache-dir "papero-extract @ git+https://github.com/beatrizalmeidaf/papero-pdf-text-extractor@licitacao"
COPY pyproject.toml README.md LICENSE.md ./
COPY src src
RUN pip install --no-cache-dir ".[web,ocr]" && useradd --create-home papero && mkdir /dados && chown papero /dados
USER papero
ENV PAPERO_DADOS=/dados PYTHONUNBUFFERED=1 TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata
VOLUME /dados
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8765/saude')"
CMD ["papero-licita", "servidor", "--endereco", "0.0.0.0"]
