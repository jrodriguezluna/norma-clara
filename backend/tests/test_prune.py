"""`seed.py --prune`: borrado de fuentes que ya no figuran en el archivo (SQLite y DynamoDB)."""
import sys
from pathlib import Path
from types import SimpleNamespace

import boto3
import pytest
from moto import mock_aws

from norma.adapters.aws.dynamo_repo import DynamoRepository
from norma.adapters.aws.s3_store import S3_CONFIG, S3ObjectStore
from norma.adapters.local.object_store import LocalObjectStore
from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.demo import delete_source_completely, find_orphan_sources, reset_demo
from norma.models import Event, Version, WatchSource

from .helpers import SAMPLE_SOURCES
from .test_aws_adapters import REGION, aws_env, create_tables  # noqa: F401  (aws_env es autouse)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import seed  # noqa: E402

PREFIXES = ("raw", "parsed", "diffs", "outbox", "uploads")


@pytest.fixture(params=["sqlite", "dynamodb"])
def backend(request, tmp_path):
    if request.param == "sqlite":
        yield SimpleNamespace(repo=SqliteRepository(tmp_path / "s.db"), store=LocalObjectStore(tmp_path / "s3"))
        return
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name=REGION)
        create_tables(ddb)
        s3 = boto3.client("s3", region_name=REGION, config=S3_CONFIG)
        s3.create_bucket(Bucket="norma-test")
        yield SimpleNamespace(
            repo=DynamoRepository("WatchSources", "DocumentVersions", "ComplianceEvents", resource=ddb),
            store=S3ObjectStore("norma-test", client=s3),
        )


def _populate(c, sid: str) -> None:
    c.repo.put_source(
        WatchSource(source_id=sid, name=f"Fuente {sid}", agency="a", domain="ADUANA", source_url="https://x",
                    connector_type="MANUAL")
    )
    c.repo.append_checklist(sid, {"item_label": "x", "priority": "HIGH", "source_url": "https://x"})
    c.repo.put_version(Version(source_id=sid, version_ts="20261213T000001Z", version_label="v1", sha256="abc",
                               s3_raw_key="raw", s3_parsed_key="parsed", page_count=1,
                               pipeline_outcome="INITIAL_SNAPSHOT"))
    c.repo.put_event(Event(source_id=sid, event_id="evt-20261213T000001Z-000001", event_type="NOISE",
                           created_at="2026-12-13T10:00:00Z", v1_ts="a", v2_ts="b", stage_stopped="STAGE_1_DIFF"))
    for p in PREFIXES:
        c.store.put(f"{p}/{sid}/f.bin", b"x", "application/octet-stream")
    c.store.put(f"analysis_cache/{sid}/h.json", b"{}", "application/json")


def _has_data(c, sid: str) -> bool:
    return bool(
        c.repo.get_source(sid) or c.repo.list_versions(sid) or c.repo.list_events_for_source(sid)
        or any(c.store.exists(f"{p}/{sid}/f.bin") for p in PREFIXES)
    )


def test_prune_deletes_only_what_is_not_in_file(backend, capsys):
    c = backend
    for sid in ("keep-1", "old-1", "old-10"):
        _populate(c, sid)
    c.repo.put_meta("last_demo_reset_at", "10.5")
    assert c.repo.incr_counter("email_count#x") == 1

    assert seed.prune_sources(c, ["keep-1"], assume_yes=True) == 0

    assert [s.source_id for s in c.repo.list_sources()] == ["keep-1"]
    for sid in ("old-1", "old-10"):
        assert not _has_data(c, sid)
        assert c.store.exists(f"analysis_cache/{sid}/h.json")  # la caché no se toca
    assert _has_data(c, "keep-1") and len(c.repo.list_versions("keep-1")) == 1
    assert c.repo.get_source("keep-1").checklist and c.store.exists("raw/keep-1/f.bin")
    assert c.repo.get_meta("last_demo_reset_at") == "10.5"  # __meta__ intacto
    assert c.repo.incr_counter("email_count#x") == 2
    out = capsys.readouterr().out
    assert "old-1" in out and "1 versiones, 1 eventos" in out


def test_prune_cancels_without_confirmation(backend):
    c = backend
    _populate(c, "keep-1")
    _populate(c, "old-1")
    assert seed.prune_sources(c, ["keep-1"], False, input_fn=lambda _: "n") == 1
    assert seed.prune_sources(c, ["keep-1"], False, input_fn=lambda _: "") == 1

    def eof(_):
        raise EOFError

    assert seed.prune_sources(c, ["keep-1"], False, input_fn=eof) == 1
    assert _has_data(c, "old-1")
    assert seed.prune_sources(c, ["keep-1"], False, input_fn=lambda _: " S ") == 0
    assert not _has_data(c, "old-1")


def test_prune_with_nothing_to_delete(backend, capsys):
    c = backend
    _populate(c, "keep-1")
    assert find_orphan_sources(c.repo, ["keep-1"]) == []
    assert seed.prune_sources(c, ["keep-1"], False, input_fn=lambda _: pytest.fail("no debe preguntar")) == 0
    assert "no hay fuentes que borrar" in capsys.readouterr().out
    assert _has_data(c, "keep-1")


def test_delete_never_touches_kept_sources_or_meta(backend):
    c = backend
    _populate(c, "keep-1")
    c.repo.put_meta("k", "v")
    with pytest.raises(ValueError):
        delete_source_completely(SimpleNamespace(repo=c.repo, store=c.store), "keep-1", ["keep-1"])
    with pytest.raises(ValueError):
        c.repo.delete_source("__meta__")
    assert _has_data(c, "keep-1") and c.repo.get_meta("k") == "v"


def test_seed_main_prune_local(monkeypatch, settings):
    from norma.container import build_container

    monkeypatch.setenv("APP_MODE", "local")
    monkeypatch.setenv("LOCAL_DATA_DIR", settings.local_data_dir)
    c = build_container(settings)
    _populate(c, "old-1")
    argv = ["--sources", str(SAMPLE_SOURCES), "--owner-email", "a@b.cl", "--prune"]

    assert seed.main(argv, input_fn=lambda _: "no") == 1  # cancelado
    assert c.repo.get_source("old-1") is not None
    assert seed.main(argv, input_fn=lambda _: "s") == 0
    ids = [s.source_id for s in c.repo.list_sources()]
    assert "old-1" not in ids and ids == ["demo-case-1", "demo-case-2", "demo-case-3", "manual-upload"]
    assert seed.main(argv + ["--yes"], input_fn=lambda _: pytest.fail("no debe preguntar")) == 0


def test_reset_is_harmless_without_demo_sources(settings):
    from norma.container import build_container

    c = build_container(settings)
    _populate(c, "real-1")  # MANUAL, sin acciones que reabrir
    before = (c.repo.list_versions("real-1"), c.repo.list_events_for_source("real-1"))
    out = reset_demo(c, cooldown_s=0)
    assert out["sources"] == {} and "no se cambió nada" in out["message"]
    assert (c.repo.list_versions("real-1"), c.repo.list_events_for_source("real-1")) == before
