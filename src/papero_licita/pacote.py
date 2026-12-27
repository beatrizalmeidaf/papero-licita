"""Abre o pacote inteiro de uma licitação: pasta, ZIP (com ZIP dentro), PDF, DOCX e XLSX.
Nada some em silêncio: o que não pôde ser lido entra na lista com o motivo."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from .modelo import Clausula, Documento, dobrar

MAX_ARQUIVOS, MAX_BYTES, MAX_NIVEL = 500, 400_000_000, 4
MAX_OBJETOS = 30_000


def _desenho(lado: float, objetos: int, letras: int) -> bool:
    """Planta de engenharia, que o layout levaria de segundos a minutos para ler. Medido em 30 mil
    páginas do PNCP: texto em A4 chega a 9 mil objetos, com uma letra por objeto, e lê em 0,2 s."""
    return (
        objetos > MAX_OBJETOS
        or (lado > 1200 and objetos > 2000)  # maior que A3
        or (objetos > 4000 and objetos > 4 * letras)  # mais traço que letra
    )


NUMERO = re.compile(r"^\s*((?:\d{1,3}\.)+\d{0,3}|\d{1,3}(?=\s*[.)–-]\s))[.)]?\s*[-–]?\s*")
MARCADOR = re.compile(
    r"^\s*(?:\d{1,3}(?:\.\d{1,3})*\.?|[a-z]{1,2}\)|[ivx]{1,5}\s*[-–)]|[•\-–])\s*$", re.IGNORECASE
)
TIPOS = [  # (tipo, no nome do arquivo, no começo do texto)
    ("ata_sessao", r"\bata.?(final|parcial|adjud|homolog)|\bata.?(da.?)?sess|termo.?de.?(adjud|homolog)", r"^.{0,300}\bata (final|parcial)\b"),
    ("esclarecimento", r"esclarec|impugna|resposta|decis", r"^.{0,200}(pedido de esclarec|impugnacao ao)"),
    ("aviso", r"aviso|doe|diario|publica|extrato|errata|despacho", r"^.{0,150}(aviso de|errata|extrato)"),
    ("parecer", r"parecer", r"^.{0,200}\bparecer\b"),
    ("etp", r"\betp|estudo.?t", r"^.{0,400}estudo tecnico preliminar"),
    ("minuta_contrato", r"contrat(o|ual)", r"^.{0,300}(minuta d[eo] )?(termo de )?contrato (administrativo|n)"),
    ("minuta_arp", r"\barp|ata.?(de.)?registro", r"^.{0,300}ata de registro de preco"),
    ("termo_referencia", r"termo.?de.?ref|\btr\b|\btr[_\d ]", r"^.{0,400}termo de referencia"),
    ("planilha", r"planilha|custos|bdi", r"(?!)"),
    ("proposta", r"proposta", r"^.{0,200}modelo de proposta"),
    ("declaracao", r"declara", r"^.{0,200}declaracao"),
    ("edital", r"edital|\bpe\b|pregao", r"^.{0,600}(edital|pregao eletronico)"),
]  # fmt: skip


def tipo_de(nome: str, inicio: str) -> str:
    n = dobrar(PurePosixPath(nome).name).replace("_", " ")
    # "EDITAL + ANEXOS.pdf" traz o contrato e o TR dentro: continua sendo o edital
    if re.search(r"\bedital\b", n) and not re.search(
        r"aviso|errata|esclarec|impugna|anexo [ivx]", n
    ):
        return "edital"
    for tipo, no_nome, _ in TIPOS:
        if re.search(no_nome, n):
            return tipo
    t = dobrar(inicio)
    return next((tipo for tipo, _, no_texto in TIPOS if re.search(no_texto, t)), "outro")


# cinco documentos que quase toda habilitação pede, na forma em que a lista os pede
LISTA = [re.compile(r"^.{0,30}(prova|certid|certificado|comprova|regularidade|inscricao|ato constitutivo|contrato social|registro).{0,120}" + p) for p in (
    r"\bfgts\b|fundo de garantia", r"fazenda (federal|nacional)|tributos federais", r"fazendas? (estadual|municipal)", r"trabalhist|justica do trabalho", r"cnpj|cadastro nacional d|contrato social|falencia")]  # fmt: skip


def _traz_habilitacao(d: Documento) -> bool:
    return sum(any(p.search(dobrar(c.texto)[:400]) for c in d.clausulas) for p in LISTA) >= 4


def _acha_edital(docs: list[Documento]) -> None:
    """Na dispensa o aviso é o próprio edital, e há edital que abre com "aviso de licitação". Se
    nenhum documento que a habilitação lê traz a lista, vale como edital o que traz."""
    vivos = [d for d in docs if not d.igual_a and not d.erro]
    if any(d.tipo in ("edital", "termo_referencia", "outro") and _traz_habilitacao(d) for d in vivos):
        return
    for tipo in ("aviso", "etp"):
        achados = [d for d in vivos if d.tipo == tipo and _traz_habilitacao(d)]
        for d in achados:
            d.tipo = "edital"
        if achados:
            return


def listar(origem: Path) -> tuple[list[tuple[str, bytes]], list[Documento]]:
    """(nome, bytes) de cada arquivo, abrindo ZIPs; e os que não dá para abrir."""
    achados: list[tuple[str, bytes]] = []
    ruins: list[Documento] = []
    total = 0

    def entra(nome: str, dados: bytes, nivel: int) -> None:
        nonlocal total
        total += len(dados)
        if total > MAX_BYTES or len(achados) >= MAX_ARQUIVOS:
            ruins.append(Documento(nome, "outro", erro="pacote acima do limite; não lido"))
            return
        office = nome.lower().endswith((".docx", ".xlsx", ".xlsm", ".pptx", ".odt", ".ods"))
        if dados[:4] == b"PK\x03\x04" and not office:
            if nivel >= MAX_NIVEL:
                ruins.append(Documento(nome, "outro", erro="ZIP aninhado demais; não lido"))
                return
            try:
                z = zipfile.ZipFile(io.BytesIO(dados))
                for i in z.infolist():
                    if i.is_dir():
                        continue
                    if i.file_size > MAX_BYTES - total:
                        ruins.append(
                            Documento(f"{nome}/{i.filename}", "outro", erro="grande demais")
                        )
                        continue
                    entra(f"{nome}/{i.filename}", z.read(i), nivel + 1)
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
                ruins.append(Documento(nome, "outro", erro=f"ZIP não abre: {e}"))
            return
        achados.append((nome, dados))

    arquivos = [origem] if origem.is_file() else sorted(p for p in origem.rglob("*") if p.is_file())
    for p in arquivos:
        if p.name != "processo.json":
            entra(p.name if origem.is_file() else str(p.relative_to(origem)), p.read_bytes(), 0)
    return achados, ruins


def _plantas(nome: str, dados: bytes) -> tuple[int, dict[int, list[str]]]:
    """Total de páginas e o texto corrido das que são desenho, que a análise de layout levaria
    minutos para ler."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(dados)
    out = {}
    for i in range(len(pdf)):
        pagina = pdf[i]
        n = pdfium.raw.FPDFPage_CountObjects(pagina)
        if n > 2000:
            texto = pagina.get_textpage()
            if _desenho(max(pagina.get_size()), n, texto.count_chars()):
                out[i + 1] = texto.get_text_range().splitlines()
        pagina.close()
    return len(pdf), out


