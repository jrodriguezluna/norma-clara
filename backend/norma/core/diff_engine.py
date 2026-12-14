"""Diff determinístico a nivel de párrafo (Req. 6)."""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from difflib import SequenceMatcher

from .normalizer import Para

CONTEXT_PARAS = 2
MAX_HUNK_CHARS = 24_000  # ciclo manual (25 s)
MAX_HUNK_CHARS_LONG = 100_000  # vigilancia programada y Carga_Historica (120 s)


def hunk_char_limit(mode: str) -> int:
    """Límite de caracteres enviados a la Etapa 2 según el modo (Req. 6.6)."""
    return MAX_HUNK_CHARS if mode == "manual" else MAX_HUNK_CHARS_LONG


@dataclass(frozen=True)
class Hunk:
    removed_text: str
    added_text: str
    page_v1: int
    page_v2: int
    context_before: list[str] = field(default_factory=list)
    context_after: list[str] = field(default_factory=list)
    # Posición en los párrafos de v1 / v2 (para reconstrucción y auditoría)
    v1_start: int = 0
    v1_end: int = 0
    v2_start: int = 0
    v2_end: int = 0
    removed_paras: tuple[str, ...] = ()
    added_paras: tuple[str, ...] = ()

    @property
    def chars(self) -> int:
        return len(self.removed_text) + len(self.added_text)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["removed_paras"] = list(self.removed_paras)
        d["added_paras"] = list(self.added_paras)
        return d


def _page_at(paras: list[Para], start: int, end: int) -> int:
    if start < end:
        return paras[start].page
    if start > 0 and paras:
        return paras[start - 1].page
    if paras:
        return paras[0].page
    return 1


def diff(prev: list[Para], curr: list[Para]) -> list[Hunk]:
    """Hunks entre dos listas de párrafos normalizados."""
    a = [p.text for p in prev]
    b = [p.text for p in curr]
    sm = SequenceMatcher(None, a, b, autojunk=False)
    hunks: list[Hunk] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        removed = tuple(a[i1:i2])
        added = tuple(b[j1:j2])
        hunks.append(
            Hunk(
                removed_text="\n\n".join(removed),
                added_text="\n\n".join(added),
                page_v1=_page_at(prev, i1, i2),
                page_v2=_page_at(curr, j1, j2),
                context_before=b[max(0, j1 - CONTEXT_PARAS) : j1],
                context_after=b[j2 : j2 + CONTEXT_PARAS],
                v1_start=i1,
                v1_end=i2,
                v2_start=j1,
                v2_end=j2,
                removed_paras=removed,
                added_paras=added,
            )
        )
    return hunks


_WS_RE = re.compile(r"\s+")


def _squash(text: str) -> str:
    return _WS_RE.sub("", text)


def is_reflow(hunk: Hunk) -> bool:
    """El Hunk solo cambia espacios y cortes de línea, página o párrafo."""
    return _squash(hunk.removed_text) == _squash(hunk.added_text)


def _take_unmoved(paras: tuple[str, ...], budget: Counter[str]) -> list[str]:
    kept: list[str] = []
    for p in paras:
        k = _squash(p)
        if budget[k] > 0:
            budget[k] -= 1
        else:
            kept.append(p)
    return kept


REFLOW_GAP_PARAS = CONTEXT_PARAS  # párrafos iguales que pueden separar Hunks de un mismo reflujo


def _clusters(hunks: list[Hunk]) -> list[list[int]]:
    """Índices de Hunks vecinos separados por a lo más REFLOW_GAP_PARAS párrafos iguales."""
    groups: list[list[int]] = []
    for i, h in enumerate(hunks):
        if groups:
            prev = hunks[groups[-1][-1]]
            gap = h.v2_start - prev.v2_end
            if 0 <= gap <= REFLOW_GAP_PARAS and h.v1_start - prev.v1_end == gap:
                groups[-1].append(i)
                continue
        groups.append([i])
    return groups


