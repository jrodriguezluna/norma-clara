"""Aviso por correo: reglas puras del núcleo (Req. 41.1 a 41.6, 41.8, 41.9)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from norma.adapters.local.object_store import LocalObjectStore
from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.core.notice import (
    CLOSING,
    NO_LINK,
    UNVERIFIED,
    build_notice,
    document_date_line,
    due_for_retry,
    next_notice_state,
    processed_at_chile,
    should_notify,
)
from norma.core.pipeline import Pipeline
from norma.models import ChangeRecord, Event, HumanReview, Notification, ProposedAction, TeamProfile, WatchSource

PBT = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
NOW = datetime(2026, 12, 13, 15, 0, tzinfo=timezone.utc)
REVIEW = HumanReview(decision="NOISE", reason="Regla interna.", reviewed_at="2026-12-14")
MARK = "¶"  # solo aparece en las citas, para detectar si alguna se coló en el cuerpo
PLAIN = st.text(alphabet="abcdefghijklmnñopqrstuvwxyzáéíóú ABCDEFGHIJ0123456789.,:-", min_size=1, max_size=40)
QUOTE = st.one_of(st.just(""), PLAIN.map(lambda t: MARK + t))
DAY = st.dates(min_value=datetime(2000, 1, 1).date(), max_value=datetime(2030, 12, 31).date()).map(str)
INSTANT = st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2030, 12, 31)).map(
    lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
)


class SpyNotifier:
    """Notificador espía: cuenta los envíos y falla los primeros `fail`."""

    service_label = "Correo espía"

    def __init__(self, fail: int = 0) -> None:
        self.calls: list[dict] = []
        self.fail = fail

    def send_notice(self, subject, body, recipient, ctx):
        self.calls.append({"subject": subject, "body": body, "recipient": recipient, "ctx": ctx})
        if len(self.calls) <= self.fail:
            raise RuntimeError("SES no disponible")
        return {"external_id": f"msg-{len(self.calls)}", "artifact_key": f"outbox/{ctx['source_id']}/{ctx['event_id']}/notice.eml"}


def _source(sid: str = "s1", connector: str = "CHILE_BCN", **kw) -> WatchSource:
    return WatchSource(
        source_id=sid,
        name=kw.pop("name", "Ley de pago a 30 días"),
        agency=kw.pop("agency", "BCN"),
        domain="LABORAL",
        source_url="https://x",
        connector_type=connector,
        team_profile=TeamProfile(owner_email=kw.pop("owner_email", "owner@example.com")),
        **kw,
    )


def _event(**kw) -> Event:
    base = dict(
        source_id="s1",
        event_id=f"evt-20261213T120000Z-{uuid.uuid4().hex[:6]}",
        event_type="CRITICAL",
        v1_ts="20261213T110000Z",
        v2_ts="20261213T120000Z",
        v1_label="v1",
        v2_label="v2",
        stage_stopped="STAGE_3_CRITICAL",
        severity="HIGH",
        summary_title="El plazo de pago baja a 30 días",
        business_impact="TEXTO DEL MODELO QUE NO DEBE SALIR",
        created_at="2026-12-13T15:00:00Z",
        published_at_v2="2026-12-12",
    )
    base.update(kw)
    return Event(**base)


# ------------------------------------------------------------------ Property 30
# Feature: norma-clara, Property 30: Solo los críticos detectados en vivo avisan
@PBT
@given(
    st.sampled_from(["CRITICAL", "NOISE"]),
    st.sampled_from(["LIVE", "SCHEDULED", "BACKFILL"]),
    st.booleans(),
    st.integers(min_value=1, max_value=4),
)
def test_only_live_criticals_notify_once(tmp_path, event_type, mode, reviewed, tries):
    event = _event(event_type=event_type, ingest_mode=mode, human_review=REVIEW if reviewed else None)
    expected = event_type == "CRITICAL" and mode in ("LIVE", "SCHEDULED") and not reviewed
    assert should_notify(event) is expected

    root = tmp_path / uuid.uuid4().hex
    repo = SqliteRepository(root / "state.db")
    repo.put_source(_source())
    spy = SpyNotifier()
    pipeline = Pipeline(repo, LocalObjectStore(root / "s3"), None, None, notifier=spy)
    if should_notify(event):
        event.notification = Notification(status="PENDING")
    repo.put_event(event)
    stale = event.model_copy(deep=True)
    for i in range(tries):
        # Alterna la copia leída antes del primer envío y la recién leída del repositorio.
        target = stale.model_copy(deep=True) if i % 2 else repo.get_event("s1", event.event_id)
        pipeline.try_notice(target, now=NOW)
    assert len(spy.calls) == (1 if expected else 0)
    stored = repo.get_event("s1", event.event_id).notification
    assert (stored.status if stored else None) == ("SENT" if expected else None)


# ------------------------------------------------------------------ Property 31
CHANGES = st.lists(st.tuples(QUOTE, QUOTE, st.booleans()), max_size=4).map(
    lambda xs: [
        ChangeRecord(clause_ref="art. 1", page_v1=1, page_v2=1, verbatim_before=b, verbatim_after=a,
                     delta_type="OTHER_OPERATIONAL", action_required="revisar", citation_verified=v)
        for b, a, v in xs
    ]
)


# Feature: norma-clara, Property 31: El Aviso dice la verdad sobre el Evento
@PBT
@given(
    st.from_regex(r"[a-z0-9][a-z0-9_-]{0,20}", fullmatch=True),
    st.integers(min_value=1, max_value=40),
    PLAIN,
    PLAIN,
    st.one_of(st.just(""), PLAIN),
    st.sampled_from(["CHILE_BCN", "CHILE_HTTP", "CHILE_ADUANA", "MANUAL"]),
    st.one_of(st.none(), DAY),
    INSTANT,
    st.tuples(st.booleans(), st.integers(min_value=0, max_value=30), st.integers(min_value=0, max_value=30)),
    CHANGES,
    st.sampled_from(["", "https://norma.example.cl", "https://norma.example.cl/"]),
    st.integers(min_value=0, max_value=3),
)
def test_notice_tells_the_truth(sid, n, name, agency, title, connector, published, created, trunc, changes, app_url, n_actions):
    truncated, sent, extra = trunc
    event = _event(
        source_id=sid, v2_label=f"v{n}", summary_title=title, published_at_v2=published, created_at=created,
        hunks_truncated=truncated, hunks_sent=sent, hunks_total=sent + extra, changes=changes,
        proposed_actions=[ProposedAction(action_id=f"a{i}", type="UPDATE_CHECKLIST", target_role="r")
                          for i in range(n_actions)],
    )
    source = _source(sid, connector, name=name, agency=agency)
    notice = build_notice(event, source, app_url)
    body = notice.body

    link = f"https://norma.example.cl/fuentes/{sid}/v{n}"
    if app_url:
        assert link in body and NO_LINK not in body
    else:
        assert "/fuentes/" not in body and NO_LINK in body
    processed = f"Procesada por Norma Clara el {processed_at_chile(created)} (hora de Chile)"
    assert processed in body
    doc_line = document_date_line(event, source)
    if published:
        y, m, d = published.split("-")
        assert doc_line in body and f"{d}-{m}-{y}" in doc_line and doc_line != processed
        assert doc_line.startswith("Vigente desde" if connector == "CHILE_BCN" else "Publicada el")
    else:
        assert doc_line is None and "Vigente desde" not in body and "Publicada el" not in body
    assert ("Análisis parcial:" in body) is truncated
    if truncated:
        assert f"se analizaron {sent} de {sent + extra} bloques modificados" in body
    assert (UNVERIFIED in body) is any(not c.citation_verified for c in changes)
    for c in changes:
        for quote in (c.verbatim_before, c.verbatim_after):
            if quote:
                assert quote not in body
    assert MARK not in body and event.business_impact not in body
    assert body.rstrip().endswith(CLOSING)
    assert " ".join(name.split()) in notice.subject and "\n" not in notice.subject


# ------------------------------------------------------------------ ejemplos
def test_notice_text_example():
    event = _event(
        hunks_truncated=True, hunks_sent=40, hunks_total=52,
        changes=[ChangeRecord(clause_ref="art. 2", page_v1=1, page_v2=1, verbatim_before="60 días",
                              verbatim_after="30 días", delta_type="DEADLINE_SHORTENED", action_required="x",
                              citation_verified=False)],
        proposed_actions=[ProposedAction(action_id="a1", type="DRAFT_EMAIL", target_role="Finanzas"),
                          ProposedAction(action_id="a2", type="UPDATE_CHECKLIST", target_role="x", status="DISMISSED")],
    )
    notice = build_notice(event, _source(), "https://app.example.cl")
    assert notice.subject == "Norma Clara: cambio crítico en Ley de pago a 30 días"
    assert notice.body.splitlines() == [
        "El plazo de pago baja a 30 días",
        "",
        "Fuente: Ley de pago a 30 días",
        "Organismo: BCN",
        "Urgencia: alta",
        "Vigente desde el 12-12-2026",
        "Procesada por Norma Clara el 13-12-2026 12:00 (hora de Chile)",
        "",
        "Análisis parcial: se analizaron 40 de 52 bloques modificados.",
        UNVERIFIED,
        "",
        "1 acción propuesta espera tu aprobación en la app. Nada se envía sin que la apruebes.",
        "",
        "Revisa el cambio: https://app.example.cl/fuentes/s1/v2",
        "",
        CLOSING,
    ]


def test_notice_state_transitions():
    pending = Notification()
    claimed = next_notice_state(pending, "claim", NOW)
    assert claimed.status == "SENDING" and claimed.claimed_at == "2026-12-13T15:00:00Z"
    sent = next_notice_state(claimed, "sent", NOW, recipient="o@x.cl", message_id="m", artifact_key="k")
    assert (sent.status, sent.sent_at, sent.message_id, sent.artifact_key) == ("SENT", "2026-12-13T15:00:00Z", "m", "k")
    with pytest.raises(ValueError):
        next_notice_state(sent, "claim", NOW)
    state = pending
    for expected in ("PENDING", "PENDING", "FAILED"):
        state = next_notice_state(next_notice_state(state, "claim", NOW), "failed", NOW, reason="x" * 500)
        assert state.status == expected and state.claimed_at is None and len(state.reason) == 200
    assert state.attempts == 3
    skipped = next_notice_state(claimed, "skipped", NOW, reason="DAILY_CAP")
    assert (skipped.status, skipped.reason) == ("SKIPPED", "DAILY_CAP")


def test_due_for_retry_window_and_stale_sending():
    def ev(created: datetime, **n):
        return _event(created_at=created.strftime("%Y-%m-%dT%H:%M:%SZ"), notification=Notification(**n))

    fmt = "%Y-%m-%dT%H:%M:%SZ"
    assert due_for_retry(ev(NOW - timedelta(hours=47)), NOW)
    assert not due_for_retry(ev(NOW - timedelta(hours=49)), NOW)
    assert due_for_retry(ev(NOW, status="SENDING", claimed_at=(NOW - timedelta(minutes=16)).strftime(fmt)), NOW)
    assert not due_for_retry(ev(NOW, status="SENDING", claimed_at=(NOW - timedelta(minutes=5)).strftime(fmt)), NOW)
    for status in ("SENT", "FAILED", "SKIPPED"):
        assert not due_for_retry(ev(NOW, status=status), NOW)
    assert not due_for_retry(_event(), NOW)  # sin Estado_del_Aviso (importado o anterior)


def test_settings_read_notice_env(monkeypatch):
    from norma.config import Settings

    monkeypatch.setenv("APP_URL", " https://app.example.cl/ ")
    monkeypatch.setenv("DAILY_NOTICE_CAP", "4")
    s = Settings.from_env()
    assert (s.app_url, s.daily_notice_cap) == ("https://app.example.cl", 4)
    monkeypatch.delenv("APP_URL")
    monkeypatch.delenv("DAILY_NOTICE_CAP")
    s = Settings.from_env()
    assert (s.app_url, s.daily_notice_cap, s.daily_email_cap) == ("", 10, 20)