def _pdf(nome: str, dados: bytes, ocr: bool) -> Documento:
    from papero_extract import extract
    from papero_extract.fidelity import assess, reference_text

    total, plantas = _plantas(nome, dados)
    if plantas:
        doc = Documento(nome, "", paginas=total)
        resto = [p for p in range(1, total + 1) if p not in plantas]
        if resto:
            doc = _pdf_paginas(nome, dados, ocr, extract, assess, reference_text, resto)
            doc.paginas = total
        for p, linhas in plantas.items():
            doc.inseguras[p] = "desenho"
            doc.clausulas += [
                Clausula(f"{nome}#d{p}.{k}", nome, " ".join(t.split()), pagina=p, confiavel=False)
                for k, t in enumerate(linhas)
                if t.strip()
            ]
        doc.clausulas.sort(key=lambda c: c.pagina or 0)
        return doc
    return _pdf_paginas(nome, dados, ocr, extract, assess, reference_text)


def _pdf_paginas(nome, dados, ocr, extract, assess, reference_text, paginas=None) -> Documento:
    d = extract(dados, tika=False, pages=",".join(map(str, paginas)) if paginas else None)
    doc = Documento(nome, "", paginas=d.page_count)
    for i in assess(d, reference_text(dados)).issues:
        if i.code in ("text_loss", "garbled_text", "scanned_no_text", "reading_order"):
            for p in i.pages:
                doc.inseguras.setdefault(p, i.code)
        elif i.code == "unmapped_pages":
            m = re.search(r"\(([\d, –-]+)\)", i.message)
            for p in re.findall(r"\d+", m.group(1)) if m else []:
                doc.inseguras[int(p)] = i.code
    secao = numero = ""
    for pg in d.pages:
        if not any((b.text or "").strip() for b in pg.content):
            doc.inseguras.setdefault(pg.number, "sem_texto")
        for b in pg.content:
            linhas = [" | ".join(c.replace("\n", " ") for c in r if c) for r in b.rows or []]
            for k, corpo in enumerate(linhas or [b.text or ""]):
                texto = " ".join(f"{(b.marker or '') if not linhas else ''} {corpo}".split())
                if not texto:
                    continue
                m = NUMERO.match(texto)
                if m:
                    numero = m.group(1).rstrip(".")
                curto = len(texto) < 140 and not texto.rstrip().endswith((";", ","))
                if b.type == "heading" or (m and "." not in numero and curto):
                    secao = texto
                cont = [c["page"] for c in b.continues or []]
                doc.clausulas.append(
                    Clausula(
                        f"{nome}#{b.id}" + (f"r{k}" if linhas else ""), nome, texto,
                        numero, secao, pg.number, [round(v, 1) for v in b.bbox] if b.bbox else None,
                        confiavel=not {pg.number, *cont} & set(doc.inseguras), continua=cont,
                    )
                )  # fmt: skip
    vazias = (
        [p for p, m in doc.inseguras.items() if m in ("scanned_no_text", "sem_texto")]
        if ocr
        else []
    )
    if vazias:
        from .ocr import ler_paginas

        for p, linhas in ler_paginas(dados, sorted(vazias)):
            if not linhas:
                continue
            doc.inseguras[p] = "lida_por_ocr"
            for k, texto in enumerate(linhas):
                m = NUMERO.match(texto)
                if m:
                    numero = m.group(1).rstrip(".")
                if (
                    len(texto) < 140
                    and not texto.endswith((";", ","))
                    and (texto.isupper() or (m and "." not in numero))
                ):
                    secao = texto
                # texto de OCR nunca é "exigido": a pessoa confere na imagem
                doc.clausulas.append(
                    Clausula(
                        f"{nome}#ocr{p}.{k}", nome, texto, numero, secao, p, None, confiavel=False
                    )
                )
        doc.clausulas.sort(key=lambda c: c.pagina or 0)
    return doc


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx(nome: str, dados: bytes) -> Documento:
    """Parágrafos e linhas de tabela na ordem. A numeração automática do Word não está no
    texto: a cláusula é localizada pela ordem do parágrafo."""
    corpo = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(dados)).read("word/document.xml"))[0]
    doc = Documento(nome, "")
    texto_de = lambda e: "".join(
        t.text or "" if t.tag == _W + "t" else " " for t in e.iter() if t.tag in (_W + "t", _W + "tab", _W + "br")
    )  # fmt: skip
    secao = numero = ""
    n = 0

    def por(texto: str) -> None:
        nonlocal n, secao, numero
        texto = " ".join(texto.split())
        n += 1
        if not texto:
            return
        m = NUMERO.match(texto)
        if m:
            numero = m.group(1).rstrip(".")
        if len(texto) < 140 and (texto.isupper() or (m and "." not in numero)):
            secao = texto
        doc.clausulas.append(
            Clausula(f"{nome}#{n}", nome, texto, numero, secao, local=f"parágrafo {n}")
        )

    for e in corpo:
        if e.tag == _W + "tbl":
            for r in e.iter(_W + "tr"):
                por(" | ".join(filter(None, (texto_de(c).strip() for c in r.iter(_W + "tc")))))
        else:
            por(texto_de(e))
    return doc


