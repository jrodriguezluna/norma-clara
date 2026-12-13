"""Guardrail determinístico de citas (Req. 8)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

from .normalizer import flatten

THRESHOLD = 92
NUMERIC_MISMATCH_CAP = 91
NUMERIC_TOKEN_RE = re.compile(r"\d+(?:[.,/:-]\d+)*%?")


@dataclass(frozen=True)
class QuoteScore:
    score: float
    numeric_mismatch: bool = False


@dataclass(frozen=True)
class Verification:
    citation_verified: bool
    score_before: float
    score_after: float
    numeric_mismatch_before: bool
    numeric_mismatch_after: bool

    @property
    def verification_score(self) -> float:
        return min(self.score_before, self.score_after)

    @property
    def numeric_mismatch(self) -> bool:
        return self.numeric_mismatch_before or self.numeric_mismatch_after


def numeric_tokens(text: str) -> list[str]:
    return NUMERIC_TOKEN_RE.findall(text)


def score(quote: str, page_text: str | None) -> QuoteScore:
    """Puntaje 0..100 de una cita contra el texto de su página."""
    if page_text is None:
        return QuoteScore(0.0)
    q = flatten(quote)
    p = flatten(page_text)
    if not q or not p:
        return QuoteScore(0.0)
    if q in p:
        return QuoteScore(100.0)
    alignment = fuzz.partial_ratio_alignment(q, p)
    if alignment is None:
        return QuoteScore(0.0)
    value = round(float(alignment.score), 1)
    tokens = numeric_tokens(q)
    if tokens:
        if len(q) <= len(p):
            window = p[alignment.dest_start : alignment.dest_end]
        else:  # rapidfuzz alinea la página dentro de la cita
            window = p
        window_tokens = set(numeric_tokens(window))
        if any(t not in window_tokens for t in tokens):
            return QuoteScore(min(value, NUMERIC_MISMATCH_CAP), numeric_mismatch=True)
    return QuoteScore(min(value, 100.0))


def _empty_side_score(other_quote: str, opposite_full_text: str) -> QuoteScore:
    other = flatten(other_quote)
    if not other:
        return QuoteScore(0.0)
    return QuoteScore(0.0 if other in flatten(opposite_full_text) else 100.0)


def verify(
    change: dict,
    v1_pages: dict[int, str],
    v2_pages: dict[int, str],
    v1_full: str,
    v2_full: str,
) -> Verification:
    """Verifica ambas citas de un cambio con umbral 92 (Req. 8.5, 8.11)."""
    before = change.get("verbatim_before") or ""
    after = change.get("verbatim_after") or ""
    delta = change.get("delta_type")

    if delta == "NEW_REQUIREMENT_ADDED" and not flatten(before):
        sb = _empty_side_score(after, v1_full)
    else:
        sb = score(before, v1_pages.get(int(change.get("page_v1", 0))))

    if delta == "REQUIREMENT_REMOVED" and not flatten(after):
        sa = _empty_side_score(before, v2_full)
    else:
        sa = score(after, v2_pages.get(int(change.get("page_v2", 0))))

    return Verification(
        citation_verified=sb.score >= THRESHOLD and sa.score >= THRESHOLD,
        score_before=sb.score,
        score_after=sa.score,
        numeric_mismatch_before=sb.numeric_mismatch,
        numeric_mismatch_after=sa.numeric_mismatch,
    )
