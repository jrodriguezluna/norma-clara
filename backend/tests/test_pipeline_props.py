import uuid

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from norma.analysis.mock_client import MockAnalyzer
from norma.config import Settings
from norma.container import build_container
from norma.models import next_version_label

from .helpers import FailingAnalyzer, FixedRegistry, QueueConnector, SpyExtractor, make_pdf, simple_source

WORD = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=2, max_size=9)
LINE = st.lists(WORD, min_size=2, max_size=7).map(" ".join)
PAGES = st.lists(st.lists(LINE, min_size=1, max_size=4), min_size=3, max_size=4)
PBT = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])


def _setup(tmp_path, items, analyzer=None):
    cfg = Settings(app_mode="local", bedrock_mode="mock", local_data_dir=str(tmp_path / uuid.uuid4().hex))
    conn = QueueConnector(items)
    c = build_container(cfg, connectors=FixedRegistry(conn), analyzer=analyzer or MockAnalyzer())
    spy = SpyExtractor()
    c.pipeline.extractor = spy
    sid = "src-" + uuid.uuid4().hex[:8]
    c.repo.put_source(simple_source(sid, "MANUAL"))
    return c, sid, spy


# Feature: norma-clara, Property 12: Identidad de bytes corta en la Etapa 0
@PBT
@given(PAGES)
def test_identical_bytes_stop_at_stage_0(tmp_path, pages):
    pdf = make_pdf(pages)
    analyzer = MockAnalyzer()
    c, sid, spy = _setup(tmp_path, [pdf, pdf], analyzer)
    assert c.pipeline.run(sid).outcome == "INITIAL_SNAPSHOT"
    spy.calls = 0
    res = c.pipeline.run(sid)
    assert (res.outcome, res.stage_stopped) == ("NO_CHANGE", "STAGE_0_HASH")
    assert spy.calls == 0 and analyzer.calls == 0


# Feature: norma-clara, Property 13: Etiqueta de versión siguiente
@settings(max_examples=100)
@given(st.integers(min_value=1, max_value=10**6))
def test_next_version_label(n):
    assert next_version_label(f"v{n}") == f"v{n + 1}"
    assert next_version_label(None) == "v1"


# Feature: norma-clara, Property 9: Cambio cosmético (pie variable) se corta en la Etapa 1 sin Bedrock
@PBT
@given(PAGES, st.integers(min_value=1, max_value=28), st.integers(min_value=1, max_value=28))
def test_cosmetic_footer_change_stops_at_stage_1(tmp_path, pages, day1, day2):
    v1 = make_pdf(pages, footer=f"Impreso el {day1:02d}-11-2026 10:00 - pág. {{n}}")
    v2 = make_pdf(pages, footer=f"Impreso el {day2:02d}-12-2026 18:30 - pág. {{n}}")
    analyzer = MockAnalyzer()
    c, sid, _ = _setup(tmp_path, [v1, v2], analyzer)
    c.pipeline.run(sid)
    res = c.pipeline.run(sid)
    assert (res.outcome, res.stage_stopped) == ("NOISE", "STAGE_1_DIFF")
    assert analyzer.calls == 0


# Feature: norma-clara, Property 21: Un análisis fallido no avanza la Versión_Base
@PBT
@given(PAGES, LINE)
def test_failed_analysis_does_not_advance_base(tmp_path, pages, extra):
    v1 = make_pdf(pages)
    changed = [list(p) for p in pages]
    changed[-1].append("clausula nueva " + extra)
    v2 = make_pdf(changed)
    failing = FailingAnalyzer()
    c, sid, _ = _setup(tmp_path, [v1, v2, v2], failing)
    c.pipeline.run(sid)
    before = c.repo.get_source(sid)
    res = c.pipeline.run(sid)
    assert res.outcome == "ANALYSIS_FAILED"
    after = c.repo.get_source(sid)
    for f in ("last_sha256", "latest_version_ts", "latest_version_label"):
        assert getattr(after, f) == getattr(before, f)
    versions = c.repo.list_versions(sid)
    assert [v.pipeline_outcome for v in versions] == ["INITIAL_SNAPSHOT", "ANALYSIS_FAILED"]
    pending_ts = versions[1].version_ts

    c.pipeline.analyzer = MockAnalyzer()
    res2 = c.pipeline.run(sid, mode="scheduled")
    assert res2.outcome in ("NOISE", "CRITICAL")
    versions = c.repo.list_versions(sid)
    assert len(versions) == 2 and versions[1].version_ts == pending_ts
    assert c.repo.get_source(sid).latest_version_ts == pending_ts
