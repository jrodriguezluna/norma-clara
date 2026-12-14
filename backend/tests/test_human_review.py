"""Reclasificación por revisión humana, reanálisis dirigido y título completo (Req. 30.10, 30.11)."""
from __future__ import annotations

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient
import uuid

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.analysis.cached import CachedAnalyzer
from norma.analysis.mock_client import FIXTURE, MockAnalyzer
from norma.api.app import create_app
from norma.backfill import (
    HistoryError,
    backfill_source,
    backup_cache,
    load_history,
    resolve_reanalyze,
)
from norma.models import Event, HumanReview

from .test_backfill import HISTORY, SID, _container, _no_network

REVIEW = HumanReview(decision="NOISE", reason="Regla interna del tribunal.", reviewed_at="2026-12-14")


def _history_with_review():
    versions = list(HISTORY[SID])
    versions[1] = dataclasses.replace(versions[1], review=REVIEW)
    return versions


def test_review_reclassifies_as_noise_and_keeps_model_analysis(tmp_path):
    c = _container(tmp_path)
    report = backfill_source(c, SID, _history_with_review(), _no_network)
    assert [o.split(": ")[1] for o in report.outcomes] == ["INITIAL_SNAPSHOT", "NOISE", "CRITICAL"]
    events = sorted(c.repo.list_events_for_source(SID), key=lambda e: e.published_at_v2)
    reviewed, latest = events
    assert reviewed.event_type == "NOISE" and reviewed.severity == "NONE"
    assert reviewed.proposed_actions == []
    assert reviewed.noise_reason == "Reclasificado como ruido en revisión humana: Regla interna del tribunal."
    hr = reviewed.human_review
    assert (hr.decision, hr.reason, hr.reviewed_at) == ("NOISE", REVIEW.reason, "2026-12-14")
    assert hr.original_event_type == "CRITICAL" and hr.original_severity == "HIGH" and hr.discarded_actions == 3
    # el análisis original del modelo se conserva para consulta
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert reviewed.summary_title == expected["summary_title"]
    assert len(reviewed.changes) == len(expected["changes"]) > 0
    # la fuente no queda en alerta por el Evento reclasificado, y cuenta como ruido
    assert latest.human_review is None and latest.event_type == "CRITICAL"
    src = c.repo.get_source(SID)
    assert src.latest_critical_event_id == latest.event_id
    assert src.noise_discarded_count == 1


def test_review_never_sends_alerts_or_actions_from_noise(tmp_path):
    """Con la única crítica reclasificada, la fuente queda sin alerta y sin acciones pendientes."""
    versions = list(HISTORY[SID])
    versions[1] = dataclasses.replace(versions[1], review=REVIEW)
    versions[2] = dataclasses.replace(versions[2], review=REVIEW)
    c = _container(tmp_path)
    backfill_source(c, SID, versions, _no_network)
    src = c.repo.get_source(SID)
    assert src.current_status == "NOISE_FILTERED" and src.latest_critical_event_id is None
    assert not any(e.has_pending_actions() for e in c.repo.list_events_for_source(SID))
    client = TestClient(create_app(c))
    radar = client.get("/api/radar").json()["metrics"]
    assert radar["noise_events"] == 2 and radar["critical_pending"] == 0


def test_api_exposes_human_review_in_timeline_activity_and_detail(tmp_path):
    c = _container(tmp_path)
    backfill_source(c, SID, _history_with_review(), _no_network)
    client = TestClient(create_app(c))
    tl = client.get(f"/api/sources/{SID}/timeline").json()["versions"]
    ev = [v["event"] for v in tl if v["event"] and v["event"]["event_type"] == "NOISE"]
    assert len(ev) == 1 and ev[0]["human_review"]["reason"] == REVIEW.reason
    assert [v["event"]["human_review"] for v in tl if v["event"] and v["event"]["event_type"] == "CRITICAL"] == [None]
    items = client.get("/api/activity", params={"type": "NOISE"}).json()["items"]
    assert items[0]["human_review"]["reviewed_at"] == "2026-12-14"
    detail = client.get(f"/api/events/{SID}/{ev[0]['event_id']}").json()
    assert detail["human_review"]["original_severity"] == "HIGH"
    assert detail["changes"] and detail["event_type"] == "NOISE"


