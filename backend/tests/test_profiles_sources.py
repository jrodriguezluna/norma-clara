"""Perfiles de despliegue (Req. 23) y Archivo_de_Fuentes (Req. 24)."""
import dataclasses
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from norma.api.app import create_app
from norma.config import REPO_ROOT, Settings
from norma.container import build_container
from norma.demo import upsert_sources
from norma.sources_file import SourcesFileError, load_sources_file, parse_sources

from .helpers import SAMPLE_SOURCES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

DEMO_IDS = ["demo-case-1", "demo-case-2", "demo-case-3", "manual-upload"]


# ------------------------------------------------------------------ perfiles
def test_profile_defaults_to_demo(monkeypatch):
    monkeypatch.delenv("DEPLOYMENT_PROFILE", raising=False)
    assert Settings.from_env().deployment_profile == "demo"
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "Produccion")
    assert Settings.from_env().deployment_profile == "produccion"


def test_invalid_profile_fails_at_startup(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "staging")
    with pytest.raises(ValueError, match="demo, produccion"):
        Settings.from_env()


def _client(settings, profile):
    c = build_container(dataclasses.replace(settings, deployment_profile=profile))
    upsert_sources(c.repo, load_sources_file(SAMPLE_SOURCES, owner_email="owner@example.com"))
    return c, TestClient(create_app(c))


def test_health_reports_profile(settings):
    for profile in ("demo", "produccion"):
        _, client = _client(settings, profile)
        assert client.get("/api/health").json()["deployment_profile"] == profile


def test_reset_is_404_in_produccion_without_touching_data(settings):
    c, client = _client(settings, "produccion")
    client.post("/api/sources/demo-case-3/check")
    before = c.repo.get_source("demo-case-3")
    r = client.post("/api/demo/reset")
    assert r.status_code == 404
    assert c.repo.get_source("demo-case-3") == before
    assert c.repo.get_meta("last_demo_reset_at") is None


def test_reset_still_works_in_demo(settings):
    _, client = _client(settings, "demo")
    assert client.post("/api/demo/reset").status_code == 200


def test_email_cap_applies_in_produccion(settings):
    c, client = _client(settings, "produccion")
    client.post("/api/sources/demo-case-3/check")
    eid = client.post("/api/sources/demo-case-3/check").json()["event_id"]
    c.dispatcher.daily_email_cap = 0
    r = client.post(f"/api/events/demo-case-3/{eid}/actions/act-1/dispatch", json={})
    assert r.status_code == 429


# --------------------------------------------------------- archivo de fuentes
def test_sample_sources_file_matches_expected_sources():
    sources = load_sources_file(SAMPLE_SOURCES, owner_email="owner@example.com")
    assert [s.source_id for s in sources] == DEMO_IDS
    assert [s.connector_type for s in sources] == ["DEMO", "DEMO", "DEMO", "MANUAL"]
    assert sources[2].source_url == "demo://case_3_critical_change"
    assert all(s.team_profile.owner_email == "owner@example.com" for s in sources)
    # defaults.team_profile se aplica y la entrada puede sobrescribirlo
    assert sources[0].team_profile.target_deadline == "2027-03-15"
    assert sources[3].team_profile.company_role == "Proveedor TI"


def test_public_demo_uses_only_real_sources():
    """Req. 26.1, 26.4: la demo pública no registra fuentes DEMO y cada fuente enlaza a su página oficial."""
    sources = load_sources_file(owner_email="owner@example.com")
    assert sources and all(s.connector_type != "DEMO" for s in sources)
    assert all(s.reference_url for s in sources if s.connector_type != "MANUAL")
    assert {s.domain for s in sources} >= {"ADUANA", "LICITACION", "LABORAL"}


def test_example_sources_file_is_valid():
    sources = load_sources_file(REPO_ROOT / "config" / "sources.example.yaml")
    types = {s.connector_type for s in sources}
    assert {"CHILE_ADUANA", "CHILE_MP"} <= types
    assert sources[1].team_profile.owner_email == "licitaciones@miempresa.cl"
    assert sources[0].team_profile.owner_email == "compliance@miempresa.cl"


def _entry(**kw):
    base = {"source_id": "s-1", "name": "n", "agency": "a", "domain": "ADUANA",
            "connector_type": "CHILE_ADUANA", "source_url": "https://www.aduana.cl/x.pdf"}
    return {**base, **kw}


def test_invalid_entry_reports_position_and_field():
    data = {"sources": [_entry(), _entry(source_id="s-2", connector_type="FTP")]}
    with pytest.raises(SourcesFileError, match=r"Entrada 2 \(source_id=s-2\): campo 'connector_type'"):
        parse_sources(data, "a@b.cl")


def test_missing_owner_email_fails(monkeypatch):
    monkeypatch.delenv("OWNER_EMAIL", raising=False)
    with pytest.raises(SourcesFileError, match="owner_email"):
        parse_sources({"sources": [_entry()]})
    monkeypatch.setenv("OWNER_EMAIL", "env@b.cl")
    assert parse_sources({"sources": [_entry()]})[0].team_profile.owner_email == "env@b.cl"


def test_rejects_unknown_fields_duplicates_and_empty():
    with pytest.raises(SourcesFileError, match="no permitidos: last_sha256"):
        parse_sources({"sources": [_entry(last_sha256="x")]}, "a@b.cl")
    with pytest.raises(SourcesFileError, match="repetido"):
        parse_sources({"sources": [_entry(), _entry()]}, "a@b.cl")
    with pytest.raises(SourcesFileError, match="sources"):
        parse_sources({"sources": []}, "a@b.cl")


def test_seed_writes_nothing_when_file_is_invalid(tmp_path, monkeypatch, settings):
    import seed

    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "sources:\n"
        "  - {source_id: ok-1, name: n, agency: a, domain: ADUANA, connector_type: MANUAL, source_url: 'upload://ok-1'}\n"
        "  - {source_id: BAD ID, name: n, agency: a, domain: ADUANA, connector_type: MANUAL, source_url: x}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", settings.local_data_dir)
    assert seed.main(["--sources", str(bad), "--owner-email", "a@b.cl"]) == 1
    repo = build_container(settings).repo
    assert repo.list_sources() == []


def test_seed_loads_file_and_is_idempotent(monkeypatch, settings):
    import seed

    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", settings.local_data_dir)
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "demo")
    assert seed.main(["--sources", str(SAMPLE_SOURCES), "--owner-email", "a@b.cl", "--reset"]) == 0
    repo = build_container(settings).repo
    state = repo.get_source("demo-case-2")
    assert state.noise_discarded_count == 1
    assert seed.main(["--sources", str(SAMPLE_SOURCES), "--owner-email", "otro@b.cl"]) == 0
    again = repo.get_source("demo-case-2")
    assert [s.source_id for s in repo.list_sources()] == DEMO_IDS
    assert again.team_profile.owner_email == "otro@b.cl"
    assert again.last_sha256 == state.last_sha256 and again.noise_discarded_count == 1


def test_seed_reset_refused_in_produccion(monkeypatch, settings):
    import seed

    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", settings.local_data_dir)
    monkeypatch.setenv("DEPLOYMENT_PROFILE", "produccion")
    assert seed.main(["--owner-email", "a@b.cl", "--reset"]) == 1
