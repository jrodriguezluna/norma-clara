"""Aviso por correo en el Pipeline, la vigilancia programada, SQLite y la API (Req. 41, 42.4)."""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.analysis.mock_client import MockAnalyzer
from norma.api.app import create_app
from norma.backfill import backfill_source
from norma.config import Settings
from norma.container import build_container
from norma.ingest import retry_pending_notices, run_scheduled
from norma.models import HumanReview, Notification, utcnow

from .helpers import FailingAnalyzer, FixedRegistry, QueueConnector, make_pdf, simple_source
from .test_backfill import HISTORY, SID, _no_network
from .test_notice import SpyNotifier, _event

PAGES = [["primera clausula del documento", "segunda clausula vigente"], ["tercera clausula final"],
         ["cuarta clausula aqui"]]  # tres páginas: el pie variable se reconoce como repetido
V1 = make_pdf(PAGES, footer="pág. {n} - 01-11-2026")
V2_CRITICAL = make_pdf([PAGES[0], [*PAGES[1], "clausula nueva plazo de diez dias"], PAGES[2]],
                       footer="pág. {n} - 01-11-2026")
V2_COSMETIC = make_pdf(PAGES, footer="pág. {n} - 02-12-2026")
V2_TINY = make_pdf([["x"]])
FMT = "%Y-%m-%dT%H:%M:%SZ"


def _setup(tmp_path, items, *, notifier=None, analyzer=None, owner="owner@example.com", connector="CHILE_HTTP", **cfg):
    settings = Settings(app_mode="local", bedrock_mode="mock", local_data_dir=str(tmp_path / uuid.uuid4().hex),
                        manual_check_cooldown_s=0, app_url="https://app.example.cl", **cfg)
    overrides = {"notifier": notifier} if notifier is not None else {}
    c = build_container(settings, connectors=FixedRegistry(QueueConnector(items)),
                        analyzer=analyzer or MockAnalyzer(), **overrides)
    sid = "src-" + uuid.uuid4().hex[:8]
    src = simple_source(sid, connector, "https://x")
    src.team_profile.owner_email = owner
    c.repo.put_source(src)
    return c, sid


def _critical(tmp_path, mode="manual", **kw):
    c, sid = _setup(tmp_path, [V1, V2_CRITICAL], **kw)
    assert c.pipeline.run(sid, mode=mode).outcome == "INITIAL_SNAPSHOT"
    res = c.pipeline.run(sid, mode=mode)
    assert res.outcome == "CRITICAL"
    return c, sid, res


def _notification(c, sid, eid) -> Notification | None:
    return c.repo.get_event(sid, eid).notification


# ------------------------------------------------------------- envío en vivo
def test_live_and_scheduled_critical_notify_once(tmp_path):
    for mode in ("manual", "scheduled"):
        spy = SpyNotifier()
        c, sid, res = _critical(tmp_path, mode, notifier=spy)
        assert len(spy.calls) == 1
        call = spy.calls[0]
        assert call["recipient"] == "owner@example.com"
        assert f"https://app.example.cl/fuentes/{sid}/v2" in call["body"]
        n = _notification(c, sid, res.event_id)
        assert (n.status, n.attempts, n.recipient, n.message_id) == ("SENT", 0, "owner@example.com", "msg-1")
        assert n.sent_at and n.artifact_key == f"outbox/{sid}/{res.event_id}/notice.eml"
        # Los Avisos tienen su propio contador; no consumen el tope de las acciones.
        assert c.repo.get_meta(f"notice_count#{utcnow().date().isoformat()}") == "1"
        assert c.repo.get_meta(f"email_count#{utcnow().date().isoformat()}") is None