def reviewed_event() -> Event:
    return Event(
        source_id="s1", event_id="evt-20261214T000000Z-abcdef", event_type="NOISE",
        v1_ts="a", v2_ts="b", stage_stopped="STAGE_3_CRITICAL", summary_title="Título del modelo",
        noise_reason="Reclasificado como ruido en revisión humana: x",
        human_review=HumanReview(decision="NOISE", reason="x", reviewed_at="2026-12-14",
                                 original_severity="HIGH", discarded_actions=2),
    )


def test_sqlite_round_trip_of_human_review(tmp_path):
    repo = SqliteRepository(tmp_path / "hr.db")
    e = reviewed_event()
    repo.put_event(e)
    assert repo.get_event("s1", e.event_id) == e
    assert repo.list_events_by_type("NOISE")[0].human_review.discarded_actions == 2


# Feature: norma-clara, Property 16: Round trip de persistencia (revisión humana, repositorio local)
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.text(min_size=1, max_size=200), st.integers(min_value=0, max_value=3))
def test_human_review_round_trip_local(tmp_path, reason, n):
    repo = SqliteRepository(tmp_path / f"rt-{uuid.uuid4().hex}.db")
    e = reviewed_event()
    e.human_review = e.human_review.model_copy(update={"reason": reason, "discarded_actions": n})
    repo.put_event(e)
    assert repo.get_event("s1", e.event_id).human_review == e.human_review


# ------------------------------------------------------------------ Archivo_de_Historial
def test_demo_history_declares_the_two_human_reviews():
    reviewed = {
        (sid, v.published_at): v.review for sid, vs in HISTORY.items() for v in vs if v.review is not None
    }
    assert set(reviewed) == {("ley-compras-publicas", "2025-07-11"), ("ley-compras-publicas", "2026-02-05")}
    assert all(r.decision == "NOISE" and r.reason and r.reviewed_at == "2026-12-14" for r in reviewed.values())


@pytest.mark.parametrize(
    "review, msg",
    [
        ("{decision: CRITICAL, reason: x, reviewed_at: '2026-12-14'}", "decision debe ser NOISE"),
        ("{decision: NOISE, reason: '', reviewed_at: '2026-12-14'}", "reason es obligatorio"),
        ("{decision: NOISE, reason: x, reviewed_at: 14-12-2026}", "reviewed_at"),
        ("{decision: NOISE, reason: x, reviewed_at: '2026-12-14', by: modelo}", "solo admite"),
    ],
)
def test_history_rejects_invalid_review(tmp_path, review, msg):
    bad = tmp_path / "h.yaml"
    bad.write_text(
        "sources:\n  x:\n    - {published_at: '2020-01-01', sha256: " + "a" * 64
        + ", file: f.pdf, origin_url: u, origin_note: n, review: " + review + "}\n",
        encoding="utf-8",
    )
    with pytest.raises(HistoryError, match=msg):
        load_history(bad)


# ------------------------------------------------------------------ título completo
class LongTitleAnalyzer(MockAnalyzer):
    def analyze(self, req, deadline):
        self.response = {**self.response, "summary_title": "Título largo " + "x" * 280}
        return super().analyze(req, deadline)


def test_model_title_is_stored_without_cutting_it(tmp_path):
    """Antes se cortaba en 200 caracteres a mitad de palabra; ahora se guarda completo."""
    c = _container(tmp_path)
    c.pipeline.analyzer = c.analyzer = LongTitleAnalyzer()
    backfill_source(c, SID, HISTORY[SID], _no_network)
    titles = [e.summary_title for e in c.repo.list_events_for_source(SID)]
    assert titles and all(len(t) == 293 and t.endswith("x" * 280) for t in titles)


