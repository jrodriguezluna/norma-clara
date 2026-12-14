"""Pipeline completo sobre los PDFs reales de samples/ en BEDROCK_MODE=mock."""
import json
import sys
from pathlib import Path

from norma.analysis.mock_client import MockAnalyzer
from norma.core.extractor import Extraction
from norma.ingest import run_scheduled

from .helpers import SAMPLES, FailingAnalyzer, FixedRegistry, QueueConnector, simple_source

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def _twice(c, sid):
    first = c.pipeline.run(sid)
    second = c.pipeline.run(sid)
    return first, second


def test_initial_snapshot(seeded):
    res = seeded.pipeline.run("demo-case-3")
    assert (res.outcome, res.stage_stopped, res.version_label) == ("INITIAL_SNAPSHOT", "STAGE_0_HASH", "v1")
    src = seeded.repo.get_source("demo-case-3")
    assert src.current_status == "OK" and src.latest_version_label == "v1" and src.last_sha256
    version = seeded.repo.get_version("demo-case-3", src.latest_version_ts)
    assert version.pipeline_outcome == "INITIAL_SNAPSHOT" and version.page_count == 53
    parsed = Extraction.from_json(seeded.store.get(version.s3_parsed_key))
    assert parsed.page_count == 53
    assert seeded.repo.list_events_by_type("CRITICAL") == [] and seeded.repo.list_events_by_type("NOISE") == []


def test_case_1_no_change_stops_at_hash(seeded):
    _, res = _twice(seeded, "demo-case-1")
    assert (res.outcome, res.stage_stopped) == ("NO_CHANGE", "STAGE_0_HASH")
    assert res.event_id is None
    assert seeded.repo.get_source("demo-case-1").last_checked_at


def test_case_2_cosmetic_noise_stops_at_diff(seeded):
    _, res = _twice(seeded, "demo-case-2")
    assert (res.outcome, res.stage_stopped) == ("NOISE", "STAGE_1_DIFF")
    assert seeded.analyzer.inner.calls == 0
    src = seeded.repo.get_source("demo-case-2")
    assert src.current_status == "NOISE_FILTERED" and src.noise_discarded_count == 1
    assert src.latest_version_label == "v2"
    (event,) = seeded.repo.list_events_by_type("NOISE")
    assert event.event_id == res.event_id and "estructurales" in event.noise_reason
    version = seeded.repo.get_version("demo-case-2", event.v2_ts)
    assert version.pipeline_outcome == "COSMETIC_DISCARDED"


def test_case_3_critical_with_verified_citations(seeded):
    _, res = _twice(seeded, "demo-case-3")
    assert (res.outcome, res.stage_stopped) == ("CRITICAL", "STAGE_3_CRITICAL")
    assert res.token_reduction_pct > 85
    event = seeded.repo.get_event("demo-case-3", res.event_id)
    assert event.event_type == "CRITICAL" and len(event.changes) == 3
    assert all(ch.citation_verified and ch.verification_score == 100 for ch in event.changes)
    assert [a.status for a in event.proposed_actions] == ["PENDING_APPROVAL"] * 3
    assert not any(a.due_date_past for a in event.proposed_actions)
    src = seeded.repo.get_source("demo-case-3")
    assert src.current_status == "CRITICAL_CHANGE" and src.latest_critical_event_id == res.event_id
    diff_doc = json.loads(seeded.store.get(event.s3_diff_key))
    assert len(diff_doc["hunks"]) == 3
    assert [s["status"] for s in res.stages] == ["passed", "passed", "passed", "passed"]


def test_fetch_failed_keeps_source_intact(seeded):
    before = seeded.repo.get_source("manual-upload")
    res = seeded.pipeline.run("manual-upload")
    assert res.outcome == "FETCH_FAILED"
    assert seeded.repo.get_source("manual-upload") == before


