"""Recorrido del Proceso (Req. 40)."""
from __future__ import annotations

import itertools
import uuid

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.analysis.mock_client import MockAnalyzer
from norma.api.app import create_app
from norma.config import Settings
from norma.container import build_container, compute_label
from norma.core.trace import TRACE_STEPS, Trace, services
from norma.models import Event, TraceStep
from norma.ports import FetchResult

from .helpers import FailingAnalyzer, FixedRegistry, QueueConnector, make_pdf, simple_source

WORD = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=2, max_size=9)
LINE = st.lists(WORD, min_size=2, max_size=7).map(" ".join)
PAGES = st.lists(st.lists(LINE, min_size=1, max_size=3), min_size=2, max_size=3)
PBT = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
SCENARIOS = ("identical", "cosmetic", "critical", "failed")


class FakeClock:
    """Reloj que avanza una cantidad distinta en cada lectura."""

    def __init__(self, steps: list[float]) -> None:
        self._steps = itertools.cycle(steps)
        self.now = 1000.0

    def __call__(self) -> float:
        self.now += next(self._steps)
        return self.now


def _pdfs(pages, scenario, extra):
    v1 = make_pdf(pages, footer="pág. {n} - 01-11-2026")
    if scenario == "identical":
        return [v1, v1]
    if scenario == "cosmetic":
        return [v1, make_pdf(pages, footer="pág. {n} - 02-12-2026")]
    changed = [list(p) for p in pages]
    changed[-1].append("clausula nueva " + extra)
    return [v1, make_pdf(changed, footer="pág. {n} - 01-11-2026")]


def _setup(tmp_path, items, analyzer, clock=None, label="Equipo local"):
    cfg = Settings(app_mode="local", bedrock_mode="mock", local_data_dir=str(tmp_path / uuid.uuid4().hex))
    c = build_container(cfg, connectors=FixedRegistry(QueueConnector(items)), analyzer=analyzer,
                        compute_label=label)
    c.pipeline.clock = clock
    sid = "src-" + uuid.uuid4().hex[:8]
    c.repo.put_source(simple_source(sid, "MANUAL"))
    return c, sid


def assert_faithful(trace: list[dict], latency_ms: int) -> None:
    assert [s["step"] for s in trace] == list(TRACE_STEPS)
    for s in trace:
        assert (s["ms"] is None) == (s["status"] == "skipped"), s
        assert s["ms"] is None or s["ms"] >= 0
    assert sum(s["ms"] or 0 for s in trace) <= latency_ms
    cut = next((i for i, s in enumerate(trace) if s["status"] in ("stopped", "failed")), None)
    if cut is not None:
        save = TRACE_STEPS.index("save")
        assert all(trace[i]["ms"] is None for i in range(cut + 1, save)), trace


# Feature: norma-clara, Property 29: El Recorrido es fiel a la ejecución
@PBT
@given(
    PAGES,
    st.sampled_from(SCENARIOS),
    LINE,
    st.lists(st.floats(min_value=0, max_value=0.5, allow_nan=False), min_size=1, max_size=6),
)
def test_trace_is_faithful(tmp_path, pages, scenario, extra, ticks):
    analyzer = FailingAnalyzer() if scenario == "failed" else MockAnalyzer()
    c, sid = _setup(tmp_path, _pdfs(pages, scenario, extra), analyzer, FakeClock(ticks))
    first = c.pipeline.run(sid)
    assert first.outcome == "INITIAL_SNAPSHOT"
    assert_faithful(first.trace, first.latency_ms)
    res = c.pipeline.run(sid)
    assert_faithful(res.trace, res.latency_ms)
    if res.event_id:
        event = c.repo.get_event(sid, res.event_id)
        stored = [s.model_dump() for s in event.trace]
        assert_faithful(stored, event.latency_ms)
        assert stored == res.trace


def test_trace_steps_by_outcome(tmp_path):
    pages = [["primera clausula del documento", "segunda clausula vigente"], ["tercera clausula final"]]
    c, sid = _setup(tmp_path, _pdfs(pages, "identical", "x"), MockAnalyzer(), label="AWS Lambda")
    first = c.pipeline.run(sid)
    status = {s["step"]: s["status"] for s in first.trace}
    assert status == {"fetch": "passed", "hash": "passed", "extract": "passed", "store": "passed",
                      "diff": "skipped", "semantic": "skipped", "guardrail": "skipped", "save": "passed"}
    by_step = {s["step"]: s for s in first.trace}
    assert by_step["hash"]["service"] == "AWS Lambda"
    assert by_step["store"]["service"] == "Disco local · SQLite"
    assert by_step["save"]["service"] == "SQLite"
    res = c.pipeline.run(sid)
    assert res.outcome == "NO_CHANGE"
    status = {s["step"]: s["status"] for s in res.trace}
    assert status["hash"] == "stopped" and status["save"] == "passed"
    assert all(status[k] == "skipped" for k in ("extract", "store", "diff", "semantic", "guardrail"))


