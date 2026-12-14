from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from norma.api.app import create_app
from norma.demo import reset_demo

from .helpers import SAMPLES, make_pdf


@pytest.fixture
def client(seeded):
    return TestClient(create_app(seeded))


@pytest.fixture
def critical(client, seeded):
    client.post("/api/sources/demo-case-3/check")
    res = client.post("/api/sources/demo-case-3/check").json()
    assert res["outcome"] == "CRITICAL"
    return res["event_id"]


def _actions_url(eid, aid, op):
    return f"/api/events/demo-case-3/{eid}/actions/{aid}/{op}"


def test_radar_metrics_and_critical_pending(client, critical):
    data = client.get("/api/radar").json()
    assert data["metrics"]["watched"] == 4 and data["metrics"]["critical_pending"] == 1
    src = next(s for s in data["sources"] if s["source_id"] == "demo-case-3")
    assert src["current_status"] == "CRITICAL_CHANGE" and src["latest_critical_event_id"] == critical
    assert "latest_published_at" in src


def test_check_response_shape_and_404(client):
    res = client.post("/api/sources/demo-case-1/check").json()
    for key in ("stage_stopped", "outcome", "event_id", "token_reduction_pct", "latency_ms", "analysis_cached", "stages"):
        assert key in res
    assert client.post("/api/sources/no-existe/check").status_code == 404
    assert client.post("/api/sources/BAD ID/check").status_code in (404, 422)


def test_aws_demo_blocks_writes_and_hides_private_email_data(seeded, critical):
    seeded.settings = replace(seeded.settings, app_mode="aws", deployment_profile="demo")
    client = TestClient(create_app(seeded))
    assert client.get("/api/health").json()["read_only"] is True
    detail = client.get(f"/api/events/demo-case-3/{critical}").json()
    assert "owner_email" not in detail["source"]
    assert detail["presigned_url_v2"]
    assert all("external_url" not in action for action in detail["proposed_actions"])
    assert all("team_profile" not in s for s in client.get("/api/radar").json()["sources"])
    action = detail["proposed_actions"][0]["action_id"]
    assert client.get(_actions_url(critical, action, "ics")).status_code == 403
    for path in ("/api/demo/reset", "/api/sources/demo-case-3/check", _actions_url(critical, action, "dispatch")):
        assert client.post(path).status_code == 403


def test_event_detail_urls_and_pdf_headers(client, critical):
    data = client.get(f"/api/events/demo-case-3/{critical}").json()
    assert data["presigned_url_v1"] and data["presigned_url_v2"]
    assert data["v1_page_count"] == 53
    path = data["presigned_url_v2"].replace("http://localhost:8000", "")
    pdf = client.get(path)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("inline")
    assert client.get("/api/events/demo-case-3/evt-20261213T000000Z-000000").status_code == 404
    assert client.get("/api/events/demo-case-3/not-an-event").status_code == 422
    assert client.get("/api/local-files/state.db").status_code == 404


def test_dispatch_email_then_double_dispatch_409(client, seeded, critical):
    r = client.post(_actions_url(critical, "act-1", "dispatch"), json={"edited_payload": {"subject": "Editado"}})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "DISPATCHED" and body["dispatched_at"] and body["artifact_key"].endswith(".eml")
    assert body["external_url"]
    eml = seeded.store.get(body["artifact_key"]).decode()
    assert "Subject: Editado" in eml and "To: owner@example.com" in eml
    assert client.post(_actions_url(critical, "act-1", "dispatch"), json={}).status_code == 409
    assert client.post(_actions_url(critical, "act-1", "dismiss")).status_code == 409


def test_edited_payload_extra_field_is_422(client, critical):
    r = client.post(_actions_url(critical, "act-1", "dispatch"),
                    json={"edited_payload": {"subject": "x", "recipient": "atacante@evil.com"}})
    assert r.status_code == 422
    r = client.post(_actions_url(critical, "act-1", "dispatch"), json={"edited_payload": {"subject": "x" * 201}})
    assert r.status_code == 422


def test_deadline_event_validation_and_ics(client, critical):
    url = _actions_url(critical, "act-2", "dispatch")
    assert client.post(url, json={"edited_payload": {"due_date": "mañana"}}).status_code == 422
    assert client.post(url, json={"edited_payload": {"due_date": "2020-01-01"}}).status_code == 422
    assert client.get(_actions_url(critical, "act-2", "ics")).status_code == 409
    r = client.post(url, json={})
    assert r.status_code == 200 and r.json()["status"] == "DISPATCHED"
    ics = client.get(_actions_url(critical, "act-2", "ics"))
    assert ics.status_code == 200 and ics.headers["content-type"].startswith("text/calendar")
    assert "DTSTART;VALUE=DATE:20270315" in ics.text


def test_dismiss_and_status_back_to_ok(client, seeded, critical):
    assert client.post(_actions_url(critical, "act-1", "dismiss")).json()["status"] == "DISMISSED"
    assert client.post(_actions_url(critical, "act-2", "dismiss")).status_code == 200
    assert seeded.repo.get_source("demo-case-3").current_status == "CRITICAL_CHANGE"
    r = client.post(_actions_url(critical, "act-3", "dispatch"), json={})
    assert r.status_code == 200
    assert seeded.repo.get_source("demo-case-3").current_status == "OK"
    assert seeded.repo.get_source("demo-case-3").checklist[0].priority == "HIGH"
    assert client.get("/api/radar").json()["metrics"]["critical_pending"] == 0


