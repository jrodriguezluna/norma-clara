"""Conector_BCN (Req. 27)."""
from __future__ import annotations

import json
import uuid

import httpx
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from norma.adapters.local.object_store import LocalObjectStore
from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.connectors.bcn import BcnConnector, export_url, metadata_url, norma_id, vigencias
from norma.models import Version
from norma.ports import ConnectorError

from .helpers import make_pdf, simple_source

PDF = make_pdf([["Articulo 1 texto vigente"], ["Articulo 2"], ["Articulo 3"]])
DATES = st.dates(min_value=__import__("datetime").date(2000, 1, 1), max_value=__import__("datetime").date(2030, 1, 1))


def _meta(dates: list[str]) -> bytes:
    return json.dumps({"metadatos": {"vigencias": [{"desde": d, "hasta": None} for d in dates]}}).encode()


class Portal:
    def __init__(self, dates: list[str], export: bytes = PDF) -> None:
        self.dates, self.export, self.calls = dates, export, []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        if "get_norma_json" in str(request.url):
            return httpx.Response(200, content=_meta(self.dates))
        return httpx.Response(200, content=self.export)

    @property
    def exports(self) -> int:
        return sum("Exportar" in c for c in self.calls)


def _setup(tmp_path, portal: Portal):
    root = tmp_path / uuid.uuid4().hex
    repo, store = SqliteRepository(root / "s.db"), LocalObjectStore(root / "s3")
    src = simple_source("ley-x", "CHILE_BCN", "bcn://213004")
    repo.put_source(src)
    conn = BcnConnector(repo, store, transport=httpx.MockTransport(portal.handler), sleep=lambda s: None)
    return repo, store, src, conn


def _base(repo, store, src, published_at: str, data: bytes = b"%PDF-base") -> None:
    store.put("raw/ley-x/20260101T000000Z.pdf", data, "application/pdf")
    repo.put_version(
        Version(
            source_id="ley-x",
            version_ts="20260101T000000Z",
            version_label="v1",
            sha256="x",
            s3_raw_key="raw/ley-x/20260101T000000Z.pdf",
            s3_parsed_key="parsed/ley-x/20260101T000000Z.json",
            page_count=1,
            pipeline_outcome="INITIAL_SNAPSHOT",
            published_at=published_at,
        )
    )
    repo.set_source_fields("ley-x", {"latest_version_ts": "20260101T000000Z", "last_sha256": "x"})
    src.latest_version_ts = "20260101T000000Z"


# Feature: norma-clara, Property 28: BCN sin vigencia nueva no descarga
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(DATES, min_size=1, max_size=6, unique=True))
def test_no_new_vigencia_does_not_download(tmp_path, dates):
    iso = [d.isoformat() for d in dates]
    portal = Portal(iso)
    repo, store, src, conn = _setup(tmp_path, portal)
    _base(repo, store, src, max(iso))
    res = conn.fetch(src)
    assert portal.exports == 0
    assert res.pdf == b"%PDF-base" and res.published_at == max(iso)


def test_new_vigencia_downloads_export(tmp_path):
    portal = Portal(["2024-10-24", "2023-11-23", "2025-01-01"])
    repo, store, src, conn = _setup(tmp_path, portal)
    _base(repo, store, src, "2024-10-24")
    res = conn.fetch(src)
    assert portal.exports == 1 and res.pdf == PDF
    assert res.published_at == "2025-01-01" and res.origin_note == "BCN Ley Chile, versión vigente desde 01-01-2025"
    assert res.origin_url == export_url("213004", "2025-01-01")


def test_pending_version_of_same_vigencia_is_reused(tmp_path):
    portal = Portal(["2025-01-01"])
    repo, store, src, conn = _setup(tmp_path, portal)
    _base(repo, store, src, "2024-10-24")
    store.put("raw/ley-x/20260102T000000Z.pdf", b"%PDF-pend", "application/pdf")
    repo.put_version(
        Version(
            source_id="ley-x",
            version_ts="20260102T000000Z",
            version_label="v2",
            sha256="y",
            s3_raw_key="raw/ley-x/20260102T000000Z.pdf",
            s3_parsed_key="p",
            page_count=1,
            pipeline_outcome="ANALYSIS_FAILED",
            published_at="2025-01-01",
        )
    )
    assert conn.fetch(src).pdf == b"%PDF-pend" and portal.exports == 0


def test_metadata_without_vigencias_fails(tmp_path):
    portal = Portal([])
    _, _, src, conn = _setup(tmp_path, portal)
    with pytest.raises(ConnectorError):
        conn.fetch(src)


def test_export_not_pdf_fails(tmp_path):
    portal = Portal(["2025-01-01"], export=b"<html>error</html>")
    _, _, src, conn = _setup(tmp_path, portal)
    with pytest.raises(ConnectorError):
        conn.fetch(src)


def test_url_helpers():
    assert norma_id("bcn://238919") == "238919"
    with pytest.raises(ConnectorError):
        norma_id("bcn://../x")
    assert metadata_url("1").endswith("get_norma_json?idNorma=1")
    assert vigencias({"metadatos": {"vigencias": [{"desde": "2020-01-21"}, {"desde": "2019-05-17"}]}}) == [
        "2019-05-17",
        "2020-01-21",
    ]
