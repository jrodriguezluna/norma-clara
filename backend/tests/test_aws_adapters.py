"""Adaptadores AWS probados con moto (sin cuenta real)."""
import os
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from hypothesis import HealthCheck, given, settings
from moto import mock_aws

from norma.adapters.aws.actions import AwsActionAdapter, reminder_time
from norma.adapters.aws.dynamo_repo import DynamoRepository
from norma.adapters.aws.s3_store import S3_CONFIG, S3ObjectStore
from norma.adapters.aws.textract_ocr import TextractOcr
from norma.models import Event, ProposedAction, Version, WatchSource

from .test_local_adapters import SOURCES

REGION = "us-east-1"


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    for k, v in {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_DEFAULT_REGION": REGION}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("AWS_PROFILE", raising=False)


def create_tables(ddb):
    ddb.create_table(
        TableName="WatchSources", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "source_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "source_id", "AttributeType": "S"}],
    )
    ddb.create_table(
        TableName="DocumentVersions", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "source_id", "KeyType": "HASH"}, {"AttributeName": "version_ts", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "source_id", "AttributeType": "S"},
                              {"AttributeName": "version_ts", "AttributeType": "S"}],
    )
    ddb.create_table(
        TableName="ComplianceEvents", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "source_id", "KeyType": "HASH"}, {"AttributeName": "event_id", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "source_id", "AttributeType": "S"},
                              {"AttributeName": "event_id", "AttributeType": "S"},
                              {"AttributeName": "event_type", "AttributeType": "S"},
                              {"AttributeName": "created_at", "AttributeType": "S"}],
        GlobalSecondaryIndexes=[{
            "IndexName": "StatusIndex",
            "KeySchema": [{"AttributeName": "event_type", "KeyType": "HASH"},
                          {"AttributeName": "created_at", "KeyType": "RANGE"}],
            "Projection": {"ProjectionType": "ALL"},
        }],
    )
    ddb.create_table(
        TableName="CheckRuns", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}],
    )


@pytest.fixture
def aws():
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name=REGION)
        create_tables(ddb)
        s3 = boto3.client("s3", region_name=REGION, config=S3_CONFIG)
        s3.create_bucket(Bucket="norma-test")
        repo = DynamoRepository("WatchSources", "DocumentVersions", "ComplianceEvents", resource=ddb)
        store = S3ObjectStore("norma-test", client=s3)
        yield repo, store


def _source(sid="s1", **kw):
    return WatchSource(source_id=sid, name="n", agency="a", domain="ADUANA", source_url="https://x",
                       connector_type="MANUAL", **kw)


# Feature: norma-clara, Property 16: Round trip de persistencia de fuentes (DynamoDB simulado)
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(SOURCES)
def test_source_round_trip_dynamo(aws, source):
    repo, _ = aws
    repo.put_source(source)
    assert repo.get_source(source.source_id) == source


def test_s3_store_presigned_inline(aws):
    _, store = aws
    store.put("raw/s1/20261213T000000Z.pdf", b"%PDF-1.7", "application/pdf")
    assert store.exists("raw/s1/20261213T000000Z.pdf") and not store.exists("raw/s1/nada.pdf")
    url = store.presigned_url("raw/s1/20261213T000000Z.pdf")
    q = parse_qs(urlparse(url).query)
    assert q["response-content-type"] == ["application/pdf"]
    assert q["response-content-disposition"][0].startswith("inline")
    assert q["X-Amz-Expires"] == ["900"]
    with pytest.raises(KeyError):
        store.get("raw/s1/nada.pdf")
    assert store.delete_prefix("raw/s1/") == 1