def test_local_notifier_writes_eml(tmp_path):
    c, sid, res = _critical(tmp_path)
    n = _notification(c, sid, res.event_id)
    eml = c.store.get(n.artifact_key).decode("utf-8")
    assert n.status == "SENT" and n.artifact_key == f"outbox/{sid}/{res.event_id}/notice.eml"
    assert "To: owner@example.com" in eml and "X-Norma-Clara: aviso" in eml
    assert "Subject: Norma Clara: cambio" in eml


def test_notice_with_failed_copy_is_not_sent_again(tmp_path):
    from unittest.mock import Mock

    from norma.adapters.aws.notifier import SesNotifier

    ses, store = Mock(), Mock()
    ses.send_email.return_value = {"MessageId": "accepted"}
    store.put.side_effect = OSError("S3 unavailable")
    c, sid, res = _critical(tmp_path, notifier=SesNotifier(store, "alerts@example.com", ses_client=ses))
    n = _notification(c, sid, res.event_id)
    assert (n.status, n.message_id, n.artifact_key) == ("SENT", "accepted", None)
    assert retry_pending_notices(c) == 0
    ses.send_email.assert_called_once()


def test_no_notice_for_noise_review_and_failed_cycles(tmp_path):
    review = HumanReview(decision="NOISE", reason="Regla interna.", reviewed_at="2026-12-14")
    cases = [
        ([V1, V2_COSMETIC], {}, "NOISE", {}),
        ([V1, V2_CRITICAL], {"review": review}, "NOISE", {}),
        ([V1, V1], {}, "NO_CHANGE", {}),
        ([V1, V2_CRITICAL], {}, "ANALYSIS_FAILED", {"analyzer": FailingAnalyzer()}),
        ([make_pdf([["texto largo de la clausula numero %d del documento" % i for i in range(12)]]), V2_TINY],
         {}, "DOCUMENT_REJECTED", {}),
    ]
    for items, run_kw, outcome, setup_kw in cases:
        spy = SpyNotifier()
        c, sid = _setup(tmp_path, items, notifier=spy, **setup_kw)
        c.pipeline.run(sid)
        res = c.pipeline.run(sid, **run_kw)
        assert res.outcome == outcome
        assert spy.calls == []
        assert all(e.notification is None for e in c.repo.list_events_for_source(sid))


def test_backfill_never_notifies(tmp_path):
    spy = SpyNotifier()
    c, _ = _setup(tmp_path, [V1], notifier=spy)
    c.repo.put_source(simple_source(SID, "CHILE_BCN", "bcn://1127890"))
    report = backfill_source(c, SID, HISTORY[SID], _no_network)
    assert [o.split(": ")[1] for o in report.outcomes] == ["INITIAL_SNAPSHOT", "CRITICAL", "CRITICAL"]
    assert spy.calls == []
    assert all(e.notification is None for e in c.repo.list_events_for_source(SID))


# ------------------------------------------------------------------ fallas
def test_failure_keeps_cycle_critical_and_fails_on_third(tmp_path):
    spy = SpyNotifier(fail=5)
    c, sid, res = _critical(tmp_path, notifier=spy)
    assert res.outcome == "CRITICAL"
    src = c.repo.get_source(sid)
    assert src.current_status == "CRITICAL_CHANGE" and src.latest_critical_event_id == res.event_id
    n = _notification(c, sid, res.event_id)
    assert (n.status, n.attempts, n.reason, n.claimed_at) == ("PENDING", 1, "SES no disponible", None)
    for expected in ("PENDING", "FAILED"):
        c.pipeline.try_notice(c.repo.get_event(sid, res.event_id))
        assert _notification(c, sid, res.event_id).status == expected
    assert _notification(c, sid, res.event_id).attempts == 3
    c.pipeline.try_notice(c.repo.get_event(sid, res.event_id))  # FAILED no se reintenta
    assert len(spy.calls) == 3
    assert c.repo.get_event(sid, res.event_id).proposed_actions  # el Evento no cambia


