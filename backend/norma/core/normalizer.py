"""Normalizador y limpieza estructural (Req. 5)."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

# Espacios de ancho cero, guion suave, marcas y controles de dirección, BOM.
INVISIBLE_CHARS = frozenset(
    "\u00ad\u061c\u180e\u200b\u200c\u200d\u200e\u200f\u2060\u2061\u2062\u2063\u2064"
    "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"
)
_INVISIBLE_RE = re.compile("[" + "".join(sorted(INVISIBLE_CHARS)) + "]")
# Saltos de línea alternativos que str.splitlines() reconoce.
_LINEBREAK_RE = re.compile("\r\n|[\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]")
# Cualquier espacio horizontal (incluye NBSP y espacios tipográficos) y controles.
_HSPACE_RE = re.compile(r"[^\S\n]+|[\x00-\x08\x0e-\x1b\x1f\x7f]+")
_HYPHEN_BREAK_RE = re.compile(r"(?<=\w)-\n(?=\w)")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_DIGITS_RE = re.compile(r"\d+")
_PAGINATION_RE = re.compile(
    r"^\s*(p[áa]g(?:ina)?\.?|pag\.?)\s*\d+\s*(?:de|/)\s*\d+\s*$", re.IGNORECASE
)

REPEATED_LINE_RATIO = 0.70
MIN_PAGES_FOR_REPEATED = 3


@dataclass(frozen=True)
class Para:
    text: str
    page: int  # 1-based, página de origen (Req. 5.7)


def _clean_once(text: str) -> str:
    t = unicodedata.normalize("NFC", text)
    t = _INVISIBLE_RE.sub("", t)
    t = _LINEBREAK_RE.sub("\n", t)
    t = _HSPACE_RE.sub(" ", t)
    t = "\n".join(line.strip(" ") for line in t.split("\n"))
    t = _HYPHEN_BREAK_RE.sub("", t)
    t = _MULTI_BLANK_RE.sub("\n\n", t)
    t = t.strip("\n")
    return unicodedata.normalize("NFC", t)


def normalize_page(text: str) -> str:
    """NFC, sin invisibles, guiones de corte unidos y espacios colapsados.

    Conserva los saltos de línea (necesarios para detectar encabezados y pies).
    Es idempotente (Req. 5.6): se itera hasta un punto fijo, que en la práctica
    se alcanza en una o dos pasadas.
    """
    prev = text
    for _ in range(8):
        cur = _clean_once(prev)
        if cur == prev:
            return cur
        prev = cur
    return prev


def flatten(text: str) -> str:
    """Texto normalizado en una sola línea (para comparar citas)."""
    t = normalize_page(text)
    return re.sub(r"\s+", " ", t).strip()


def _line_key(line: str) -> str:
    return _DIGITS_RE.sub("#", line)


def is_pagination_line(line: str) -> bool:
    return bool(_PAGINATION_RE.match(line))


def repeated_line_keys(normalized_pages: list[str]) -> set[str]:
    """Claves de líneas que aparecen en más del 70% de las páginas (Req. 5.4, 5.8)."""
    n = len(normalized_pages)
    if n < MIN_PAGES_FOR_REPEATED:
        return set()
    counts: Counter[str] = Counter()
    for page in normalized_pages:
        keys = {_line_key(line) for line in page.split("\n") if line.strip()}
        counts.update(keys)
    return {k for k, c in counts.items() if c / n > REPEATED_LINE_RATIO}


def comparable_paragraphs(pages: list[str]) -> list[Para]:
    """Párrafos comparables del documento, con su página de origen.

    `pages` es la lista de textos crudos por página (página 1 en el índice 0).
    Un párrafo es un grupo de líneas consecutivas no vacías; sus líneas se unen
    con un espacio.
    """
    normalized = [normalize_page(p) for p in pages]
    repeated = repeated_line_keys(normalized)
    out: list[Para] = []
    for idx, page in enumerate(normalized, start=1):
        current: list[str] = []

        def flush() -> None:
            if current:
                text = " ".join(current).strip()
                if text:
                    out.append(Para(text=text, page=idx))
                current.clear()

        for line in page.split("\n"):
            if not line.strip():
                flush()
                continue
            if is_pagination_line(line) or _line_key(line) in repeated:
                continue
            current.append(line)
        flush()
    return out


def page_texts(paragraphs: list[Para], page_count: int) -> dict[int, str]:
    """Texto comparable aplanado por página (lo que verifica el guardrail)."""
    buckets: dict[int, list[str]] = {i: [] for i in range(1, page_count + 1)}
    for p in paragraphs:
        buckets.setdefault(p.page, []).append(p.text)
    return {k: " ".join(v) for k, v in buckets.items()}


def full_text(paragraphs: list[Para]) -> str:
    return " ".join(p.text for p in paragraphs)