def test_dynamo_conditional_source_update_and_counters(aws):
    repo, _ = aws
    repo.put_source(_source())
    assert repo.update_source_version("s1", None, "sha1", "v1", "20261213T000000Z", "OK")
    assert not repo.update_source_version("s1", None, "sha2", "v2", "20261213T000001Z", None)
    assert not repo.update_source_version("s1", "otro", "sha2", "v2", "20261213T000001Z", None)
    assert repo.update_source_version("s1", "sha1", "sha2", "v2", "20261213T000001Z", None)
    assert repo.get_source("s1").latest_version_ts == "20261213T000001Z"
    repo.incr_noise("s1")
    repo.incr_noise("s1")
    assert repo.get_source("s1").noise_discarded_count == 2
    assert [repo.incr_counter("email_count#2026-12-13") for _ in range(3)] == [1, 2, 3]
    repo.put_meta("last_demo_reset_at", "10.5")
    assert repo.get_meta("last_demo_reset_at") == "10.5"
    assert [s.source_id for s in repo.list_sources()] == ["s1"]
    repo.append_checklist("s1", {"item_label": "x", "priority": "HIGH", "source_url": "https://x"})
    assert repo.get_source("s1").checklist[0].item_label == "x"


def test_dynamo_versions_and_events(aws):
    repo, _ = aws
    v = Version(source_id="s1", version_ts="20261213T000001Z", version_label="v2", sha256="abc",
                s3_raw_key="raw", s3_parsed_key="parsed", page_count=3, pipeline_outcome="ANALYSIS_FAILED")
    repo.put_version(v)
    with pytest.raises(FileExistsError):
        repo.put_version(v)
    assert repo.find_pending_version("s1", "abc") == v
    repo.update_version_outcome("s1", v.version_ts, "SUBSTANTIVE_CHANGE")
    assert repo.find_pending_version("s1", "abc") is None

    for i, ts in enumerate(["2026-12-13T10:00:00Z", "2026-12-13T12:00:00Z"]):
        repo.put_event(Event(source_id="s1", event_id=f"evt-20261213T00000{i}Z-00000{i}", event_type="NOISE",
                             created_at=ts, v1_ts="a", v2_ts="b", stage_stopped="STAGE_1_DIFF",
                             token_reduction_pct=97.2))
    events = repo.list_events_by_type("NOISE")
    assert [e.created_at for e in events] == ["2026-12-13T12:00:00Z", "2026-12-13T10:00:00Z"]
    assert events[0].token_reduction_pct == 97.2
    repo.delete_source_data("s1")
    assert repo.list_events_by_type("NOISE") == [] and repo.get_version("s1", v.version_ts) is None


def test_dynamo_round_trip_of_human_review(aws):
    """Paridad con SQLite: el Evento reclasificado por una persona vuelve igual (Req. 30.10)."""
    from .test_human_review import reviewed_event

    repo, _ = aws
    e = reviewed_event()
    repo.put_event(e)
    got = repo.get_event("s1", e.event_id)
    assert got == e and got.human_review.discarded_actions == 2
    assert repo.list_events_by_type("NOISE")[0].human_review == e.human_review
    assert repo.list_events_by_type("CRITICAL") == []


def test_dynamo_action_transition_is_conditional(aws):
    repo, _ = aws
    repo.put_event(Event(source_id="s1", event_id="evt-20261213T000000Z-abcdef", event_type="CRITICAL",
                         v1_ts="a", v2_ts="b", stage_stopped="STAGE_3_CRITICAL",
                         proposed_actions=[ProposedAction(action_id="a1", type="DRAFT_EMAIL", target_role="x"),
                                           ProposedAction(action_id="a2", type="UPDATE_CHECKLIST", target_role="y")]))
    # moto no serializa escrituras concurrentes; se verifica la condición en secuencia.
    eid = "evt-20261213T000000Z-abcdef"
    first = repo.transition_action("s1", eid, "a2", "DISPATCHED", {"dispatched_at": "now"})
    second = repo.transition_action("s1", eid, "a2", "DISMISSED", {})
    assert (first, second) == (True, False)
    event = repo.get_event("s1", "evt-20261213T000000Z-abcdef")
    assert [a.status for a in event.proposed_actions] == ["PENDING_APPROVAL", "DISPATCHED"]
    assert event.proposed_actions[1].dispatched_at == "now"