def test_daily_email_cap_429(client, seeded, critical):
    seeded.dispatcher.daily_email_cap = 0
    r = client.post(_actions_url(critical, "act-1", "dispatch"), json={})
    assert r.status_code == 429
    event = seeded.repo.get_event("demo-case-3", critical)
    assert event.proposed_actions[0].status == "PENDING_APPROVAL"
    # el checklist no consume correos
    assert client.post(_actions_url(critical, "act-3", "dispatch"), json={}).status_code == 200


def test_adapter_failure_502_restores_pending(client, seeded, critical):
    def boom(*args, **kwargs):
        raise RuntimeError("SES caído")

    seeded.dispatcher.adapter.draft_email = boom
    r = client.post(_actions_url(critical, "act-1", "dispatch"), json={})
    assert r.status_code == 502 and "No se pudo ejecutar" in r.json()["detail"]
    action = seeded.repo.get_event("demo-case-3", critical).proposed_actions[0]
    assert action.status == "PENDING_APPROVAL" and action.dispatched_at is None


def test_unknown_action_404(client, critical):
    assert client.post(_actions_url(critical, "act-9", "dispatch"), json={}).status_code == 404


def test_noise_log_ordered(client):
    client.post("/api/sources/demo-case-2/check")
    client.post("/api/sources/demo-case-2/check")
    data = client.get("/api/noise-log").json()
    assert data["total"] == 1 and data["events"][0]["alerts_sent"] == 0
    assert data["events"][0]["stage_stopped"] == "STAGE_1_DIFF"


def test_upload_rules(client):
    pdf = make_pdf([["uno dos"], ["tres"], ["cuatro"]])
    assert client.post("/api/sources/demo-case-1/upload", files={"file": ("a.pdf", pdf)}).status_code == 409
    assert client.post("/api/sources/manual-upload/upload", files={"file": ("a.pdf", b"hola")}).status_code == 422
    big = b"%PDF" + b"0" * (4 * 1024 * 1024)
    assert client.post("/api/sources/manual-upload/upload", files={"file": ("a.pdf", big)}).status_code == 413
    assert client.post("/api/sources/no-existe/upload", files={"file": ("a.pdf", pdf)}).status_code == 404
    r = client.post("/api/sources/manual-upload/upload", files={"file": ("a.pdf", pdf, "application/pdf")})
    assert r.status_code == 200 and r.json()["outcome"] == "INITIAL_SNAPSHOT"


def test_demo_reset_only_demo_and_rate_limited(client, seeded):
    pdf = make_pdf([["uno dos"], ["tres"], ["cuatro"]])
    client.post("/api/sources/manual-upload/upload", files={"file": ("a.pdf", pdf, "application/pdf")})
    manual_before = seeded.repo.get_source("manual-upload")

    r = client.post("/api/demo/reset")
    assert r.status_code == 200, r.text
    assert client.post("/api/demo/reset").status_code == 429

    assert seeded.repo.get_source("manual-upload") == manual_before
    s1, s2, s3 = (seeded.repo.get_source(f"demo-case-{i}") for i in (1, 2, 3))
    assert s1.latest_version_label == "v1" and s1.demo_cursor == 1
    assert s3.latest_version_label == "v1" and s3.demo_cursor == 1 and s3.current_status == "OK"
    assert s2.current_status == "NOISE_FILTERED" and s2.noise_discarded_count == 1
    assert client.get("/api/noise-log").json()["total"] == 1

    # el siguiente ciclo del caso 3 produce el cambio crítico
    assert client.post("/api/sources/demo-case-3/check").json()["outcome"] == "CRITICAL"


def test_reset_clears_previous_events_and_artifacts(client, seeded, critical):
    r = client.post(_actions_url(critical, "act-1", "dispatch"), json={})
    key = r.json()["artifact_key"]
    assert seeded.store.exists(key)
    reset_demo(seeded, cooldown_s=0)
    assert not seeded.store.exists(key)
    assert seeded.repo.get_event("demo-case-3", critical) is None
    assert seeded.repo.list_events_by_type("CRITICAL") == []


def test_cors_allows_localhost_only(client):
    ok = client.options("/api/radar", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/api/radar", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert bad.headers.get("access-control-allow-origin") is None


def test_samples_are_official_and_long_enough():
    import fitz

    for case in ("case_1_no_change", "case_2_cosmetic_noise", "case_3_critical_change"):
        for pdf in (SAMPLES / case).glob("v*.pdf"):
            assert fitz.open(pdf).page_count >= 3


def test_manual_check_is_limited_to_one_per_minute(seeded):
    """Req. 32.4: dos revisiones manuales seguidas de la misma fuente → 429 sin consultar el portal."""
    import dataclasses

    seeded.settings = dataclasses.replace(seeded.settings, manual_check_cooldown_s=60)
    client = TestClient(create_app(seeded))
    assert client.post("/api/sources/demo-case-1/check").status_code == 200
    r = client.post("/api/sources/demo-case-1/check")
    assert r.status_code == 429 and r.json()["detail"] == "Esta fuente se revisó hace menos de un minuto"
    # Otra fuente no se ve afectada, y la revisión manual quedó registrada.
    assert client.post("/api/sources/demo-case-2/check").status_code == 200
    runs = seeded.repo.list_check_runs()
    assert [r.trigger for r in runs] == ["MANUAL", "MANUAL"]
    assert client.post("/api/sources/no-existe/check").status_code == 404