def drop_reflow(hunks: list[Hunk]) -> tuple[list[Hunk], int]:
    """Descarta los Hunks_de_Reflujo (Req. 29).

    1. Un párrafo eliminado en un Hunk que aparece idéntico (sin contar espacios)
       como agregado en otro Hunk solo cambió de lugar, por ejemplo a la página
       siguiente: se quita de ambos lados.
    2. Hunks vecinos (separados por pocos párrafos iguales) cuyo texto conjunto,
       incluidos esos párrafos iguales, es el mismo en ambos lados sin contar
       espacios son un solo reflujo: el diff se ancló en un trozo repetido.
    3. Si lo que queda de un Hunk es igual en ambos lados sin contar espacios,
       se descarta. Si no, se conserva solo lo que queda.

    `diff` no cambia: este paso es aparte y no participa del round trip.
    """
    removed = Counter(_squash(p) for h in hunks for p in h.removed_paras)
    added = Counter(_squash(p) for h in hunks for p in h.added_paras)
    moved = removed & added
    budget_removed, budget_added = Counter(moved), Counter(moved)
    residual = [
        (_take_unmoved(h.removed_paras, budget_removed), _take_unmoved(h.added_paras, budget_added))
        for h in hunks
    ]
    dropped: set[int] = set()
    for group in _clusters(hunks):
        if len(group) < 2:
            continue
        rem_parts: list[str] = []
        add_parts: list[str] = []
        for pos, i in enumerate(group):
            rem_parts.extend(residual[i][0])
            add_parts.extend(residual[i][1])
            if pos + 1 < len(group):
                gap = hunks[group[pos + 1]].v2_start - hunks[i].v2_end
                shared = hunks[i].context_after[:gap]  # párrafos iguales en ambos lados
                rem_parts.extend(shared)
                add_parts.extend(shared)
        if _squash("".join(rem_parts)) == _squash("".join(add_parts)):
            dropped.update(group)
    kept: list[Hunk] = []
    for i, h in enumerate(hunks):
        rem, add = residual[i]
        if i in dropped or _squash("".join(rem)) == _squash("".join(add)):
            continue
        if len(rem) == len(h.removed_paras) and len(add) == len(h.added_paras):
            kept.append(h)
        else:
            kept.append(
                replace(
                    h,
                    removed_text="\n\n".join(rem),
                    added_text="\n\n".join(add),
                    removed_paras=tuple(rem),
                    added_paras=tuple(add),
                )
            )
    return kept, len(hunks) - len(kept)


def apply_hunks(prev_texts: list[str], hunks: list[Hunk]) -> list[str]:
    """Reconstruye v2 aplicando los hunks sobre v1 (round trip)."""
    out: list[str] = []
    pos = 0
    for h in sorted(hunks, key=lambda h: h.v1_start):
        out.extend(prev_texts[pos : h.v1_start])
        out.extend(h.added_paras)
        pos = h.v1_end
    out.extend(prev_texts[pos:])
    return out


def truncate_hunks(hunks: list[Hunk], limit: int = MAX_HUNK_CHARS) -> tuple[list[Hunk], bool]:
    """Prefijo de hunks que cabe en `limit` caracteres (Req. 6.6).

    Si ni siquiera el primero cabe, se envía ese hunk recortado al límite.
    """
    sent: list[Hunk] = []
    total = 0
    for h in hunks:
        if total + h.chars > limit:
            break
        sent.append(h)
        total += h.chars
    if not sent and hunks:
        h = hunks[0]
        removed = h.removed_text[:limit]
        added = h.added_text[: max(0, limit - len(removed))]
        sent = [replace(h, removed_text=removed, added_text=added)]
        return sent, True
    return sent, len(sent) < len(hunks)


def token_reduction_pct(sent_chars: int, total_chars: int) -> float:
    """`100 × (1 − enviados / total)` redondeado a un decimal y acotado a [0, 100]."""
    if total_chars <= 0:
        return 0.0
    value = round(100 * (1 - sent_chars / total_chars), 1)
    return max(0.0, min(100.0, value))


def diff_key(source_id: str, v1_ts: str, v2_ts: str) -> str:
    return f"diffs/{source_id}/{v1_ts}_vs_{v2_ts}.json"


def hunks_to_json(hunks: list[Hunk], truncated: bool, reduction: float) -> bytes:
    return json.dumps(
        {
            "hunks": [h.to_dict() for h in hunks],
            "hunks_truncated": truncated,
            "token_reduction_pct": reduction,
        },
        ensure_ascii=False,
    ).encode("utf-8")
