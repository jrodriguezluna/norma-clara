import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from norma.adapters.local.object_store import LocalObjectStore
from norma.adapters.local.sqlite_repo import SqliteRepository
from norma.connectors.demo_connector import DemoConnector, version_index
from norma.connectors.http_connector import HttpConnector
from norma.connectors.manual import ManualConnector
from norma.ports import ConnectorError

from .helpers import SAMPLES, simple_source

PDF = b"%PDF-1.7 contenido"


def _http(responses):
    calls = []

    def handler(request):
        calls.append(request)
        status, body = responses[min(len(calls) - 1, len(responses) - 1)]
        return httpx.Response(status, content=body)

    return HttpConnector(transport=httpx.MockTransport(handler), sleep=lambda s: None), calls


def test_http_downloads_pdf():
    conn, calls = _http([(200, PDF)])
    data, url = conn.fetch(simple_source(connector_type="CHILE_ADUANA", url="https://www.aduana.cl/a.pdf"))
    assert data == PDF and url == "https://www.aduana.cl/a.pdf" and len(calls) == 1


def test_http_retries_on_5xx_then_succeeds():
    conn, calls = _http([(503, b""), (502, b""), (200, PDF)])
    data, _ = conn.fetch(simple_source(connector_type="CHILE_MP", url="https://x.cl/a.pdf"))
    assert data == PDF and len(calls) == 3


def test_http_gives_up_after_three_attempts():
    conn, calls = _http([(504, b"")])
    with pytest.raises(ConnectorError):
        conn.fetch(simple_source(connector_type="CHILE_MP", url="https://x.cl/a.pdf"))
    assert len(calls) == 3


def test_http_rejects_non_pdf():
    conn, _ = _http([(200, b"<html>captcha</html>")])
    with pytest.raises(ConnectorError):
        conn.fetch(simple_source(connector_type="CHILE_MP", url="https://x.cl/a.pdf"))


def test_http_timeout_is_10s():
    from norma.connectors import http_connector

    assert http_connector.TIMEOUT_S == 10.0


# Feature: norma-clara, Property 15: El conector demo entrega la versión correcta y satura
@settings(max_examples=100)
@given(st.integers(min_value=1, max_value=10), st.integers(min_value=1, max_value=25))
def test_demo_sequence_saturates(n, k):
    cursor = 0
    delivered = None
    for _ in range(k):
        delivered = version_index(cursor, n, advance=True)
        cursor = min(cursor + 1, n)
    assert delivered + 1 == min(k, n)
    # advance=False re-entrega la versión actual sin mover el cursor
    assert version_index(cursor, n, advance=False) == delivered


def test_demo_connector_reads_samples(tmp_path):
    repo = SqliteRepository(tmp_path / "d.db")
    src = simple_source("demo-x", "DEMO", "demo://case_3_critical_change")
    repo.put_source(src)
    conn = DemoConnector(SAMPLES, repo)
    v1, u1 = conn.fetch(src)
    v2, u2 = conn.fetch(src)
    v3, _ = conn.fetch(src)
    same, _ = conn.fetch(src, advance=False)
    assert u1.endswith("v1_official.pdf") and u2.endswith("v2_modified.pdf")
    assert v1 != v2 and v3 == v2 and same == v2
    assert repo.get_source("demo-x").demo_cursor == 2


def test_demo_connector_rejects_bad_case(tmp_path):
    repo = SqliteRepository(tmp_path / "d.db")
    with pytest.raises(ConnectorError):
        DemoConnector(SAMPLES, repo).fetch(simple_source("demo-y", "DEMO", "demo://../etc"))


def test_manual_connector(tmp_path):
    store = LocalObjectStore(tmp_path / "s3")
    conn = ManualConnector(store)
    src = simple_source("manual-1", "MANUAL")
    with pytest.raises(ConnectorError):
        conn.fetch(src)
    store.put("uploads/manual-1/pending.pdf", PDF, "application/pdf")
    assert conn.fetch(src)[0] == PDF