def test_analysis_failed_then_successful_cycle(seeded):
    seeded.pipeline.run("demo-case-3")
    seeded.pipeline.analyzer = FailingAnalyzer()
    res = seeded.pipeline.run("demo-case-3")
    assert (res.outcome, res.stage_stopped) == ("ANALYSIS_FAILED", "STAGE_2_SEMANTIC")
    assert [s["status"] for s in res.stages][2] == "failed"
    src = seeded.repo.get_source("demo-case-3")
    assert src.latest_version_label == "v1" and src.current_status == "OK"

    seeded.pipeline.analyzer = MockAnalyzer()
    summary = run_scheduled(seeded)  # la vigilancia programada reintenta la Versión_Pendiente
    by_id = {r["source_id"]: r for r in summary["results"]}
    assert by_id["demo-case-3"]["outcome"] == "CRITICAL"
    assert summary["errors"] == 0
    src = seeded.repo.get_source("demo-case-3")
    assert src.latest_version_label == "v2" and src.current_status == "CRITICAL_CHANGE"
    assert seeded.repo.get_source("demo-case-3").demo_cursor == 2


def test_concurrent_update_creates_no_event(container):
    v1 = (SAMPLES / "case_3_critical_change" / "v1_official.pdf").read_bytes()
    v2 = (SAMPLES / "case_3_critical_change" / "v2_modified.pdf").read_bytes()
    state = {"n": 0}

    def interfere(source):
        state["n"] += 1
        if state["n"] == 2:  # otro ciclo actualiza la fuente durante el segundo ciclo
            container.repo.set_source_fields(source.source_id, {"last_sha256": "otro-ciclo"})

    container.pipeline.connectors = FixedRegistry(QueueConnector([v1, v2], on_fetch=interfere))
    container.repo.put_source(simple_source("race", "MANUAL"))
    container.pipeline.run("race")
    res = container.pipeline.run("race")
    assert res.outcome == "CONCURRENT_UPDATE" and res.event_id is None
    assert container.repo.list_events_by_type("CRITICAL") == []


def test_critical_status_not_overwritten_by_later_noise(container, tmp_path):
    from make_cosmetic_variant import make_variant

    case = SAMPLES / "case_3_critical_change"
    cosmetic = tmp_path / "v3_cosmetic.pdf"
    make_variant(case / "v2_modified.pdf", cosmetic)
    items = [(case / "v1_official.pdf").read_bytes(), (case / "v2_modified.pdf").read_bytes(), cosmetic.read_bytes()]
    container.pipeline.connectors = FixedRegistry(QueueConnector(items))
    container.repo.put_source(simple_source("crit", "MANUAL"))
    container.pipeline.run("crit")
    crit = container.pipeline.run("crit")
    noise = container.pipeline.run("crit")
    assert crit.outcome == "CRITICAL" and noise.outcome == "NOISE"
    src = container.repo.get_source("crit")
    assert src.current_status == "CRITICAL_CHANGE"
    assert src.latest_critical_event_id == crit.event_id and src.noise_discarded_count == 1
    assert src.latest_version_label == "v3"


def test_scheduled_run_continues_after_errors(seeded):
    class Boom:
        def for_source(self, source):
            if source.source_id == "demo-case-1":
                raise RuntimeError("fallo inesperado")
            return seeded.connectors.for_source(source)

    seeded.pipeline.connectors = Boom()
    summary = run_scheduled(seeded)
    assert summary["errors"] == 1 and summary["processed"] == 3  # MANUAL no se revisa sola


def test_scheduled_run_records_check_run_without_manual(seeded):
    """Req. 32.1: la Revision guarda el resultado de cada fuente, incluidas las NO_CHANGE."""
    run_scheduled(seeded)
    run_scheduled(seeded)
    runs = seeded.repo.list_check_runs()
    assert len(runs) == 2 and all(r.trigger == "SCHEDULED" for r in runs)
    assert {x.source_id for x in runs[0].results} == {"demo-case-1", "demo-case-2", "demo-case-3"}
    assert all(x.outcome == "NO_CHANGE" for x in runs[0].results)


def test_backfill_mode_creates_no_check_run(seeded):
    """Req. 32.3: el pipeline en modo backfill no registra Revisiones."""
    seeded.pipeline.run("demo-case-1", mode="backfill")
    assert seeded.repo.list_check_runs() == []
