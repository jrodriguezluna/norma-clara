from hypothesis import assume, given, settings
from hypothesis import strategies as st

from norma.core.citation_guardrail import THRESHOLD, numeric_tokens, score, verify
from norma.core.normalizer import flatten

WORD = st.text(alphabet="abcdefghijklmnopqrstuvwxyzáéíóúñ", min_size=1, max_size=9)
NUMBER = st.one_of(
    st.integers(min_value=0, max_value=99).map(lambda n: f"{n}%"),
    st.integers(min_value=1000, max_value=99_999_999).map(lambda n: f"{n:,}".replace(",", ".")),
    st.dates().map(lambda d: d.strftime("%d-%m-%Y")),
    st.integers(min_value=0, max_value=500).map(str),
)
PAGE_TEXT = st.lists(st.one_of(WORD, NUMBER), min_size=1, max_size=40).map(" ".join)


# Feature: norma-clara, Property 10: Puntaje de cita exacta y rango
@settings(max_examples=100)
@given(PAGE_TEXT, st.data())
def test_exact_substring_scores_100(page, data):
    flat = flatten(page)
    i = data.draw(st.integers(min_value=0, max_value=len(flat) - 1))
    j = data.draw(st.integers(min_value=i + 1, max_value=len(flat)))
    quote = flat[i:j]
    assume(flatten(quote))
    assert score(quote, page).score == 100


@settings(max_examples=100)
@given(st.text(max_size=120), st.text(max_size=300))
def test_score_range_and_empty(quote, page):
    s = score(quote, page).score
    assert 0 <= s <= 100
    assert score("", page).score == 0
    assert score("   ", page).score == 0
    assert score(quote, None).score == 0


# Feature: norma-clara, Property 11: Verificación exige ambas citas sobre el umbral
@settings(max_examples=100)
@given(PAGE_TEXT, PAGE_TEXT, st.text(max_size=80), st.text(max_size=80), st.booleans(), st.booleans())
def test_verified_iff_both_scores_pass(p1, p2, q1, q2, take1, take2):
    before = p1[: len(q1)] if take1 else q1
    after = p2[: len(q2)] if take2 else q2
    change = {
        "verbatim_before": before,
        "verbatim_after": after,
        "page_v1": 1,
        "page_v2": 1,
        "delta_type": "OTHER_OPERATIONAL",
    }
    v = verify(change, {1: p1}, {1: p2}, p1, p2)
    s1, s2 = score(before, p1).score, score(after, p2).score
    assert (v.score_before, v.score_after) == (s1, s2)
    assert v.citation_verified == (s1 >= THRESHOLD and s2 >= THRESHOLD)
    assert v.verification_score == min(s1, s2)


def test_missing_page_scores_zero():
    change = {"verbatim_before": "hola", "verbatim_after": "hola", "page_v1": 9, "page_v2": 1,
              "delta_type": "OTHER_OPERATIONAL"}
    v = verify(change, {1: "hola"}, {1: "hola"}, "hola", "hola")
    assert v.score_before == 0 and v.score_after == 100 and not v.citation_verified


# Feature: norma-clara, Property 18: Un número alterado nunca verifica
@settings(max_examples=100)
@given(
    st.lists(st.one_of(WORD, NUMBER), min_size=1, max_size=30),
    NUMBER,
    st.integers(min_value=0, max_value=10_000),
    st.data(),
)
def test_altered_number_never_verifies(items, number, replacement, data):
    pos = data.draw(st.integers(min_value=0, max_value=len(items)))
    items = items[:pos] + [number] + items[pos:]
    page = " ".join(items)
    start = data.draw(st.integers(min_value=0, max_value=pos))
    end = data.draw(st.integers(min_value=pos + 1, max_value=len(items)))
    new_number = f"{replacement}%" if number.endswith("%") else str(replacement)
    assume(new_number not in page)
    quote_items = items[start:end]
    quote_items[pos - start] = new_number
    altered = " ".join(quote_items)
    result = score(altered, page)
    assert result.score <= 91
    assert result.numeric_mismatch is True


def test_numeric_tokens():
    assert numeric_tokens("garantía del 5% y $10.000.000 al 20-12-2026 a las 10:30") == [
        "5%", "10.000.000", "20-12-2026", "10:30"
    ]


def test_five_vs_ten_percent_is_rejected():
    page = "presentar boleta de garantía equivalente al 5% del monto total del contrato"
    result = score("presentar boleta de garantía equivalente al 10% del monto total del contrato", page)
    assert result.numeric_mismatch and result.score <= 91


