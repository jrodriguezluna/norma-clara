from hypothesis import given, settings
from hypothesis import strategies as st

from norma.adapters.local.ocr import StubOcr
from norma.core.extractor import OCR_PAGE_LIMIT, OCR_WARNING, extract, pages_needing_ocr

from .helpers import SAMPLES, make_pdf


# Feature: norma-clara, Property 14: Decisión de OCR
@settings(max_examples=100)
@given(st.lists(st.integers(min_value=0, max_value=400), min_size=1, max_size=40))
def test_ocr_decision(counts):
    marked, warning = pages_needing_ocr(counts)
    avg = sum(counts) / len(counts)
    if avg >= 100:
        assert marked == [] and warning is None
    else:
        expected = [i for i, c in enumerate(counts) if c < 100]
        assert marked == expected[:OCR_PAGE_LIMIT]
        assert (warning == OCR_WARNING) == (len(expected) > OCR_PAGE_LIMIT)
    # ocr_used ⇔ al menos una página marcada
    assert bool(marked) == (avg < 100 and any(c < 100 for c in counts))


def test_extract_real_pdf_keeps_page_numbers():
    data = (SAMPLES / "case_1_no_change" / "v1_official.pdf").read_bytes()
    ex = extract(data, StubOcr())
    assert ex.page_count == 10
    assert [p.page_number for p in ex.pages] == list(range(1, 11))
    assert not ex.ocr_used
    assert "Servicio Nacional de Aduanas" in ex.pages[0].text


def test_extract_uses_ocr_on_sparse_pages():
    ocr = StubOcr()
    data = make_pdf([["a"], ["b"], ["c"]])
    ex = extract(data, ocr)
    assert ex.ocr_used is True
    assert ocr.calls == 3
    assert all(p.ocr for p in ex.pages)


def test_extract_ocr_page_limit_warning():
    ocr = StubOcr()
    ex = extract(make_pdf([["x"]] * 17), ocr)
    assert ocr.calls == OCR_PAGE_LIMIT
    assert ex.ocr_warning == OCR_WARNING


def test_extraction_json_round_trip():
    ex = extract(make_pdf([["uno dos tres"] * 3]), None)
    from norma.core.extractor import Extraction

    again = Extraction.from_json(ex.to_json())
    assert again.texts == ex.texts and again.page_count == ex.page_count
