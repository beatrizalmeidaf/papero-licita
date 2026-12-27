"""Os formatos que não são PDF, DOCX nem XLSX: RAR e 7z, o DOC antigo, ODT, ODS, RTF e XLS."""

from __future__ import annotations

import io
import re
import struct
import zipfile
from collections.abc import Iterator
from xml.etree import ElementTree

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
LIXO = re.compile(r"(^|/)(__MACOSX/|\._|\.DS_Store$|Thumbs\.db$|desktop\.ini$|~\$)", re.IGNORECASE)


def do_zip(dados: bytes) -> str:
    """Um ZIP pode ser DOCX, XLSX, ODT… com qualquer extensão. Vale o que há dentro."""
    try:
        z = zipfile.ZipFile(io.BytesIO(dados))
        nomes = set(z.namelist())
        if "word/document.xml" in nomes:
            return "docx"
        if "xl/workbook.xml" in nomes:
            return "xlsx"
        if "ppt/presentation.xml" in nomes:
            return "pptx"
        if "mimetype" in nomes and "content.xml" in nomes:
            m = z.read("mimetype")[:100]
            return "ods" if b"spreadsheet" in m else "odt" if b"text" in m else "odf"
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        pass
    return ""


def compactado(dados: bytes) -> bool:
    return dados[:4] == b"Rar!" or dados[:6] == b"7z\xbc\xaf\x27\x1c"


def abrir_compactado(dados: bytes, limite: int) -> Iterator[tuple[str, bytes | None]]:
    """(nome, bytes) de um RAR ou 7z; None no que passa do limite. Lê na memória, sem gravar."""
    try:
        import libarchive
    except (ImportError, OSError, AttributeError) as e:
        raise RuntimeError("RAR e 7z precisam da libarchive") from e
    with libarchive.memory_reader(dados) as arq:
        for x in arq:
            if not x.isfile:
                continue
            partes, n = [], 0
            for b in x.get_blocks():
                n += len(b)
                if n > limite:
                    break
                partes.append(b)
            if n > limite:
                yield x.pathname, None
                return  # o resto do arquivo pode ser uma bomba
            limite -= n
            yield x.pathname, b"".join(partes)


def doc(dados: bytes) -> list[str]:
    """Parágrafos do Word 97–2003, pela tabela de pedaços ([MS-DOC] 2.8.35, PlcPcd)."""
    import olefile

    with olefile.OleFileIO(io.BytesIO(dados)) as o:
        w = o.openstream("WordDocument").read()
        marcas = struct.unpack_from("<H", w, 0x0A)[0]
        if marcas & 0x0100:
            raise ValueError("documento com senha")
        tab = o.openstream("1Table" if marcas & 0x0200 else "0Table").read()
    ccp = struct.unpack_from("<i", w, 0x4C)[0]  # só o corpo, sem rodapé nem comentário
    fc, lcb = struct.unpack_from("<II", w, 0x01A2)
    clx, i = tab[fc : fc + lcb], 0
    while i < len(clx) and clx[i] == 1:
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i >= len(clx) or clx[i] != 2:
        raise ValueError("DOC sem tabela de texto")
    n = (struct.unpack_from("<I", clx, i + 1)[0] - 4) // 12
    plc = clx[i + 5 :]
    cps = struct.unpack_from(f"<{n + 1}i", plc, 0)
    partes = []
    for k in range(n):
        tam = min(cps[k + 1], ccp) - cps[k]
        if tam <= 0:
            break
        pos = struct.unpack_from("<I", plc, 4 * (n + 1) + 8 * k + 2)[0]
        if pos & 0x40000000:
            ini = (pos & 0x3FFFFFFF) // 2
            partes.append(w[ini : ini + tam].decode("cp1252", "replace"))
        else:
            partes.append(w[pos : pos + 2 * tam].decode("utf-16-le", "replace"))
    t = "".join(partes)
    t = re.sub(r"\x13[^\x13\x14\x15]*\x14", "", t)  # instrução do campo; fica o resultado
    t = re.sub(r"\x13[^\x13\x15]*\x15", "", t).replace("\x15", "").replace("\x14", "")
    t = t.replace("\x07\x07", "\r").replace("\x07", " | ").replace("\x1e", "-").replace("\x1f", "")
    return [re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", x) for x in re.split(r"[\r\x0c]", t)]


def odf(dados: bytes) -> list[str]:
    """Parágrafos e linhas de tabela de ODT e ODS, na ordem."""
    raiz = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(dados)).read("content.xml"))
    out: list[str] = []

    def texto(e) -> str:
        nome = e.tag.rsplit("}", 1)[-1]
        if nome in ("s", "tab", "line-break"):
            return " " + (e.tail or "")
        if nome in ("annotation", "tracked-changes"):
            return e.tail or ""
        return (e.text or "") + "".join(map(texto, e)) + (e.tail or "")

    def anda(e) -> None:
        nome = e.tag.rsplit("}", 1)[-1]
        if nome in ("p", "h"):
            out.append(texto(e))
        elif nome == "table-row":
            celulas = (" ".join(map(texto, c)).strip() for c in e)
            out.append(" | ".join(filter(None, celulas)))
        elif nome != "tracked-changes":
            for f in e:
                anda(f)

    anda(raiz)
    return out


def rtf(dados: bytes) -> list[str]:
    from striprtf.striprtf import rtf_to_text

    return rtf_to_text(dados.decode("cp1252", "replace"), errors="ignore").splitlines()


def xls(dados: bytes) -> Iterator[tuple[str, int, list]]:
    """(aba, linha, células) do Excel 97–2003."""
    import xlrd

    with xlrd.open_workbook(file_contents=dados, on_demand=True) as wb:
        for aba in wb.sheet_names():
            f = wb.sheet_by_name(aba)
            for k in range(f.nrows):
                yield aba, k + 1, [int(v) if isinstance(v, float) and v.is_integer() else v for v in f.row_values(k)]
            wb.unload_sheet(aba)
