"""O que circula entre os módulos: documentos feitos de cláusulas, cada uma com seu lugar."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


_ACENTOS = {c: None for c in range(0x300, 0x20000) if unicodedata.combining(chr(c))}


def dobrar(t: str) -> str:
    """Sem acento, caixa ou espaço repetido: para comparar textos."""
    if not t.isascii():
        t = unicodedata.normalize("NFKD", t).translate(_ACENTOS)
    t = t.casefold()
    return re.sub(r"\s+", " ", t.replace("“", '"').replace("”", '"').replace("–", "-")).strip()


@dataclass
class Clausula:
    id: str
    doc: str
    texto: str
    numero: str = ""
    secao: str = ""
    pagina: int | None = None
    bbox: list[float] | None = None
    local: str = ""  # planilhas: aba e linha
    confiavel: bool = True
    continua: list[int] = field(default_factory=list)
    ocr: float = 0  # confiança da leitura, de 0 a 100, quando o texto veio de imagem

    def onde(self) -> str:
        p = self.local or f"p. {self.pagina}" + "".join(f"–{x}" for x in self.continua[-1:])
        return f"{self.doc}, {p}" + (f", item {self.numero}" if self.numero else "")

    def citar(self, trecho: str | None = None) -> dict:
        return {
            "id": self.id, "documento": self.doc, "pagina": self.pagina, "local": self.local,
            "item": self.numero, "bbox": self.bbox, "trecho": trecho or self.texto[:400],
            **({"imagem": True} if self.ocr else {}),
        }  # fmt: skip


@dataclass
class Documento:
    nome: str
    tipo: str
    clausulas: list[Clausula] = field(default_factory=list)
    paginas: int = 0
    inseguras: dict[int, str] = field(default_factory=dict)
    erro: str = ""
    igual_a: str = ""
    assinaturas: list[str] = field(default_factory=list)  # datas das assinaturas digitais embutidas no PDF


def citacao_valida(trecho: str, c: Clausula, minimo: int = 12) -> bool:
    """O trecho existe, literalmente, na cláusula citada (a menos de caixa/acento/espaço)."""
    t = dobrar(trecho)
    return len(t) >= min(minimo, len(dobrar(c.texto))) and t in dobrar(c.texto)
