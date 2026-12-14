"""Carga_Historica (Req. 30, 31.3, 39.2)."""
from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from norma.analysis.cached import CachedAnalyzer
from norma.analysis.mock_client import MockAnalyzer
from norma.api.app import create_app
from norma.backfill import (
    HistoryError,
    HistoryVersion,
    backfill_source,
    export_cache,
    load_history,
    seed_cache,
    supersede_plan,
)
from norma.config import REPO_ROOT, Settings
from norma.container import build_container
from norma.models import Event, ProposedAction

from .helpers import simple_source

HISTORY = load_history()
SID = "ley-pago-30-dias"


def _no_network(url: str) -> bytes:
    raise AssertionError(f"no debería descargar {url}")


def _container(tmp_path: Path, analyzer=None):
    cfg = Settings(app_mode="local", bedrock_mode="mock", local_data_dir=str(tmp_path / uuid.uuid4().hex),
                   manual_check_cooldown_s=0)
    c = build_container(cfg, analyzer=analyzer) if analyzer else build_container(cfg)
    src = simple_source(SID, "CHILE_BCN", "bcn://1127890")
    c.repo.put_source(src)
    return c


# ------------------------------------------------------------------ propiedad
def _event(i: int, kind: str, mode: str, n_actions: int) -> Event:
    return Event(
        source_id="s",
        event_id=f"evt-20261213T0000{i:02d}Z-00000{i % 10}",
        event_type=kind,
        v1_ts="20261213T000000Z",
        v2_ts="20261213T000001Z",
        stage_stopped="STAGE_3_CRITICAL" if kind == "CRITICAL" else "STAGE_1_DIFF",
        ingest_mode=mode,
        published_at_v2=f"20{10 + i:02d}-01-01",
        created_at=f"2026-12-13T00:00:{i:02d}Z",
        proposed_actions=[ProposedAction(action_id=f"a{j}", type="UPDATE_CHECKLIST", target_role="r")
                          for j in range(n_actions)],
    )


EVENTS = st.lists(
    st.tuples(st.sampled_from(["CRITICAL", "NOISE"]), st.sampled_from(["BACKFILL", "LIVE"]),
              st.integers(min_value=0, max_value=3)),
    max_size=8,
).map(lambda xs: [_event(i, k, m, n) for i, (k, m, n) in enumerate(xs)])


# Feature: norma-clara, Property 26: Solo el último crítico importado queda ejecutable
@settings(max_examples=100)
@given(EVENTS, st.randoms())
def test_only_latest_imported_critical_stays_actionable(events, rnd):
    shuffled = list(events)
    rnd.shuffle(shuffled)  # el orden de lectura no importa: decide published_at
    plan = set(supersede_plan(shuffled))
    imported = sorted((e for e in events if e.event_type == "CRITICAL" and e.ingest_mode == "BACKFILL"),
                      key=lambda e: e.published_at_v2)
    expected = {(e.event_id, a.action_id) for e in imported[:-1] for a in e.proposed_actions}
    assert plan == expected


# -------------------------------------------------------------- archivo
def test_history_file_is_valid_and_sorted():
    assert set(HISTORY) == {"ordenanza-aduanas", "ley-compras-publicas", SID, "codigo-trabajo-dt"}
    for versions in HISTORY.values():
        dates = [v.published_at for v in versions]
        assert dates == sorted(dates)


def test_history_rejects_entry_without_file_or_url(tmp_path):
    bad = tmp_path / "h.yaml"
    bad.write_text("sources:\n  x:\n    - {published_at: '2020-01-01', sha256: " + "a" * 64
                   + ", origin_url: u, origin_note: n}\n", encoding="utf-8")
    with pytest.raises(HistoryError, match="'file' o 'url'"):
        load_history(bad)