# Feature: norma-clara, Property 19: Lado vacío en cláusulas agregadas o eliminadas
@settings(max_examples=100)
@given(PAGE_TEXT, PAGE_TEXT, PAGE_TEXT, st.booleans())
def test_empty_side_rule(a, b, q, q_in_a):
    quote = a if q_in_a else q
    added = {"verbatim_before": "", "verbatim_after": quote, "page_v1": 1, "page_v2": 1,
             "delta_type": "NEW_REQUIREMENT_ADDED"}
    v = verify(added, {1: a}, {1: b}, a, b)
    assert (v.score_before == 100) == (flatten(quote) not in flatten(a))
    assert v.score_before in (0, 100)

    removed = {"verbatim_before": quote, "verbatim_after": "", "page_v1": 1, "page_v2": 1,
               "delta_type": "REQUIREMENT_REMOVED"}
    v2 = verify(removed, {1: a}, {1: b}, a, b)
    assert (v2.score_after == 100) == (flatten(quote) not in flatten(b))


# --- Página contigua (Req. 8.12) ------------------------------------------------

WORDS_A = st.text(alphabet="abcdefghij", min_size=2, max_size=8)
WORDS_B = st.text(alphabet="qrstuvwxyz", min_size=2, max_size=8)
ALTERED = "987654321"  # nunca aparece en las páginas generadas


def _change(quote: str, page: int = 1) -> dict:
    return {
        "verbatim_before": quote,
        "verbatim_after": quote,
        "page_v1": page,
        "page_v2": page,
        "delta_type": "OTHER_OPERATIONAL",
    }


# Feature: norma-clara, Property 10: Puntaje de cita exacta y rango (página contigua)
@settings(max_examples=100)
@given(st.lists(WORDS_A, min_size=4, max_size=30), st.data())
def test_quote_in_next_or_crossing_page_scores_100(words, data):
    """Una cita dentro de la página p+1, o que cruza el salto p|p+1, obtiene 100."""
    k = data.draw(st.integers(min_value=1, max_value=len(words) - 1))
    page1, page2 = " ".join(words[:k]), " ".join(words[k:])
    assume(page1 != page2)
    # dentro de p+1
    i = data.draw(st.integers(min_value=0, max_value=len(words) - k - 1))
    j = data.draw(st.integers(min_value=i + 1, max_value=len(words) - k))
    inside = " ".join(words[k + i : k + j])
    assume(score(inside, page1).score < 92)
    s = score(inside, page1, page2)
    assert s.score == 100 and s.page_offset == 1
    # cruza el salto
    a = data.draw(st.integers(min_value=0, max_value=k - 1))
    b = data.draw(st.integers(min_value=k + 1, max_value=len(words)))
    crossing = " ".join(words[a:b])
    assert score(crossing, page1, page2).score == 100
    pages = {1: page1, 2: page2}
    assert verify(_change(crossing), pages, pages, page1 + page2, page1 + page2).citation_verified


# Feature: norma-clara, Property 11: Verificación exige ambas citas sobre el umbral (página contigua)
@settings(max_examples=100)
@given(st.lists(WORDS_A, min_size=6, max_size=30), st.integers(min_value=0, max_value=25))
def test_altered_number_in_contiguous_page_does_not_verify(words, pos):
    """Un número alterado sigue sin verificar aunque el resto de la cita esté en la página contigua."""
    k = len(words) // 2
    page1, page2 = " ".join(words[:k]), " ".join(words[k:] + ["Plazo", "30"])
    original = " ".join(words[k:] + ["Plazo", "30"])
    altered = original.replace("30", ALTERED)
    s = score(altered, page1, page2)
    assert s.score <= 91 and s.numeric_mismatch
    pages = {1: page1, 2: page2}
    assert not verify(_change(altered), pages, pages, page1 + page2, page1 + page2).citation_verified


# Feature: norma-clara, Property 10: Puntaje de cita exacta y rango (páginas lejanas)
@settings(max_examples=100)
@given(
    st.lists(WORDS_A, min_size=3, max_size=15),
    st.lists(WORDS_A, min_size=3, max_size=15),
    st.lists(WORDS_B, min_size=4, max_size=15),
)
def test_quote_two_pages_away_does_not_verify(w1, w2, w3):
    """Una cita de la página p+2 no verifica cuando se cita la página p."""
    page1, page2, page3 = " ".join(w1), " ".join(w2), " ".join(w3)
    pages = {1: page1, 2: page2, 3: page3}
    assert score(page3, page1, page2).score < 92
    assert not verify(_change(page3, 1), pages, pages, " ".join(pages.values()), " ".join(pages.values())).citation_verified
    # la misma cita sí verifica si el modelo cita su página real
    assert verify(_change(page3, 3), pages, pages, "", "").citation_verified


def test_last_page_has_no_contiguous_page():
    assert score("hola mundo", "otra cosa", None).score < 92
    assert score("hola mundo", None, "hola mundo").score == 0