def test_ses_and_scheduler_adapter(aws):
    repo, store = aws
    repo.put_source(_source())
    ses = boto3.client("ses", region_name=REGION)
    ses.verify_email_identity(EmailAddress="alertas@norma.cl")
    ses.verify_email_identity(EmailAddress="owner@example.com")
    scheduler = boto3.client("scheduler", region_name=REGION)
    scheduler.create_schedule_group(Name="norma-clara")
    adapter = AwsActionAdapter(
        store=store, repo=repo, sender="alertas@norma.cl",
        scheduler_role_arn="arn:aws:iam::123456789012:role/scheduler", schedule_group="norma-clara",
        ses_client=boto3.client("sesv2", region_name=REGION), scheduler_client=scheduler,
        now=lambda: datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc),
    )
    ctx = {"source_id": "s1", "event_id": "evt-20261213T000000Z-abcdef", "action_id": "act-1", "source_name": "n"}
    r = adapter.draft_email("Asunto", "Cuerpo", "owner@example.com", ctx)
    assert r["external_id"] and b"Subject: Asunto" in store.get(r["artifact_key"])

    r = adapter.create_deadline_event("Plazo", "2027-03-15", "desc", "owner@example.com", {**ctx, "action_id": "act-2"})
    sched = scheduler.get_schedule(Name=r["external_id"], GroupName="norma-clara")
    assert sched["ScheduleExpression"] == "at(2027-03-14T09:00:00)"
    assert sched["ScheduleExpressionTimezone"] == "America/Santiago"
    assert sched["Target"]["Arn"] == "arn:aws:scheduler:::aws-sdk:sesv2:sendEmail"
    assert sched["ActionAfterCompletion"] == "DELETE"
    assert store.exists(r["artifact_key"])

    adapter.update_checklist("s1", "Revisar", "HIGH", "https://x", {**ctx, "action_id": "act-3"})
    assert repo.get_source("s1").checklist[0].item_label == "Revisar"


def test_reminder_time_rules():
    now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
    assert reminder_time(date(2027, 3, 15), now).strftime("%Y-%m-%dT%H:%M") == "2027-03-14T09:00"
    soon = reminder_time(date(2026, 12, 13), now)  # el día anterior ya pasó → ahora + 5 min
    assert abs((soon - now).total_seconds() - 300) < 2


def test_textract_ocr_joins_lines():
    class Fake:
        def detect_document_text(self, Document):
            assert Document["Bytes"] == b"png"
            return {"Blocks": [{"BlockType": "PAGE"}, {"BlockType": "LINE", "Text": "Hola"},
                               {"BlockType": "WORD", "Text": "Hola"}, {"BlockType": "LINE", "Text": "mundo"}]}

    assert TextractOcr(client=Fake()).ocr_page(b"png") == "Hola\nmundo"


def test_aws_container_builds_pipeline(aws, monkeypatch):
    from norma.config import Settings
    from norma.container import build_container

    cfg = Settings(app_mode="aws", bedrock_mode="mock", bucket_name="norma-test")
    c = build_container(cfg)
    assert type(c.repo).__name__ == "DynamoRepository" and type(c.store).__name__ == "S3ObjectStore"
    assert os.environ["AWS_DEFAULT_REGION"] == REGION


def test_dynamo_check_runs_and_versions_list(aws):
    from norma.models import CheckResult, CheckRun

    repo, _ = aws
    runs = [CheckRun(trigger="SCHEDULED", started_at=f"2026-12-1{i}T06:00:00Z",
                     results=[CheckResult(source_id="s1", outcome="NO_CHANGE")]) for i in range(3)]
    for r in runs:
        repo.put_check_run(r)
    got = repo.list_check_runs()
    assert [r.started_at for r in got] == [r.started_at for r in reversed(runs)]
    assert got[0].results[0].outcome == "NO_CHANGE"
    assert [r.started_at for r in repo.list_check_runs(before="2026-12-12T00:00:00Z")] == ["2026-12-11T06:00:00Z", "2026-12-10T06:00:00Z"]
    item = repo.check_runs.get_item(Key={"pk": "RUN", "sk": f"{runs[0].started_at}#{runs[0].run_id}"})["Item"]
    assert int(item["expires_at"]) > 0