# ------------------------------------------------------------ integración
def test_backfill_real_bcn_versions(tmp_path):
    c = _container(tmp_path)
    report = backfill_source(c, SID, HISTORY[SID], _no_network)
    assert report.status == "LOADED"
    assert [o.split(": ")[1] for o in report.outcomes] == ["INITIAL_SNAPSHOT", "CRITICAL", "CRITICAL"]

    versions = c.repo.list_versions(SID)
    assert [v.published_at for v in versions] == ["2019-05-17", "2019-12-12", "2020-01-21"]
    assert all(v.origin_note.startswith("BCN Ley Chile") for v in versions)

    events = sorted(c.repo.list_events_for_source(SID), key=lambda e: e.published_at_v2)
    assert all(e.ingest_mode == "BACKFILL" for e in events)
    assert [e.occurred_at for e in events] == ["2019-12-12T00:00:00Z", "2020-01-21T00:00:00Z"]
    old, latest = events
    assert old.proposed_actions and all(a.status == "SUPERSEDED" for a in old.proposed_actions)
    assert all(a.status == "PENDING_APPROVAL" for a in latest.proposed_actions)
    src = c.repo.get_source(SID)
    assert src.latest_critical_event_id == latest.event_id and src.current_status == "CRITICAL_CHANGE"
    assert c.repo.list_check_runs() == []  # Req. 32.3
    assert all(e.notification is None for e in events)  # Req. 41.2: lo importado no avisa

    # Req. 30.6: una acción reemplazada no se puede aprobar ni descartar.
    client = TestClient(create_app(c))
    aid = old.proposed_actions[0].action_id
    for op in ("dispatch", "dismiss"):
        assert client.post(f"/api/events/{SID}/{old.event_id}/actions/{aid}/{op}", json={}).status_code == 409


def test_backfill_refuses_loaded_source_without_replace(tmp_path):
    c = _container(tmp_path)
    backfill_source(c, SID, HISTORY[SID], _no_network)
    before = c.repo.list_versions(SID)
    report = backfill_source(c, SID, HISTORY[SID], _no_network)
    assert report.status == "REFUSED" and c.repo.list_versions(SID) == before
    again = backfill_source(c, SID, HISTORY[SID], _no_network, replace=True)
    assert again.status == "LOADED" and len(c.repo.list_versions(SID)) == 3
    assert len(c.repo.list_events_for_source(SID)) == 2


def test_backfill_skips_source_on_sha_mismatch(tmp_path):
    c = _container(tmp_path)
    good = HISTORY[SID]
    bad = [HistoryVersion(**{**good[0].__dict__, "sha256": "0" * 64}), *good[1:]]
    report = backfill_source(c, SID, bad, _no_network)
    assert report.status == "SKIPPED" and "SHA-256 no coincide" in report.detail
    assert c.repo.list_versions(SID) == []


def test_versioned_cache_avoids_analyzer_calls(tmp_path):
    """Req. 31.3: la cache exportada por una carga evita llamar al modelo en la siguiente."""
    first_inner = MockAnalyzer()
    c1 = _container(tmp_path)
    c1.pipeline.analyzer = c1.analyzer = CachedAnalyzer(first_inner, c1.store, "m", write=True)
    backfill_source(c1, SID, HISTORY[SID], _no_network)
    cache_dir = tmp_path / "analysis_cache"
    assert len(export_cache(c1.store, c1.analyzer.written, cache_dir)) == 2 and first_inner.calls == 2

    second_inner = MockAnalyzer()
    c2 = _container(tmp_path)
    c2.pipeline.analyzer = c2.analyzer = CachedAnalyzer(second_inner, c2.store, "m", write=False)
    assert seed_cache(c2.store, cache_dir, SID) == 2
    backfill_source(c2, SID, HISTORY[SID], _no_network)
    assert second_inner.calls == 0
    assert all(e.analysis_cached for e in c2.repo.list_events_for_source(SID))