def _xlsx(nome: str, dados: bytes) -> Documento:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(dados), data_only=True, read_only=True)
    doc = Documento(nome, "planilha")
    for aba in wb.worksheets:
        for k, linha in enumerate(aba.iter_rows(values_only=True), 1):
            if k > 20000:
                doc.erro = f"aba {aba.title}: só as primeiras 20000 linhas"
                break
            t = " | ".join(str(v).strip() for v in linha if v not in (None, ""))
            if t:
                doc.clausulas.append(
                    Clausula(f"{nome}#{aba.title}!{k}", nome, t, secao=aba.title, local=f"aba {aba.title}, linha {k}")
                )  # fmt: skip
    return doc


def ler(nome: str, dados: bytes, ocr: bool = False) -> Documento:
    try:
        baixo = nome.lower()
        if b"%PDF" in dados[:1024]:
            doc = _pdf(nome, dados, ocr)
        elif baixo.endswith(".docx"):
            doc = _docx(nome, dados)
        elif baixo.endswith((".xlsx", ".xlsm")):
            doc = _xlsx(nome, dados)
        else:
            return Documento(
                nome, "outro", erro="formato não lido: " + (Path(nome).suffix or "sem extensão")
            )
    except Exception as e:  # um anexo quebrado não derruba o pacote
        return Documento(nome, "outro", erro=f"falhou ao ler: {type(e).__name__}: {str(e)[:120]}")
    inicio = " ".join(c.texto for c in doc.clausulas[:12])[:1500]
    doc.tipo = doc.tipo or tipo_de(nome, inicio)
    if not doc.clausulas and not doc.erro:
        doc.erro = "nenhum texto (digitalizado?): precisa de OCR"
    return doc


def abrir(origem: str | Path, ocr: bool = False, processos: int = 4) -> list[Documento]:
    achados, ruins = listar(Path(origem))
    vistos: dict[str, str] = {}
    fila, docs = [], []
    for nome, dados in achados:
        h = hashlib.sha256(dados).hexdigest()
        if h in vistos:
            docs.append(Documento(nome, "copia", igual_a=vistos[h]))
        else:
            vistos[h] = nome
            fila.append((nome, dados))
    if processos > 1 and len(fila) > 1:
        with ProcessPoolExecutor(min(processos, len(fila))) as ex:
            docs += ex.map(ler, *zip(*fila, strict=True), [ocr] * len(fila))
    else:
        docs += [ler(n, d, ocr) for n, d in fila]
    _acha_edital(docs)
    ordem = {n: i for i, (n, _) in enumerate(achados)}
    return sorted(docs, key=lambda d: ordem.get(d.nome, 1e9)) + ruins
