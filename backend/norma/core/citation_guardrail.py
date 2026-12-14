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
    # 0 = la cita se verificó en la página citada (o cruzando hacia la siguiente);
    # 1 = se verificó solo en la página siguiente (Req. 8.12).
    page_offset: int = 0


@dataclass(frozen=True)
class Verification:
    citation_verified: bool
    score_before: float
    score_after: float
    numeric_mismatch_before: bool
    numeric_mismatch_after: bool
    page_offset_before: int = 0
    page_offset_after: int = 0

    @property
    def verification_score(self) -> float:
        return min(self.score_before, self.score_after)

    @property
    def numeric_mismatch(self) -> bool:
        return self.numeric_mismatch_before or self.numeric_mismatch_after


def numeric_tokens(text: str) -> list[str]:
    return NUMERIC_TOKEN_RE.findall(text)


def _score_window(q: str, p: str) -> QuoteScore:
    """Puntaje de una cita ya aplanada contra una ventana de texto ya aplanada."""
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


def score(quote: str, page_text: str | None, next_page_text: str | None = None) -> QuoteScore:
    """Puntaje 0..100 de una cita contra la página citada y, si existe, la siguiente.

    Un Hunk largo empieza en una página y sigue en la otra, y el modelo suele citar
    la página donde empieza. Se prueban tres ventanas: la página citada, la
    siguiente y la concatenación de ambas (texto que cruza el salto). No se mira
    ninguna otra página. El umbral y el tope por Token_Numerico son los mismos de
    siempre en cada ventana (Req. 8.12).
    """
    if page_text is None:
        return QuoteScore(0.0)
    q = flatten(quote)
    p = flatten(page_text)
    if not q or not p:
        return QuoteScore(0.0)
    first = _score_window(q, p)
    if first.score >= 100.0 or next_page_text is None:
        return first
    n = flatten(next_page_text)
    if not n:
        return first
    # (puntaje, página efectiva respecto de la citada). La concatenación cruza el salto
    # y empieza en la página citada. El orden de la lista desempata: página citada,
    # siguiente, concatenación.
    candidates = [
        (first, 0),
        (_score_window(q, n), 1),
        (_score_window(q, f"{p} {n}"), 0),
    ]
    best_i = max(
        range(len(candidates)),
        key=lambda i: (candidates[i][0].score, not candidates[i][0].numeric_mismatch, -i),
    )
    best, offset = candidates[best_i]
    return QuoteScore(best.score, best.numeric_mismatch, offset)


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
        p1 = int(change.get("page_v1", 0))
        sb = score(before, v1_pages.get(p1), v1_pages.get(p1 + 1))

    if delta == "REQUIREMENT_REMOVED" and not flatten(after):
        sa = _empty_side_score(before, v2_full)
    else:
        p2 = int(change.get("page_v2", 0))
        sa = score(after, v2_pages.get(p2), v2_pages.get(p2 + 1))

    return Verification(
        citation_verified=sb.score >= THRESHOLD and sa.score >= THRESHOLD,
        score_before=sb.score,
        score_after=sa.score,
        numeric_mismatch_before=sb.numeric_mismatch,
        numeric_mismatch_after=sa.numeric_mismatch,
        page_offset_before=sb.page_offset,
        page_offset_after=sa.page_offset,
    )
