"""Actividad y línea de tiempo (Req. 33, 36.2)."""
from __future__ import annotations

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from norma.activity import build_activity, next_check_at
from norma.api.app import create_app
from norma.backfill import backfill_source, load_history
from norma.ingest import run_scheduled
from norma.models import CheckResult, CheckRun, Event

from .helpers import simple_source

SID = "ley-pago-30-dias"


def _no_network(url):
    raise AssertionError(url)


# ------------------------------------------------------------------ propiedad
MINUTE = st.integers(min_value=0, max_value=59)


@st.composite
def activity_input(draw):
    n_events = draw(st.integers(min_value=0, max_value=8))
    n_runs = draw(st.integers(min_value=0, max_value=12))
    events = [
        Event(
            source_id="s",
            event_id=f"evt-20261213T0000{i:02d}Z-{i:06x}",
            event_type=draw(st.sampled_from(["CRITICAL", "NOISE"])),
            v1_ts="20261213T000000Z",
            v2_ts="20261213T000001Z",
            stage_stopped="STAGE_1_DIFF",
            created_at=f"2026-12-13T10:{draw(MINUTE):02d}:00Z",
        )
        for i in range(n_events)
    ]
    runs = [
        CheckRun(
            run_id=f"run-{i:04d}",
            trigger="SCHEDULED",
            started_at=f"2026-12-13T10:{draw(MINUTE):02d}:30.000000Z",
            results=[CheckResult(source_id="s", outcome=draw(st.sampled_from(["NO_CHANGE", "FETCH_FAILED"])))],
        )
        for i in range(n_runs)
    ]
    return events, runs


def _count(items):
    return sum(i["count"] if i["kind"] == "checks" else 1 for i in items)


# Feature: norma-clara, Property 25: La actividad está ordenada y no pierde elementos
@settings(max_examples=100)
@given(activity_input(), st.integers(min_value=1, max_value=5))
def test_activity_is_ordered_and_complete(data, page):
    events, runs = data
    full = build_activity(events, runs, {}, limit=50)["items"]
    times = [i["occurred_at"].replace(".000000", "") for i in full]
    assert times == sorted(times, reverse=True)
    ids = [i["id"] for i in full]
    assert len(ids) == len(set(ids))
    assert _count(full) == len(events) + len(runs)
    # Paginando con el cursor se recorre exactamente lo mismo.
    seen, cursor = 0, None
    for _ in range(100):
        res = build_activity(events, runs, {}, before=cursor, limit=page)
        seen += _count(res["items"])
        cursor = res["next_cursor"]
        if cursor is None:
            break
    assert seen == len(events) + len(runs)


def test_quiet_runs_group_and_failures_stand_out():
    runs = [
        CheckRun(run_id=f"run-{i}", trigger="SCHEDULED", started_at=f"2026-12-1{i}T06:00:00.000000Z",
                 results=[CheckResult(source_id="s", outcome="NO_CHANGE")])
        for i in range(3)
    ]
    runs.append(CheckRun(run_id="run-x", trigger="SCHEDULED", started_at="2026-12-14T06:00:00.000000Z",
                         results=[CheckResult(source_id="s", outcome="FETCH_FAILED", message="HTTP 503")]))
    items = build_activity([], runs, {"s": "Fuente S"})["items"]
    assert items[0]["kind"] == "check" and items[0]["issues"][0]["source_name"] == "Fuente S"
    assert items[1] == {"kind": "checks", "id": "run-2", "occurred_at": runs[2].started_at,
                        "oldest_at": runs[0].started_at, "count": 3, "sources_checked": 1}


def test_next_check_at():
    src = simple_source("s", "CHILE_HTTP", "https://x/a.pdf")
    runs = [CheckRun(trigger="SCHEDULED", started_at="2026-12-13T06:00:00.123456Z"),
            CheckRun(trigger="MANUAL", started_at="2026-12-13T09:00:00.000000Z")]
    assert next_check_at(src, runs) == "2026-12-13T12:00:00Z"
    assert next_check_at(simple_source("m", "MANUAL"), runs) is None
    assert next_check_at(src, []) is None


# ------------------------------------------------------------------ API
def _loaded(container):
    container.repo.put_source(simple_source(SID, "CHILE_BCN", "bcn://1127890"))
    backfill_source(container, SID, load_history()[SID], _no_network)
    return TestClient(create_app(container))


def test_timeline_route(container):
    client = _loaded(container)
    data = client.get(f"/api/sources/{SID}/timeline").json()
    versions = data["versions"]
    assert [v["version_label"] for v in versions] == ["v1", "v2", "v3"]
    assert [v["published_at"] for v in versions] == ["2019-05-17", "2019-12-12", "2020-01-21"]
    assert versions[0]["event"] is None and versions[0]["pdf_url"]
    assert versions[1]["event"]["event_type"] == "CRITICAL" and versions[1]["event"]["ingest_mode"] == "BACKFILL"
    assert versions[1]["event"]["actions"]["SUPERSEDED"] == versions[1]["event"]["actions"]["total"]
    assert data["next_check_at"] is None
    assert client.get("/api/sources/no-existe/timeline").status_code == 404


def test_activity_route_filters_and_validation(container):
    client = _loaded(container)
    items = client.get("/api/activity").json()["items"]
    assert [i["published_at"] for i in items] == ["2020-01-21", "2019-12-12"]
    assert client.get("/api/activity", params={"type": "NOISE"}).json()["items"] == []
    assert client.get("/api/activity", params={"type": "OTRO"}).status_code == 422
    assert client.get("/api/activity", params={"limit": 51}).status_code == 422
    assert client.get("/api/activity", params={"before": "x; drop"}).status_code == 422
    page = client.get("/api/activity", params={"limit": 1}).json()
    rest = client.get("/api/activity", params={"before": page["next_cursor"]}).json()
    assert [i["id"] for i in page["items"] + rest["items"]] == [i["id"] for i in items]


def test_noise_event_detail_includes_hunks(seeded):
    client = TestClient(create_app(seeded))
    client.post("/api/sources/demo-case-2/check")
    res = client.post("/api/sources/demo-case-2/check").json()
    data = client.get(f"/api/events/demo-case-2/{res['event_id']}").json()
    assert data["event_type"] == "NOISE" and data["noise_hunks"] == []  # cortado en la Etapa 1, sin bloques
    assert "v2_published_at" in data and "v1_origin_note" in data


def test_scheduled_run_appears_as_grouped_check(seeded):
    run_scheduled(seeded)
    run_scheduled(seeded)
    items = TestClient(create_app(seeded)).get("/api/activity", params={"type": "CHECK"}).json()["items"]
    assert items[0]["kind"] == "checks" and items[0]["count"] == 2 and items[0]["sources_checked"] == 3
