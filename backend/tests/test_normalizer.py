import re
import unicodedata

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from norma.core.normalizer import (
    INVISIBLE_CHARS,
    comparable_paragraphs,
    is_pagination_line,
    normalize_page,
)

WORD = st.text(alphabet="abcdefghijklmnopqrstuvwxyzáéíóúñ", min_size=1, max_size=10)
LINE = st.lists(WORD, min_size=1, max_size=8).map(" ".join)
PARAGRAPH = st.lists(LINE, min_size=1, max_size=3).map("\n".join)
PAGE = st.lists(PARAGRAPH, min_size=1, max_size=5).map("\n\n".join)
NOISY_TEXT = st.lists(
    st.one_of(
        st.text(max_size=8),
        st.sampled_from(sorted(INVISIBLE_CHARS) + ["  ", "\t", "\n", "-\n", "\u00a0", "e\u0301", "\r\n"]),
    ),
    max_size=30,
).map("".join)


# Feature: norma-clara, Property 1: Idempotencia de normalización
@settings(max_examples=100)
@given(NOISY_TEXT)
def test_normalization_is_idempotent(text):
    once = normalize_page(text)
    assert normalize_page(once) == once


# Feature: norma-clara, Property 2: Normalización produce NFC sin invisibles
@settings(max_examples=100)
@given(NOISY_TEXT)
def test_normalization_nfc_without_invisibles(text):
    out = normalize_page(text)
    assert unicodedata.is_normalized("NFC", out)
    assert not any(ch in INVISIBLE_CHARS for ch in out)
    assert "  " not in out


def test_hyphenated_words_are_joined():
    assert normalize_page("regla-\nmento   vigente") == "reglamento vigente"


# Feature: norma-clara, Property 3: Cada párrafo comparable conserva una página válida
@settings(max_examples=100)
@given(st.lists(PAGE, min_size=1, max_size=6))
def test_paragraph_pages_are_valid(pages):
    paras = comparable_paragraphs(pages)
    assert all(1 <= p.page <= len(pages) for p in paras)


# Feature: norma-clara, Property 4: Encabezados y pies repetidos no afectan el texto comparable
@settings(max_examples=100)
@given(st.lists(PAGE, min_size=3, max_size=6), st.booleans(), st.integers(min_value=1, max_value=999))
def test_repeated_headers_and_footers_are_ignored(pages, as_header, copy_no):
    total = len(pages)
    decorated = []
    for n, page in enumerate(pages, start=1):
        line = f"COPIA OFICIAL ZQX N {copy_no + n}"
        pagination = f"Página {n} de {total}"
        body = f"{line}\n\n{page}" if as_header else f"{page}\n\n{line}"
        decorated.append(f"{body}\n{pagination}")
    assert comparable_paragraphs(decorated) == comparable_paragraphs(pages)


def test_pagination_patterns():
    assert is_pagination_line("Página 3 de 10")
    assert is_pagination_line("pagina 1 / 2")
    assert not is_pagination_line("Página web del Servicio")


# Feature: norma-clara, Property 20: Documentos cortos conservan todo su contenido
@settings(max_examples=100)
@given(st.lists(st.text(max_size=150), min_size=1, max_size=2))
def test_short_documents_keep_all_content(pages):
    for page in pages:
        assume(not any(is_pagination_line(line) for line in normalize_page(page).split("\n")))

    def squash(s: str) -> str:
        return re.sub(r"\s", "", s)

    paras = comparable_paragraphs(pages)
    assert squash("".join(p.text for p in paras)) == squash("".join(normalize_page(p) for p in pages))