def test_daily_cap_and_missing_recipient_skip(tmp_path):
    spy = SpyNotifier()
    c, sid, res = _critical(tmp_path, notifier=spy, daily_notice_cap=0)
    n = _notification(c, sid, res.event_id)
    assert (n.status, n.reason) == ("SKIPPED", "DAILY_CAP") and spy.calls == []
    c, sid, res = _critical(tmp_path, notifier=spy, owner="")
    n = _notification(c, sid, res.event_id)
    assert (n.status, n.reason) == ("SKIPPED", "NO_RECIPIENT") and spy.calls == []


def test_manual_cycle_without_budget_leaves_pending(tmp_path):
    spy = SpyNotifier()
    c, sid, res = _critical(tmp_path, notifier=spy, manual_budget_s=2.0)
    assert spy.calls == []
    n = _notification(c, sid, res.event_id)
    assert (n.status, n.attempts) == ("PENDING", 0)
    # La vigilancia programada siguiente lo envía.
    assert retry_pending_notices(c) == 1
    assert len(spy.calls) == 1 and _notification(c, sid, res.event_id).status == "SENT"
    assert retry_pending_notices(c) == 0


def test_notice_is_outside_trace_and_latency(tmp_path):
    class Clock:
        now = 1000.0

        def __call__(self):
            self.now += 0.001
            return self.now

    clock = Clock()

    class SlowSpy(SpyNotifier):
        def send_notice(self, *a, **kw):
            clock.now += 60  # el envío "tarda" un minuto
            return super().send_notice(*a, **kw)

    spy = SlowSpy()
    c, sid = _setup(tmp_path, [V1, V2_CRITICAL], notifier=spy)
    c.pipeline.clock = clock
    c.pipeline.run(sid)
    res = c.pipeline.run(sid)
    event = c.repo.get_event(sid, res.event_id)
    assert len(spy.calls) == 1 and event.notification.status == "SENT"
    assert res.latency_ms < 60_000 and event.latency_ms <= res.latency_ms
    assert [s.model_dump() for s in event.trace] == res.trace
    assert all(s["step"] != "notice" for s in res.trace)


# ------------------------------------------------------- vigilancia programada
def test_scheduled_retry_window_and_stale_sending(tmp_path):
    spy = SpyNotifier(fail=1)
    c, sid = _setup(tmp_path, [V1, V2_CRITICAL], notifier=spy)
    first = run_scheduled(c)  # v1
    second = run_scheduled(c)  # crítico: el envío falla y no se reintenta en la misma pasada
    eid = next(r for r in c.repo.list_events_for_source(sid))
    assert first["notices_retried"] == 0 and second["notices_retried"] == 0
    assert (eid.notification.status, eid.notification.attempts) == ("PENDING", 1) and len(spy.calls) == 1
    eid = eid.event_id
    created = datetime.strptime(c.repo.get_event(sid, eid).created_at, FMT).replace(tzinfo=timezone.utc)

    assert retry_pending_notices(c, now=created + timedelta(hours=49)) == 0  # fuera de las 48 h
    # Un SENDING reciente es de otro proceso vivo; uno de más de 15 minutos se retoma.
    claimed = (created + timedelta(minutes=1)).strftime(FMT)
    assert c.repo.set_event_notification(sid, eid, {"status": "SENDING", "claimed_at": claimed}, "PENDING", 1)
    assert retry_pending_notices(c, now=created + timedelta(minutes=6)) == 0
    assert retry_pending_notices(c, now=created + timedelta(minutes=17)) == 1
    n = _notification(c, sid, eid)
    assert n.status == "SENT" and len(spy.calls) == 2
    third = run_scheduled(c)  # NO_CHANGE; nada pendiente
    assert third["notices_retried"] == 0 and len(spy.calls) == 2


