from hypothesis import given, settings
from hypothesis import strategies as st

from norma.core.diff_engine import (
    MAX_HUNK_CHARS,
    Hunk,
    apply_hunks,
    diff,
    token_reduction_pct,
    truncate_hunks,
)
from norma.core.normalizer import Para

TEXTS = st.sampled_from(["alfa", "beta", "gamma", "delta", "épsilon", "zeta", "eta", "theta"])
DOC = st.lists(st.tuples(TEXTS, st.integers(min_value=1, max_value=5)), max_size=25).map(
    lambda items: [Para(text=t, page=p) for t, p in sorted(items, key=lambda x: x[1])]
)


# Feature: norma-clara, Property 5: El diff de un documento consigo mismo es vacío
@settings(max_examples=100)
@given(DOC)
def test_diff_with_itself_is_empty(doc):
    assert diff(doc, doc) == []


# Feature: norma-clara, Property 6: Reconstrucción por hunks (round trip)
@settings(max_examples=100)
@given(DOC, DOC)
def test_hunks_round_trip(a, b):
    hunks = diff(a, b)
    a_texts, b_texts = [p.text for p in a], [p.text for p in b]
    assert apply_hunks(a_texts, hunks) == b_texts
    for h in hunks:
        assert list(h.removed_paras) == a_texts[h.v1_start : h.v1_end]
        assert list(h.added_paras) == b_texts[h.v2_start : h.v2_end]
        assert h.removed_text == "\n\n".join(h.removed_paras)
        assert h.added_text == "\n\n".join(h.added_paras)
        assert len(h.context_before) <= 2 and len(h.context_after) <= 2
        assert h.context_before == b_texts[max(0, h.v2_start - 2) : h.v2_start]
        assert h.context_after == b_texts[h.v2_end : h.v2_end + 2]


# Feature: norma-clara, Property 7: token_reduction_pct está acotado y es exacto
@settings(max_examples=100)
@given(st.integers(min_value=0, max_value=10_000), st.integers(min_value=1, max_value=10_000))
def test_token_reduction_pct(sent, total):
    value = token_reduction_pct(sent, total)
    assert 0.0 <= value <= 100.0
    assert value == max(0.0, min(100.0, round(100 * (1 - sent / total), 1)))


def _hunk(n: int) -> Hunk:
    return Hunk(removed_text="r" * (n // 2), added_text="a" * (n - n // 2), page_v1=1, page_v2=1)


# Feature: norma-clara, Property 8: Truncado de hunks es un prefijo acotado
@settings(max_examples=100)
@given(st.lists(st.integers(min_value=1, max_value=15_000), max_size=12))
def test_truncation_is_bounded_prefix(sizes):
    hunks = [_hunk(n) for n in sizes]
    sent, truncated = truncate_hunks(hunks)
    assert sum(h.chars for h in sent) <= MAX_HUNK_CHARS
    if hunks and hunks[0].chars > MAX_HUNK_CHARS:
        assert len(sent) == 1 and truncated
    else:
        assert sent == hunks[: len(sent)]
        assert truncated == (len(sent) < len(hunks))


def test_hunk_pages_track_origin():
    a = [Para("uno", 1), Para("dos", 2), Para("tres", 3)]
    b = [Para("uno", 1), Para("DOS", 2), Para("tres", 3)]
    (h,) = diff(a, b)
    assert (h.page_v1, h.page_v2) == (2, 2)
    assert h.removed_text == "dos" and h.added_text == "DOS"
    assert h.context_before == ["uno"] and h.context_after == ["tres"]
