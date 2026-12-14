"""Conector HTTP para portales oficiales (Mercado Público, Aduanas) (Req. 2.2, 2.5-2.7)."""
from __future__ import annotations

import time
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import urlparse

import httpx

from ..core.extractor import is_pdf
from ..models import WatchSource
from ..ports import ConnectorError, FetchResult

RETRY_STATUS = {502, 503, 504}
MAX_ATTEMPTS = 3
TIMEOUT_S = 10.0
USER_AGENT = "NormaClara/1.0 (+https://github.com/norma-clara)"


def last_modified_date(value: str | None) -> str | None:
    """Fecha `YYYY-MM-DD` de una cabecera `Last-Modified`, o None (Req. 27.4)."""
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return None


def get_with_retries(
    client: httpx.Client,
    url: str,
    sleep: Callable[[float], None],
    base_delay_s: float,
) -> httpx.Response:
    """GET con backoff exponencial ante 502/503/504 y errores de red (Req. 2.5, 2.7)."""
    last_error = "sin respuesta"
    for attempt in range(MAX_ATTEMPTS):
        if attempt:
            sleep(base_delay_s * (2 ** (attempt - 1)))
        try:
            resp = client.get(url)
        except httpx.TransportError as exc:
            last_error = f"error de red: {exc.__class__.__name__}"
            continue
        if resp.status_code in RETRY_STATUS:
            last_error = f"HTTP {resp.status_code}"
            continue
        if resp.status_code >= 400:
            raise ConnectorError(f"HTTP {resp.status_code}")
        return resp
    raise ConnectorError(f"Reintentos agotados ({last_error})")


class HttpConnector:
    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        base_delay_s: float = 1.0,
    ) -> None:
        self.transport = transport
        self.sleep = sleep
        self.base_delay_s = base_delay_s

    def label_for(self, source: WatchSource) -> str:
        """Portal que entrega el PDF, para el Recorrido (Req. 40.3)."""
        return urlparse(source.source_url).hostname or "Portal oficial"

    def client(self) -> httpx.Client:
        return httpx.Client(
            timeout=TIMEOUT_S,
            follow_redirects=True,
            transport=self.transport,
            headers={"User-Agent": USER_AGENT},
        )

    def fetch(self, source: WatchSource, advance: bool = True) -> FetchResult:
        url = source.source_url
        if not url.lower().startswith(("https://", "http://")):
            raise ConnectorError(f"URL no soportada: {url}")
        with self.client() as client:
            resp = get_with_retries(client, url, self.sleep, self.base_delay_s)
        if not is_pdf(resp.content):
            raise ConnectorError("La respuesta no es un PDF")
        return FetchResult(
            resp.content,
            str(resp.url),
            published_at=last_modified_date(resp.headers.get("last-modified")),
        )