# ------------------------------------------------------------------ --reanalyze
def test_resolve_reanalyze_maps_date_to_pair_of_hashes():
    vs = HISTORY["ordenanza-aduanas"]
    i = next(k for k, v in enumerate(vs) if v.published_at == "2023-11-23")
    got = resolve_reanalyze(HISTORY, ["ordenanza-aduanas:2023-11-23", "ordenanza-aduanas:2023-11-23"])
    assert got == {("ordenanza-aduanas", vs[i - 1].sha256, vs[i].sha256)}
    for bad in ("nada", "ordenanza-aduanas:2020-01-01", "ordenanza-aduanas:2023-07-07", "otra:2023-11-23"):
        with pytest.raises(HistoryError):
            resolve_reanalyze(HISTORY, [bad])


class CountingAnalyzer(MockAnalyzer):
    def analyze(self, req, deadline):
        res = super().analyze(req, deadline)
        res.raw["summary_title"] = f"análisis nuevo {self.calls}"
        res.analysis.summary_title = res.raw["summary_title"]
        return res


def test_reanalyze_ignores_cache_only_for_chosen_pair_and_overwrites_it(tmp_path):
    first = _container(tmp_path)
    first.pipeline.analyzer = first.analyzer = CachedAnalyzer(MockAnalyzer(), first.store, "m", write=True)
    backfill_source(first, SID, HISTORY[SID], _no_network)
    old_titles = {k: first.store.get(k) for k in first.analyzer.written}
    assert len(old_titles) == 2

    inner = CountingAnalyzer()
    c = _container(tmp_path)
    c.store = first.store
    c.pipeline.analyzer = c.analyzer = CachedAnalyzer(inner, first.store, "m", write=True)
    c.analyzer.bypass = resolve_reanalyze(HISTORY, [f"{SID}:2020-01-21"])
    backfill_source(c, SID, HISTORY[SID], _no_network, replace=True)

    assert inner.calls == 1  # solo el par que termina el 21-01-2020 llega al modelo
    assert len(set(c.analyzer.written)) == 1 and len(set(c.analyzer.hits)) == 1
    key = c.analyzer.written[0]
    assert json.loads(first.store.get(key))["summary_title"] == "análisis nuevo 1"
    other = next(k for k in old_titles if k != key)
    assert first.store.get(other) == old_titles[other]  # el otro par sigue igual


def test_backup_cache_copies_original_once(tmp_path):
    cache = tmp_path / "cache" / "s"
    cache.mkdir(parents=True)
    f = cache / ("a" * 64 + "_" + "b" * 64 + "_m_p2_ff.json")
    f.write_text("original", encoding="utf-8")
    (cache / ("c" * 64 + "_" + "d" * 64 + "_m_p2_ff.json")).write_text("otro", encoding="utf-8")
    pairs = {("s", "a" * 64, "b" * 64)}
    saved = backup_cache(tmp_path / "cache", "s", pairs, tmp_path / "bk")
    assert [p.read_text() for p in saved] == ["original"]
    f.write_text("sobrescrito", encoding="utf-8")
    assert backup_cache(tmp_path / "cache", "s", pairs, tmp_path / "bk") == []
    assert saved[0].read_text() == "original"


def test_cli_refuses_reanalyze_without_bedrock_aws(tmp_path, monkeypatch, capsys):
    """Con mock el par recibiría el análisis falso: el script se niega antes de tocar nada."""
    import importlib.util
    from norma.config import REPO_ROOT

    spec = importlib.util.spec_from_file_location("backfill_cli", REPO_ROOT / "backend" / "scripts" / "backfill.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    for k, v in {"APP_MODE": "local", "BEDROCK_MODE": "mock", "LOCAL_DATA_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(k, v)
    assert cli.main(["--reanalyze", "ordenanza-aduanas:2023-11-23", "--yes"]) == 1
    assert "BEDROCK_MODE=aws" in capsys.readouterr().err
    assert cli.main(["--reanalyze", "ordenanza-aduanas:2020-01-01", "--yes"]) == 1