# ------------------------------------------------------------- Aviso por correo
def test_dynamo_set_event_notification_is_conditional(aws):
    """Paridad con SQLite (Req. 41.8): reclamo PENDING → SENDING una sola vez."""
    from norma.models import Notification

    from .test_notice import _event

    repo, _ = aws
    plain = _event()
    repo.put_event(plain)
    assert not repo.set_event_notification("s1", plain.event_id, {"status": "SENDING"}, "PENDING", 0)
    e = _event(notification=Notification())
    repo.put_event(e)
    assert repo.get_event("s1", e.event_id).notification == Notification()  # round trip
    assert not repo.set_event_notification("s1", e.event_id, {"status": "SENDING"}, "PENDING", 1)
    # moto no serializa escrituras concurrentes; dos reclamos con la misma lectura, en secuencia.
    claim = {"status": "SENDING", "claimed_at": "2026-12-13T15:00:00Z"}
    assert repo.set_event_notification("s1", e.event_id, claim, "PENDING", 0)
    assert not repo.set_event_notification("s1", e.event_id, claim, "PENDING", 0)
    assert not repo.set_event_notification("s1", e.event_id, {"status": "SENT"}, "SENDING", 0, "otro")
    assert repo.set_event_notification(
        "s1", e.event_id, {"status": "SENT", "message_id": "m", "sent_at": "2026-12-13T15:00:01Z"},
        "SENDING", 0, "2026-12-13T15:00:00Z",
    )
    got = repo.get_event("s1", e.event_id).notification
    assert (got.status, got.message_id, got.attempts) == ("SENT", "m", 0)
    listed = {ev.event_id: ev for ev in repo.list_events_by_type("CRITICAL")}
    assert listed[e.event_id].notification == got and listed[plain.event_id].notification is None
    assert not repo.set_event_notification("s1", "evt-20261213T120000Z-000000", {"status": "SENT"}, "PENDING", 0)


def test_ses_notifier_sends_and_keeps_eml(aws):
    from norma.adapters.aws.notifier import SesNotifier
    from norma.ports import AdapterError

    _, store = aws
    ses = boto3.client("ses", region_name=REGION)
    ses.verify_email_identity(EmailAddress="alertas@norma.cl")
    ses.verify_email_identity(EmailAddress="owner@example.com")
    notifier = SesNotifier(store, "alertas@norma.cl", ses_client=boto3.client("sesv2", region_name=REGION))
    ctx = {"source_id": "s1", "event_id": "evt-20261213T000000Z-abcdef"}
    r = notifier.send_notice("Norma Clara: cambio crítico en Ley", "Cuerpo con tildes: acción", "owner@example.com", ctx)
    assert r["external_id"] and r["artifact_key"] == "outbox/s1/evt-20261213T000000Z-abcdef/notice.eml"
    eml = store.get(r["artifact_key"])
    assert b"X-Norma-Clara: aviso" in eml and f"<{r['external_id']}>".encode() in eml
    with pytest.raises(AdapterError, match="SES_SENDER"):
        SesNotifier(store, "", ses_client=boto3.client("sesv2", region_name=REGION)).send_notice("a", "b", "c", ctx)


def test_ses_success_survives_failed_eml_copy():
    from unittest.mock import Mock

    from norma.adapters.aws.notifier import SesNotifier

    store = Mock()
    store.put.side_effect = OSError("S3 unavailable")
    ses = Mock()
    ses.send_email.return_value = {"MessageId": "accepted-by-ses"}
    ctx = {"source_id": "s1", "event_id": "evt-20261213T000000Z-abcdef", "action_id": "a1"}
    for send in (SesNotifier(store, "alertas@norma.cl", ses_client=ses).send_notice,
                 AwsActionAdapter(store, Mock(), "alertas@norma.cl", "", "", ses_client=ses).draft_email):
        assert send("Asunto", "Cuerpo", "owner@example.com", ctx) == {
            "external_id": "accepted-by-ses", "artifact_key": None,
        }
    assert ses.send_email.call_count == 2


def test_aws_container_uses_ses_notifier(aws):
    from norma.config import Settings
    from norma.container import build_container

    c = build_container(Settings(app_mode="aws", bedrock_mode="mock", bucket_name="norma-test",
                                 ses_sender="alertas@norma.cl", app_url="https://app.example.cl",
                                 daily_notice_cap=7))
    assert type(c.notifier).__name__ == "SesNotifier" and c.pipeline.notifier is c.notifier
    assert (c.pipeline.app_url, c.pipeline.notice_cap) == ("https://app.example.cl", 7)