def test_export_includes_reused_entries_and_skips_identical(tmp_path):
    """Una entrada reutilizada de la cache local (corrida previa sin exportar) también se versiona."""
    c1 = _container(tmp_path)
    c1.pipeline.analyzer = c1.analyzer = CachedAnalyzer(MockAnalyzer(), c1.store, "m", write=True)
    backfill_source(c1, SID, HISTORY[SID], _no_network)  # llena la cache local; no exporta

    c2 = _container(tmp_path)
    c2.store = c1.store
    c2.pipeline.analyzer = c2.analyzer = CachedAnalyzer(MockAnalyzer(), c1.store, "m", write=True)
    backfill_source(c2, SID, HISTORY[SID], _no_network, replace=True)
    assert c2.analyzer.written == [] and len(set(c2.analyzer.hits)) == 2
    cache_dir = tmp_path / "analysis_cache"
    keys = [*c2.analyzer.written, *c2.analyzer.hits]
    assert len(export_cache(c1.store, keys, cache_dir)) == 2
    assert export_cache(c1.store, keys, cache_dir) == []  # idempotente


def test_versioned_cache_dir_matches_history():
    """Toda entrada versionada pertenece a una fuente con historial (evita basura en config/)."""
    root = REPO_ROOT / "config" / "analysis_cache"
    if root.is_dir():
        assert {p.name for p in root.iterdir() if p.is_dir()} <= set(HISTORY)


def test_demo_reset_reopens_latest_actions_without_deleting(tmp_path):
    """Req. 38.3: el reinicio devuelve a pendiente las acciones del último crítico y no borra el historial."""
    from norma.demo import reset_demo

    c = _container(tmp_path)
    backfill_source(c, SID, HISTORY[SID], _no_network)
    latest = c.repo.get_event(SID, c.repo.get_source(SID).latest_critical_event_id)
    checklist = next(a for a in latest.proposed_actions if a.type == "UPDATE_CHECKLIST")
    others = [a for a in latest.proposed_actions if a is not checklist]
    c.dispatcher.dispatch(SID, latest.event_id, checklist.action_id, None)
    for a in others:
        c.dispatcher.dismiss(SID, latest.event_id, a.action_id)
    assert c.repo.get_source(SID).checklist and c.repo.get_source(SID).current_status == "OK"
    n_versions, n_events = len(c.repo.list_versions(SID)), len(c.repo.list_events_for_source(SID))

    out = reset_demo(c, cooldown_s=0)
    assert out["sources"][SID]["reopened_actions"] == len(latest.proposed_actions)
    after = c.repo.get_event(SID, latest.event_id)
    assert all(a.status == "PENDING_APPROVAL" and a.dispatched_at is None for a in after.proposed_actions)
    src = c.repo.get_source(SID)
    assert src.checklist == [] and src.current_status == "CRITICAL_CHANGE"
    assert len(c.repo.list_versions(SID)) == n_versions and len(c.repo.list_events_for_source(SID)) == n_events
    # Las acciones reemplazadas del crítico anterior siguen igual.
    old = next(e for e in c.repo.list_events_for_source(SID) if e.event_id != latest.event_id)
    assert all(a.status == "SUPERSEDED" for a in old.proposed_actions)


def test_live_critical_supersedes_only_imported_actions(tmp_path):
    """Un crítico detectado después de la carga reemplaza las acciones importadas, no las vivas."""
    from norma.ports import FetchResult

    c = _container(tmp_path)
    versions = HISTORY[SID]
    backfill_source(c, SID, versions[:2], _no_network)
    imported = c.repo.get_source(SID).latest_critical_event_id
    pdf = (REPO_ROOT / versions[2].file).read_bytes()
    live = c.pipeline.run(SID, mode="scheduled", fetched=FetchResult(pdf, "x", versions[2].published_at))
    assert live.outcome == "CRITICAL"
    assert all(a.status == "SUPERSEDED" for a in c.repo.get_event(SID, imported).proposed_actions)
    assert all(a.status == "PENDING_APPROVAL" for a in c.repo.get_event(SID, live.event_id).proposed_actions)


def test_backfill_continues_after_a_pair_raises(tmp_path):
    c = _container(tmp_path)
    real = c.pipeline.run
    calls = []

    def flaky(source_id, **kw):
        calls.append(1)
        if len(calls) == 2:
            raise AttributeError("boom")
        return real(source_id, **kw)

    c.pipeline.run = flaky
    report = backfill_source(c, SID, HISTORY[SID], _no_network)
    assert len(calls) == 3 and len(report.outcomes) == 3
    assert "ERROR AttributeError" in report.outcomes[1]