# ------------------------------------------------------------------ SQLite
def test_sqlite_set_event_notification_is_conditional(tmp_path):
    repo = SqliteRepository(tmp_path / "n.db")
    plain = _event()
    repo.put_event(plain)
    assert not repo.set_event_notification("s1", plain.event_id, {"status": "SENDING"}, "PENDING", 0)
    e = _event(notification=Notification())
    repo.put_event(e)
    assert repo.get_event("s1", e.event_id).notification == Notification()  # round trip
    assert not repo.set_event_notification("s1", e.event_id, {"status": "SENDING"}, "PENDING", 1)
    assert not repo.set_event_notification("s1", e.event_id, {"status": "SENDING"}, "SENDING", 0)
    assert repo.set_event_notification("s1", e.event_id, {"status": "SENDING", "claimed_at": "t1"}, "PENDING", 0)
    assert not repo.set_event_notification("s1", e.event_id, {"status": "SENT"}, "SENDING", 0, "t0")
    assert repo.set_event_notification("s1", e.event_id, {"status": "SENT", "message_id": "m"}, "SENDING", 0, "t1")
    got = repo.get_event("s1", e.event_id).notification
    assert (got.status, got.claimed_at, got.message_id) == ("SENT", "t1", "m")
    assert not repo.set_event_notification("s1", "evt-20261213T120000Z-000000", {"status": "SENT"}, "PENDING", 0)


def test_sqlite_concurrent_claim_wins_once(tmp_path):
    repo = SqliteRepository(tmp_path / "cc.db")
    for _ in range(20):
        e = _event(notification=Notification())
        repo.put_event(e)
        results: list[bool] = []
        barrier = threading.Barrier(2)

        def worker(tag: str) -> None:
            barrier.wait()
            results.append(repo.set_event_notification(
                "s1", e.event_id, {"status": "SENDING", "claimed_at": tag}, "PENDING", 0))

        threads = [threading.Thread(target=worker, args=(t,)) for t in ("a", "b")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert sorted(results) == [False, True]


def test_concurrent_pipelines_send_once(tmp_path):
    """Dos procesos con la misma copia del Evento: solo uno envía (Req. 41.8)."""
    spy = SpyNotifier()
    c, sid, res = _critical(tmp_path, notifier=SpyNotifier(), manual_budget_s=2.0)  # queda PENDING
    c.pipeline.notifier = spy
    event = c.repo.get_event(sid, res.event_id)
    barrier = threading.Barrier(2)

    def worker() -> None:
        barrier.wait()
        c.pipeline.try_notice(event.model_copy(deep=True))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(spy.calls) == 1 and _notification(c, sid, res.event_id).status == "SENT"


# ------------------------------------------------------------------ API
def test_api_event_exposes_notification(tmp_path):
    c, sid, res = _critical(tmp_path)
    client = TestClient(create_app(c))
    data = client.get(f"/api/events/{sid}/{res.event_id}").json()
    n = data["notification"]
    assert n["status"] == "SENT" and n["recipient"] == "owner@example.com" and n["sent_at"]
    assert n["artifact_url"] and n["artifact_key"] in n["artifact_url"]
    eml = client.get(n["artifact_url"].removeprefix("http://localhost:8000"))
    assert eml.status_code == 200 and b"X-Norma-Clara: aviso" in eml.content

    # Sin Aviso: Evento de ruido
    c2, sid2 = _setup(tmp_path, [V1, V2_COSMETIC])
    c2.pipeline.run(sid2)
    noise = c2.pipeline.run(sid2)
    assert TestClient(create_app(c2)).get(f"/api/events/{sid2}/{noise.event_id}").json()["notification"] is None

    # Importado del historial
    c.repo.put_source(simple_source(SID, "CHILE_BCN", "bcn://1127890"))
    backfill_source(c, SID, HISTORY[SID], _no_network)
    imported = c.repo.list_events_for_source(SID)[-1]
    data = client.get(f"/api/events/{SID}/{imported.event_id}").json()
    assert data["ingest_mode"] == "BACKFILL" and data["notification"] is None
