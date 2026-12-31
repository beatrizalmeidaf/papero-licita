"""Abre o pacote inteiro de uma licitação: pasta, ZIP, RAR e 7z (um dentro do outro), PDF, Word,
Excel, ODT, ODS e RTF. O conteúdo decide o formato; a extensão do nome muitas vezes está errada.
Nada some em silêncio: o que não pôde ser lido entra na lista com o motivo."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from . import formatos
from .modelo import Clausula, Documento, dobrar

MAX_ARQUIVOS, MAX_BYTES, MAX_NIVEL = 500, 400_000_000, 4
MAX_OBJETOS = 30_000
CONFIA = 80  # confiança do OCR a partir da qual o parágrafo vale como texto; ver RESULTADOS.md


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
    ("termo_referencia", r"termo.?de.?ref|\btr\b|\btr[_\d ]", r"^.{0,400}termo de referencia|^.{0,60}\bprojeto basico\b"),
    ("planilha", r"planilha|custos|bdi", r"(?!)"),
    ("proposta", r"proposta", r"^.{0,200}modelo de proposta"),
    ("declaracao", r"declara", r"^.{0,200}declaracao"),
    ("edital", r"edital|\bpe\b|pregao", r"^.{0,600}(edital|pregao eletronico)|^.{0,200}\bconcorrencia (eletronica |presencial |publica )?(n\S{0,2} ?)?\d.{0,500}torna(-se)? publico"),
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


def _diario(d: Documento) -> bool:
    """Edição de diário oficial: vários extratos e avisos, de outras licitações."""
    inicios = {dobrar(c.texto)[:120] for c in d.clausulas}  # o cabeçalho repetido em toda página conta uma vez
    return sum(bool(re.search(r"^\W*(extrato d|aviso de licitacao)", t)) for t in inicios) > 4


def _acha_edital(docs: list[Documento]) -> None:
    """Na dispensa o aviso é o próprio edital, e há edital que abre com "aviso de licitação". Se
    nenhum documento que a habilitação lê traz a lista, vale como edital o que traz."""
    vivos = [d for d in docs if not d.igual_a and not d.erro]
    if not any(d.tipo == "edital" and d.clausulas for d in vivos):  # "Concorrência 868/2026", sem a palavra edital no começo
        for d in vivos:
            if d.tipo == "outro" and _traz_habilitacao(d) and not _diario(d):
                d.tipo = "edital"
    if any(d.tipo in ("edital", "termo_referencia", "outro") and _traz_habilitacao(d) for d in vivos):
        return
    for tipo in ("aviso", "etp"):
        achados = [d for d in vivos if d.tipo == tipo and _traz_habilitacao(d) and not _diario(d)]
        for d in achados:
            d.tipo = "edital"
        if achados:
            return


def _abrir(dados: bytes, limite: int):
    if dados[:4] != b"PK\x03\x04":
        yield from formatos.abrir_compactado(dados, limite)
        return
    z = zipfile.ZipFile(io.BytesIO(dados))
    for i in z.infolist():
        if i.is_dir():
            continue
        cabe = i.file_size <= limite
        limite -= i.file_size if cabe else 0
        yield i.filename, z.read(i) if cabe else None


def listar(origem: Path) -> tuple[list[tuple[str, bytes]], list[Documento]]:
    """(nome, bytes) de cada arquivo, abrindo os compactados; e os que não dá para abrir."""
    achados: list[tuple[str, bytes]] = []
    ruins: list[Documento] = []
    total = 0

    def entra(nome: str, dados: bytes, nivel: int) -> None:
        nonlocal total
        total += len(dados)
        if total > MAX_BYTES or len(achados) >= MAX_ARQUIVOS:
            ruins.append(Documento(nome, "outro", erro="pacote acima do limite; não lido"))
            return
        if (dados[:4] == b"PK\x03\x04" and not formatos.do_zip(dados)) or formatos.compactado(dados):
            if nivel >= MAX_NIVEL:
                ruins.append(Documento(nome, "outro", erro="compactado aninhado demais; não lido"))
                return
            try:
                for dentro, conteudo in _abrir(dados, MAX_BYTES - total):
                    if formatos.LIXO.search(dentro):
                        continue
                    if conteudo is None:
                        ruins.append(Documento(f"{nome}/{dentro}", "outro", erro="grande demais"))
                    else:
                        entra(f"{nome}/{dentro}", conteudo, nivel + 1)
            except Exception as e:  # compactado quebrado, com senha ou de versão desconhecida
                ruins.append(Documento(nome, "outro", erro=f"não abre: {str(e)[:120]}"))
            return
        achados.append((nome, dados))

    arquivos = [origem] if origem.is_file() else sorted(p for p in origem.rglob("*") if p.is_file())
    for p in arquivos:
        if p.name != "processo.json" and not formatos.LIXO.search(p.name):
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


def _pdf(nome: str, dados: bytes) -> Documento:
    from papero_extract import extract
    from papero_extract.fidelity import assess, reference_text

    total, plantas = _plantas(nome, dados)
    if plantas:
        doc = Documento(nome, "", paginas=total)
        resto = [p for p in range(1, total + 1) if p not in plantas]
        if resto:
            doc = _pdf_paginas(nome, dados, extract, assess, reference_text, resto)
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
    return _pdf_paginas(nome, dados, extract, assess, reference_text)


def _pdf_paginas(nome, dados, extract, assess, reference_text, paginas=None) -> Documento:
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
    titulos: set[str] = set()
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
                if b.type == "heading" or (m and "." not in numero and ")" not in m[0] and curto):
                    if not m and texto.isupper() and texto not in titulos:
                        numero = ""
                    titulos.add(texto)  # o cabeçalho que se repete em toda página não muda o item
                    secao = texto
                cont = [c["page"] for c in b.continues or []]
                doc.clausulas.append(
                    Clausula(
                        f"{nome}#{b.id}" + (f"r{k}" if linhas else ""), nome, texto,
                        numero, secao, pg.number, [round(v, 1) for v in b.bbox] if b.bbox else None,
                        confiavel=not {pg.number, *cont} & set(doc.inseguras), continua=cont,
                    )
                )  # fmt: skip
    return doc


COMUNS = frozenset("a as ao aos com da das de do dos e em na nas nao no nos o os ou para pela pelo por que se sera seu sua um uma".split())  # fmt: skip


def _portugues(texto: str) -> int:
    """Quantas palavras corriqueiras o texto tem: some quando a fonte do PDF está quebrada."""
    return sum(w in COMUNS for w in re.findall(r"[^\W\d_]+", dobrar(texto)))


def sem_texto(d: Documento) -> list[int]:
    return sorted(p for p, m in d.inseguras.items() if m in ("scanned_no_text", "sem_texto"))


def _mal_lidas(d: Documento) -> list[int]:
    """Páginas que têm texto, mas que o OCR deve ler melhor: letra trocada ou repetida pela fonte,
    página inteira num bloco só, ou documento em que mais da metade das páginas perdeu texto."""
    perdeu = [p for p, m in d.inseguras.items() if m == "text_loss"]
    ruins = {p for p, m in d.inseguras.items() if m == "garbled_text"}
    if len(perdeu) > max(2, d.paginas / 2):
        ruins.update(perdeu)
    paginas: dict[int, list[str]] = {}
    for c in d.clausulas:
        if c.pagina and " | " not in c.texto:
            paginas.setdefault(c.pagina, []).append(c.texto)
    for p, ts in paginas.items():
        texto = " ".join(ts)
        palavras = len(re.findall(r"[^\W\d_]+", texto))
        if palavras >= 80 and _portugues(texto) < 0.12 * palavras:
            ruins.add(p)
        elif len(ts) <= 2 and len(texto) > 1500:
            ruins.add(p)
    return sorted(ruins - set(sem_texto(d)) - {p for p, m in d.inseguras.items() if m == "desenho"})


def _por_ocr(doc: Documento, lidas: list[tuple[int, list]]) -> None:
    """Junta ao documento o que o OCR leu. Parágrafo lido com confiança vale como texto; a página
    continua na lista das que pedem conferência."""
    secao = numero = ""
    for p, trechos in sorted(lidas):
        if not trechos:
            continue
        antes = [c for c in doc.clausulas if c.pagina == p]
        if antes:  # a página tinha texto: só troca se o OCR achou pelo menos o mesmo português
            novo = _portugues(" ".join(x for x, _, _ in trechos))
            if novo < 20 or novo < 0.9 * _portugues(" ".join(c.texto for c in antes)):
                continue
            doc.clausulas = [c for c in doc.clausulas if c.pagina != p]
        doc.inseguras[p] = "lida_por_ocr"
        for k, (texto, caixa, conf) in enumerate(trechos):
            m = NUMERO.match(texto)
            if m:
                numero = m.group(1).rstrip(".")
            curto = len(texto) < 140 and not texto.endswith((";", ","))
            if curto and (texto.isupper() or (m and "." not in numero and ")" not in m[0])):
                secao = texto
            doc.clausulas.append(
                Clausula(f"{doc.nome}#ocr{p}.{k}", doc.nome, texto, numero, secao, p, caixa,
                         confiavel=conf >= CONFIA, ocr=max(conf, 1))
            )  # fmt: skip
    doc.clausulas.sort(key=lambda c: c.pagina or 0)
    if doc.clausulas:
        doc.erro = ""
        _tipifica(doc)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ROMANOS = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))  # fmt: skip


class _Numeracao:
    """O número que o Word mostra e não grava no texto: refaz a conta das listas do documento."""

    def __init__(self, z: zipfile.ZipFile):
        self.listas, self.nums, self.estilos, self.conta, self.usados = {}, {}, {}, {}, set()
        nomes = set(z.namelist())
        val = lambda e, t: None if e is None or (x := e.find(_W + t)) is None else x.get(_W + "val")
        if "word/numbering.xml" not in nomes:
            return
        raiz = ElementTree.fromstring(z.read("word/numbering.xml"))
        nivel = lambda e: {
            "comeca": int(val(e, "start") or 0), "forma": val(e, "numFmt") or "decimal", "texto": val(e, "lvlText") or "",
            "legal": e.find(_W + "isLgl") is not None, "estilo": val(e, "pStyle"), "volta": val(e, "lvlRestart"),
        }  # fmt: skip
        ligas, donos = {}, {}
        for a in raiz.iter(_W + "abstractNum"):
            k = a.get(_W + "abstractNumId")
            self.listas[k] = {int(x.get(_W + "ilvl")): nivel(x) for x in a.findall(_W + "lvl")}
            if v := val(a, "numStyleLink"):
                ligas[k] = v
            if v := val(a, "styleLink"):
                donos[v] = k
        for k, v in ligas.items():
            self.listas[k] = self.listas.get(donos.get(v), {})
        for n in raiz.iter(_W + "num"):
            trocas = {}
            for o in n.findall(_W + "lvlOverride"):
                novo = o.find(_W + "lvl")
                trocas[int(o.get(_W + "ilvl"))] = (val(o, "startOverride"), nivel(novo) if novo is not None else None)
            self.nums[n.get(_W + "numId")] = (val(n, "abstractNumId"), trocas)
        if "word/styles.xml" in nomes:
            for e in ElementTree.fromstring(z.read("word/styles.xml")).iter(_W + "style"):
                pr = e.find(f"{_W}pPr/{_W}numPr")
                self.estilos[e.get(_W + "styleId")] = (val(pr, "numId"), val(pr, "ilvl"), val(e, "basedOn"))

    def _qual(self, p) -> tuple[str | None, int]:
        pr = p.find(f"{_W}pPr/{_W}numPr")
        le = lambda t: None if pr is None or (x := pr.find(_W + t)) is None else x.get(_W + "val")
        num, niv = le("numId"), le("ilvl")
        x = p.find(f"{_W}pPr/{_W}pStyle")
        estilo = x.get(_W + "val") if x is not None else None
        for _ in range(12):  # herda do estilo, e do estilo em que ele se baseia
            if num is not None or estilo not in self.estilos:
                break
            num, n2, pai = self.estilos[estilo]
            if num is not None and niv is None:
                do_estilo = [i for i, v in self.listas.get(self.nums.get(num, ("",))[0], {}).items() if v["estilo"] == estilo]
                niv = n2 or (do_estilo[0] if do_estilo else 0)
            estilo = pai
        return num, int(niv or 0)

    def de(self, p) -> str:
        """"9.2.1." ou "a)", como sai impresso; vazio se o parágrafo não é numerado ou é só marcador."""
        num, i = self._qual(p)
        if num in (None, "0") or num not in self.nums:
            return ""
        lista, trocas = self.nums[num]
        niveis = {**self.listas.get(lista, {}), **{k: v for k, (_, v) in trocas.items() if v}}
        if i not in niveis:
            return ""
        c = self.conta.setdefault(lista, {})
        if num not in self.usados:  # outra lista com o mesmo modelo recomeça só onde manda recomeçar
            self.usados.add(num)
            for k, (comeca, _) in trocas.items():
                if comeca is not None:
                    c[k] = int(comeca) - 1
                    for m in [m for m in c if m > k]:
                        del c[m]
        for k in range(i):
            c.setdefault(k, niveis[k]["comeca"] if k in niveis else 1)
        c[i] = c.get(i, niveis[i]["comeca"] - 1) + 1
        for m in [m for m in c if m > i and (niveis.get(m) or {}).get("volta") != "0"]:
            del c[m]
        if niveis[i]["forma"] in ("bullet", "none"):
            return ""

        def mostra(m: re.Match) -> str:
            k = int(m[1]) - 1
            return self._forma(c.get(k, 1), "decimal" if niveis[i]["legal"] else niveis.get(k, niveis[i])["forma"])

        return " ".join(re.sub(r"%(\d)", mostra, niveis[i]["texto"]).split())

    @staticmethod
    def _forma(n: int, forma: str) -> str:
        if forma in ("lowerLetter", "upperLetter") and n > 0:
            t = chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1)
        elif forma in ("lowerRoman", "upperRoman") and n > 0:
            t = ""
            for v, r in _ROMANOS:
                while n >= v:
                    t, n = t + r, n - v
        else:
            return f"{n:02}" if forma == "decimalZero" else str(n)
        return t.upper() if forma.startswith("upper") else t


class _Lugar:
    """Em que item e em que seção está cada parágrafo de um documento sem páginas."""

    def __init__(self):
        self.numero = self.secao = ""

    def anda(self, texto: str, impresso: str = "") -> None:
        m = NUMERO.match(texto) or NUMERO.match(impresso + " ")
        titulo = len(texto) < 140 and (
            texto.isupper() and " | " not in texto
            or bool(m and "." not in m[1].rstrip(".") and ")" not in m[0] and not texto.endswith((".", ";", ",", ":")))
        )
        if titulo:
            self.secao, self.numero = texto, ""  # título sem número não herda o item da seção anterior
        if m:
            self.numero = m[1].rstrip(".")


def _docx(nome: str, dados: bytes) -> Documento:
    """Parágrafos e linhas de tabela na ordem. O número automático do Word não está no texto: é
    refeito para dizer o item, e o parágrafo continua localizado pela ordem."""
    z = zipfile.ZipFile(io.BytesIO(dados))
    corpo = ElementTree.fromstring(z.read("word/document.xml"))[0]
    try:
        numeracao = _Numeracao(z)
    except (ElementTree.ParseError, ValueError, TypeError):  # lista malfeita: fica sem o número, não sem o texto
        numeracao = None
    doc = Documento(nome, "")
    texto_de = lambda e: "".join(
        t.text or "" if t.tag == _W + "t" else " " for t in e.iter() if t.tag in (_W + "t", _W + "tab", _W + "br")
    )  # fmt: skip
    lugar = _Lugar()
    n = 0

    def impresso(p) -> str:
        try:
            return numeracao.de(p) if numeracao else ""
        except (ValueError, KeyError, TypeError):
            return ""

    def por(texto: str, num: str = "") -> None:
        nonlocal n
        texto = " ".join(texto.split())
        n += 1
        if not texto:
            return
        lugar.anda(texto, num)
        doc.clausulas.append(
            Clausula(f"{nome}#{n}", nome, texto, lugar.numero, lugar.secao, local=f"parágrafo {n}")
        )

    for e in corpo:
        if e.tag == _W + "tbl":
            for r in e.iter(_W + "tr"):
                for p in r.iter(_W + "p"):
                    impresso(p)  # a lista continua contando dentro da tabela
                por(" | ".join(filter(None, (texto_de(c).strip() for c in r.iter(_W + "tc")))))
        else:
            por(texto_de(e), impresso(e) if e.tag == _W + "p" else "")
    return doc


def _linhas(nome: str, textos: list[str]) -> Documento:
    """DOC, ODT e RTF: um parágrafo por linha."""
    doc = Documento(nome, "")
    lugar = _Lugar()
    for n, texto in enumerate((" ".join(t.split()) for t in textos), 1):
        if not texto:
            continue
        lugar.anda(texto)
        doc.clausulas.append(Clausula(f"{nome}#{n}", nome, texto, lugar.numero, lugar.secao, local=f"parágrafo {n}"))
    return doc


def _xls(nome: str, dados: bytes) -> Documento:
    doc = Documento(nome, "planilha")
    for aba, k, linha in formatos.xls(dados):
        t = " | ".join(str(v).strip() for v in linha if v not in (None, ""))
        if t and k <= 20000:
            doc.clausulas.append(Clausula(f"{nome}#{aba}!{k}", nome, t, secao=aba, local=f"aba {aba}, linha {k}"))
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


def _tipifica(doc: Documento) -> None:
    inicio = " ".join(c.texto for c in doc.clausulas[:12])[:1500]
    doc.tipo = doc.tipo or tipo_de(doc.nome, inicio)


def assinaturas(dados: bytes) -> list[str]:
    """O dia de cada assinatura digital embutida no PDF, no horário de Brasília. Não valida o certificado."""
    dias, p = set(), 0
    while (p := dados.find(b"/ByteRange", p)) >= 0:
        a, b = dados.rfind(b" obj", 0, p), dados.find(b"endobj", p)
        if m := re.search(rb"/M ?\(D:(\d{12})\d{0,2}([Z+-]?)(\d\d)?", dados[max(a, 0) : b if b > 0 else None]):
            try:
                d = datetime.strptime(m[1].decode(), "%Y%m%d%H%M")
                fuso = int(m[3] or 0) * (-1 if m[2] == b"-" else 1) if m[2] else -3
                dias.add((d - timedelta(hours=fuso + 3)).date().isoformat())
            except (ValueError, OverflowError):
                pass
        p += 10
    return sorted(dias)


def ler(nome: str, dados: bytes) -> Documento:
    try:
        fim, dentro = Path(nome).suffix.lower(), formatos.do_zip(dados) if dados[:2] == b"PK" else ""
        if b"%PDF" in dados[:1024]:
            doc = _pdf(nome, dados)
            doc.assinaturas = assinaturas(dados)
        elif dentro == "docx":
            doc = _docx(nome, dados)
        elif dentro == "xlsx":
            doc = _xlsx(nome, dados)
        elif dentro in ("odt", "ods"):
            doc = _linhas(nome, formatos.odf(dados))
        elif dados[:5] == b"{\\rtf":
            doc = _linhas(nome, formatos.rtf(dados))
        elif dados[:8] == formatos.OLE and fim == ".xls":
            doc = _xls(nome, dados)
        elif dados[:8] == formatos.OLE and fim in (".doc", ".dot", ""):
            doc = _linhas(nome, formatos.doc(dados))
        else:
            return Documento(nome, "outro", erro="formato não lido: " + (dentro or fim or "sem extensão"))
    except Exception as e:  # um anexo quebrado não derruba o pacote
        if type(e).__name__ == "PdfiumError":
            senha = "password" in str(e).lower()
            return Documento(nome, "outro", erro="o PDF pede senha para abrir: envie uma cópia sem senha" if senha else "o PDF está incompleto ou corrompido: baixe o arquivo de novo e envie outra vez")
        return Documento(nome, "outro", erro=f"falhou ao ler: {type(e).__name__}: {str(e)[:120]}")
    if doc.clausulas:
        _tipifica(doc)
    elif not doc.erro:
        doc.tipo = doc.tipo or tipo_de(nome, "")
        doc.erro = "nenhum texto (digitalizado?): precisa de OCR"
    return doc


def _ocr(dados: bytes, paginas: list[int]) -> list:
    from .ocr import ler_paginas

    return ler_paginas(dados, paginas)


def _completa_ocr(docs: list[Documento], bytes_de: dict[str, bytes], maximo: int, ex) -> None:
    """Lê por OCR as páginas sem texto ou mal lidas, repartidas entre os processos. Passou do máximo, o edital
    tem preferência e o que sobra continua na lista de páginas não lidas."""
    ordem = ("edital", "aviso", "termo_referencia")
    falta = [(d, sem_texto(d)) for d in docs] + [(d, _mal_lidas(d)) for d in docs]
    falta.sort(key=lambda x: ordem.index(x[0].tipo) if x[0].tipo in ordem else 9)
    partes = []
    for d, ps in falta:
        ps = ps[: max(maximo, 0)]
        maximo -= len(ps)
        partes += [(d, ps[i : i + 6]) for i in range(0, len(ps), 6)]
    lidas: dict[int, tuple[Documento, list]] = {}
    for (d, _), r in zip(partes, ex.map(_ocr, [bytes_de[d.nome] for d, _ in partes], [ps for _, ps in partes])):
        lidas.setdefault(id(d), (d, []))[1].extend(r)
    for d, r in lidas.values():
        if not d.clausulas:
            d.tipo = ""  # sem texto, só o nome do arquivo tinha decidido
        _por_ocr(d, r)


def abrir(origem: str | Path, ocr: int = 0, processos: int = 4) -> list[Documento]:
    """`ocr`: quantas páginas digitalizadas ler no máximo; 0 não lê nenhuma."""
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
    if processos > 1 and (len(fila) > 1 or ocr):
        with ProcessPoolExecutor(processos) as ex:
            lidos = list(ex.map(ler, *zip(*fila, strict=True))) if fila else []
            if ocr:
                _completa_ocr(lidos, dict(fila), ocr, ex)
    else:
        lidos = [ler(n, d) for n, d in fila]
        if ocr:
            with ThreadPoolExecutor(1) as ex:
                _completa_ocr(lidos, dict(fila), ocr, ex)
    docs += lidos
    _acha_edital(docs)
    ordem = {n: i for i, (n, _) in enumerate(achados)}
    return sorted(docs, key=lambda d: ordem.get(d.nome, 1e9)) + ruins
