"""Re-paginación (Req. 29) y documentos rechazados (Req. 28)."""
from __future__ import annotations

import re
import uuid

from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from norma.analysis.mock_client import MockAnalyzer
from norma.config import Settings
from norma.container import build_container
from norma.core.diff_engine import diff, drop_reflow, hunk_char_limit, is_reflow
from norma.core.normalizer import Para
from norma.core.pipeline import reject_document

from .helpers import FixedRegistry, QueueConnector, make_pdf, simple_source

PBT = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
WORD = st.text(alphabet="abcdefgh", min_size=1, max_size=4)
PARA = st.lists(WORD, min_size=1, max_size=5).map(" ".join)


def _squash(t: str) -> str:
    return re.sub(r"\s+", "", t)


def _paras(texts: list[str]) -> list[Para]:
    return [Para(text=t, page=1 + i // 3) for i, t in enumerate(texts)]


# Feature: norma-clara, Property 22: El descarte de reflujo es un filtro exacto
@settings(max_examples=100, deadline=None)
@given(st.lists(PARA, max_size=12), st.lists(PARA, max_size=12))
def test_drop_reflow_is_exact_filter(a, b):
    hunks = diff(_paras(a), _paras(b))
    kept, dropped = drop_reflow(hunks)
    assert dropped == len(hunks) - len(kept)
    assert not any(is_reflow(h) for h in kept)
    # Orden y origen: cada Hunk conservado viene de un Hunk original, en el mismo orden,
    # y sus párrafos son una subsecuencia de los originales.
    originals = iter(hunks)
    for k in kept:
        o = next(h for h in originals if (h.v1_start, h.v2_start) == (k.v1_start, k.v2_start))
        it_r, it_a = iter(o.removed_paras), iter(o.added_paras)
        assert all(p in it_r for p in k.removed_paras)
        assert all(p in it_a for p in k.added_paras)
    # Todo Hunk que es reflujo por sí solo se descarta.
    assert not any(is_reflow(h) for h in hunks if h in kept)
    # Nunca oculta un cambio real: sin párrafos movidos, si no queda ningún Hunk,
    # el texto de ambos documentos es el mismo sin contar espacios.
    rem = {_squash(p) for h in hunks for p in h.removed_paras}
    add = {_squash(p) for h in hunks for p in h.added_paras}
    if not rem & add and not kept:
        assert _squash("".join(a)) == _squash("".join(b))


@st.composite
def repaginated(draw):
    """Mismo documento cortado distinto: párrafos partidos entre páginas y otros espacios."""
    n = draw(st.integers(min_value=1, max_value=10))
    # Palabras únicas por párrafo: ningún trozo coincide con otro párrafo.
    texts = [" ".join(f"{chr(97 + i)}{w}" for w in draw(st.lists(WORD, min_size=2, max_size=6))) for i in range(n)]

    def layout() -> list[Para]:
        out: list[Para] = []
        page = 1
        for t in texts:
            words = t.split(" ")
            if len(words) > 1 and draw(st.booleans()):
                cut = draw(st.integers(min_value=1, max_value=len(words) - 1))
                out.append(Para(" ".join(words[:cut]), page))
                page += 1
                out.append(Para(" ".join(words[cut:]), page))
            else:
                sep = draw(st.sampled_from([" ", "  ", "\n"]))
                out.append(Para(sep.join(words), page))
            if draw(st.booleans()):
                page += 1
        return out

    return layout(), layout()


# Feature: norma-clara, Property 23: Re-paginar un documento solo produce ruido
@settings(max_examples=100, deadline=None)
@given(repaginated())
def test_repagination_is_only_noise(pair):
    d1, d2 = pair
    kept, _ = drop_reflow(diff(d1, d2))
    assert kept == []


# Feature: norma-clara, Property 24: Regla de rechazo por caída de texto
@settings(max_examples=100)
@given(st.integers(min_value=1, max_value=10**7), st.integers(min_value=0, max_value=10**7))
def test_reject_document_rule(base, new):
    assert reject_document(new, base) == (new < 0.2 * base)
    assert reject_document(new, 0) is False


def _container(tmp_path, items):
    cfg = Settings(app_mode="local", bedrock_mode="mock", local_data_dir=str(tmp_path / uuid.uuid4().hex))
    c = build_container(cfg, connectors=FixedRegistry(QueueConnector(items)), analyzer=MockAnalyzer())
    sid = "src-" + uuid.uuid4().hex[:8]
    c.repo.put_source(simple_source(sid, "MANUAL"))
    return c, sid


LINES = st.lists(st.lists(WORD, min_size=3, max_size=6).map(" ".join), min_size=4, max_size=6)


@PBT
@given(st.lists(LINES, min_size=3, max_size=4), st.integers(min_value=0, max_value=100))
def test_rejected_document_keeps_base(tmp_path, pages, keep_pct):
    """Property 24 (parte del pipeline): la Versión_Base queda intacta."""
    v1 = make_pdf(pages)
    words = " ".join(" ".join(p) for p in pages)
    short = words[: len(words) * keep_pct // 1000]  # menos del 10% del texto
    v2 = make_pdf([[short]] if short.strip() else [[]])
    assume(v2 != v1)
    c, sid = _container(tmp_path, [v1, v2])
    c.pipeline.run(sid)
    before = c.repo.get_source(sid)
    res = c.pipeline.run(sid)
    after = c.repo.get_source(sid)
    assert res.outcome == "DOCUMENT_REJECTED"
    assert (after.last_sha256, after.latest_version_ts, after.latest_version_label) == (
        before.last_sha256,
        before.latest_version_ts,
        before.latest_version_label,
    )
    assert c.repo.list_events_by_type("NOISE") == [] and c.repo.list_events_by_type("CRITICAL") == []


def test_first_version_without_text_is_rejected(tmp_path):
    c, sid = _container(tmp_path, [make_pdf([[]])])
    res = c.pipeline.run(sid)
    assert res.outcome == "DOCUMENT_REJECTED"
    assert c.repo.get_source(sid).last_sha256 is None


def test_repaginated_pdf_is_noise_without_bedrock(tmp_path):
    lines = [f"Articulo {w} dispone que el plazo es de cinco dias habiles" for w in "abcdefghijkl"]
    v1 = make_pdf([lines[:4], lines[4:8], lines[8:]])
    v2 = make_pdf([lines[:5], lines[5:9], lines[9:]])
    analyzer = MockAnalyzer()
    c, sid = _container(tmp_path, [v1, v2])
    c.pipeline.analyzer = analyzer
    c.pipeline.run(sid)
    res = c.pipeline.run(sid)
    assert (res.outcome, res.stage_stopped) == ("NOISE", "STAGE_1_DIFF")
    assert analyzer.calls == 0


def test_hunk_char_limit_by_mode():
    assert hunk_char_limit("manual") == 24_000
    assert hunk_char_limit("scheduled") == hunk_char_limit("backfill") == 100_000
