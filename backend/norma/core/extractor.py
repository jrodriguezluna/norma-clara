"""Extractor de texto por página con OCR condicional (Req. 4)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import fitz  # PyMuPDF

from ..ports import OcrProvider

OCR_AVG_THRESHOLD = 100
OCR_PAGE_THRESHOLD = 100
OCR_PAGE_LIMIT = 15
OCR_WARNING = "OCR_PAGE_LIMIT"
RENDER_DPI = 150


@dataclass
class ExtractedPage:
    page_number: int
    text: str
    ocr: bool = False


@dataclass
class Extraction:
    pages: list[ExtractedPage]
    ocr_used: bool = False
    ocr_warning: str | None = None
    page_count: int = 0
    ocr_pages: list[int] = field(default_factory=list)

    @property
    def texts(self) -> list[str]:
        return [p.text for p in self.pages]

    def to_json(self) -> bytes:
        return json.dumps(
            {
                "page_count": self.page_count,
                "ocr_used": self.ocr_used,
                "ocr_warning": self.ocr_warning,
                "pages": [
                    {"page_number": p.page_number, "text": p.text, "ocr": p.ocr} for p in self.pages
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")

    @classmethod
    def from_json(cls, data: bytes) -> "Extraction":
        raw = json.loads(data)
        pages = [ExtractedPage(p["page_number"], p["text"], p.get("ocr", False)) for p in raw["pages"]]
        return cls(
            pages=pages,
            ocr_used=raw.get("ocr_used", False),
            ocr_warning=raw.get("ocr_warning"),
            page_count=raw.get("page_count", len(pages)),
            ocr_pages=[p.page_number for p in pages if p.ocr],
        )


def pages_needing_ocr(char_counts: list[int]) -> tuple[list[int], str | None]:
    """Índices (0-based) de páginas a enviar a OCR y advertencia opcional.

    Si el promedio de caracteres por página es < 100, se marcan las páginas con
    < 100 caracteres, como máximo las primeras 15 (Req. 4.3, 4.7).
    """
    if not char_counts:
        return [], None
    avg = sum(char_counts) / len(char_counts)
    if avg >= OCR_AVG_THRESHOLD:
        return [], None
    marked = [i for i, c in enumerate(char_counts) if c < OCR_PAGE_THRESHOLD]
    if len(marked) > OCR_PAGE_LIMIT:
        return marked[:OCR_PAGE_LIMIT], OCR_WARNING
    return marked, None


PARAGRAPH_GAP_RATIO = 0.9
SUPERSCRIPT_FLAG = 1  # bit de superíndice en los spans de PyMuPDF
_FOOTNOTE_MARK_RE = re.compile(r"\s*\d{1,4}\s*")


def is_footnote_mark(span: dict) -> bool:
    """Span en superíndice compuesto solo por dígitos: número de nota al pie.

    Las ediciones con notas (p. ej. el Código del Trabajo de la DT) renumeran
    todas las notas cuando se agrega una; sin esta regla cada llamada de nota
    aparece como un cambio (Req. 4.8).
    """
    return bool(span.get("flags", 0) & SUPERSCRIPT_FLAG) and bool(_FOOTNOTE_MARK_RE.fullmatch(span.get("text", "")))


def _blocks_without_marks(page: "fitz.Page") -> dict[int, str]:
    """Texto, sin llamadas de nota, de los bloques que tienen alguna (por número de bloque)."""
    out: dict[int, str] = {}
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        spans = [s for line in block["lines"] for s in line["spans"]]
        if not any(is_footnote_mark(s) for s in spans):
            continue
        lines = ["".join(s["text"] for s in line["spans"] if not is_footnote_mark(s)) for line in block["lines"]]
        out[block["number"]] = "\n".join(lines)
    return out


def _page_text(page: "fitz.Page") -> str:
    """Texto de la página a partir de bloques ordenados.

    Los bloques se unen con un salto de línea; si el espacio vertical entre dos
    bloques supera ~una línea de texto, se inserta una línea en blanco para
    marcar el cambio de párrafo. Los bloques con llamadas de nota al pie se
    reemplazan por su texto sin ellas; el resto queda igual que en modo `blocks`.
    """
    blocks = [b for b in page.get_text("blocks", sort=True) if len(b) > 6 and b[6] == 0]
    cleaned = _blocks_without_marks(page)
    out: list[str] = []
    prev = None
    for b in blocks:
        text = cleaned.get(b[5], b[4]).rstrip("\n")
        if prev is not None:
            n_lines = max(1, prev[4].rstrip("\n").count("\n") + 1)
            line_h = max(1.0, (prev[3] - prev[1]) / n_lines)
            gap = b[1] - prev[3]
            out.append("\n\n" if gap > PARAGRAPH_GAP_RATIO * line_h else "\n")
        out.append(text)
        prev = b
    return "".join(out)


def extract(pdf: bytes, ocr: OcrProvider | None = None) -> Extraction:
    """Extrae `(page_number, text)` con PyMuPDF en modo `blocks` ordenado."""
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        pages = [ExtractedPage(i + 1, _page_text(p)) for i, p in enumerate(doc)]
        counts = [len(p.text.strip()) for p in pages]
        marked, warning = pages_needing_ocr(counts)
        if marked and ocr is not None:
            for idx in marked:
                png = doc[idx].get_pixmap(dpi=RENDER_DPI).tobytes("png")
                pages[idx].text = ocr.ocr_page(png, fallback_text=pages[idx].text)
                pages[idx].ocr = True
        used = bool(marked) and ocr is not None
        return Extraction(
            pages=pages,
            ocr_used=used,
            ocr_warning=warning if used else None,
            page_count=len(pages),
            ocr_pages=[i + 1 for i in marked] if used else [],
        )
    finally:
        doc.close()


def parsed_key(source_id: str, version_ts: str) -> str:
    return f"parsed/{source_id}/{version_ts}.json"


def raw_key(source_id: str, version_ts: str) -> str:
    return f"raw/{source_id}/{version_ts}.pdf"


def is_pdf(data: bytes) -> bool:
    return data[:4] == b"%PDF"