def test_trace_critical_uses_analyzer_label(tmp_path):
    pages = [["primera clausula del documento", "segunda clausula vigente"], ["tercera clausula final"]]
    c, sid = _setup(tmp_path, _pdfs(pages, "critical", "plazo de diez dias"), MockAnalyzer())
    c.pipeline.run(sid)
    res = c.pipeline.run(sid)
    assert res.outcome in ("CRITICAL", "NOISE")
    sem = next(s for s in res.trace if s["step"] == "semantic")
    assert sem["service"] == "Modelo simulado" and sem["ms"] is not None


def test_backfill_fetch_is_marked_without_ms(tmp_path):
    pdf = make_pdf([["unica clausula del documento"]])
    c, sid = _setup(tmp_path, [pdf], MockAnalyzer())
    res = c.pipeline.run(sid, mode="backfill", fetched=FetchResult(pdf, "x", "2025-01-01"))
    fetch = res.trace[0]
    assert fetch == {"step": "fetch", "status": "passed", "service": None, "ms": None,
                     "detail": "Descargado por la Carga_Historica"}


def test_failing_connector_marks_fetch_failed(tmp_path):
    from norma.ports import ConnectorError

    class Broken:
        service_label = "Portal caído"

        def fetch(self, source, advance=True):
            raise ConnectorError("HTTP 503")

    cfg = Settings(app_mode="local", bedrock_mode="mock", local_data_dir=str(tmp_path / "d"))
    c = build_container(cfg, connectors=FixedRegistry(Broken()))
    c.repo.put_source(simple_source("s1", "MANUAL"))
    res = c.pipeline.run("s1")
    assert res.outcome == "FETCH_FAILED"
    assert res.trace[0]["status"] == "failed" and res.trace[0]["ms"] is not None
    assert res.trace[0]["service"].startswith("Portal caído")
    assert "HTTP 503" in res.trace[0]["detail"]
    assert all(s["status"] == "skipped" for s in res.trace[1:])


def test_trace_helpers():
    assert services("A", None, "B", "A") == "A · B"
    t = Trace(FakeClock([0.25]))
    with t.step("hash", "X") as s:
        s.set("stopped", "listo")
    item = t.as_list()[1]
    assert item == {"step": "hash", "status": "stopped", "service": "X", "ms": 250, "detail": "listo"}
    with pytest.raises(RuntimeError), t.step("diff", "Y"):
        raise RuntimeError("falla")
    assert t.as_list()[4]["status"] == "failed"


def test_compute_label(monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    assert compute_label() == "Equipo local"
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "norma-api")
    assert compute_label() == "AWS Lambda"


def _event_with_trace() -> Event:
    return Event(
        source_id="s1", event_id="evt-20261213T000000Z-abcdef", event_type="NOISE", v1_ts="a", v2_ts="b",
        stage_stopped="STAGE_1_DIFF",
        trace=[TraceStep(step="fetch", status="passed", service="Ley Chile (BCN) · AWS Lambda", ms=412),
               TraceStep(step="semantic")],
    )


def test_sqlite_persists_trace(tmp_path):
    repo = SqliteRepository(tmp_path / "s.db")
    repo.put_event(_event_with_trace())
    got = repo.get_event("s1", "evt-20261213T000000Z-abcdef")
    assert got.trace == _event_with_trace().trace
    assert Event(source_id="s1", event_id="e", event_type="NOISE", v1_ts="a", v2_ts="b",
                 stage_stopped="STAGE_1_DIFF").trace is None


def test_dynamo_persists_trace():
    import boto3
    from moto import mock_aws

    from norma.adapters.aws.dynamo_repo import DynamoRepository

    from .test_aws_adapters import REGION, create_tables

    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name=REGION)
        create_tables(ddb)
        repo = DynamoRepository("WatchSources", "DocumentVersions", "ComplianceEvents", resource=ddb)
        repo.put_event(_event_with_trace())
        got = repo.get_event("s1", "evt-20261213T000000Z-abcdef")
        assert got.trace == _event_with_trace().trace
        assert isinstance(got.trace[0].ms, int)


def test_check_endpoint_returns_trace_on_no_change(seeded):
    client = TestClient(create_app(seeded))
    client.post("/api/sources/demo-case-1/check")
    res = client.post("/api/sources/demo-case-1/check").json()
    if res["outcome"] != "NO_CHANGE":
        res = client.post("/api/sources/demo-case-1/check").json()
    assert [s["step"] for s in res["trace"]] == list(TRACE_STEPS)
    assert res["trace"][0]["ms"] is not None
