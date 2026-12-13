"""Conector HTTP para portales oficiales (Mercado Público, Aduanas) (Req. 2.2, 2.5-2.7)."""
from __future__ import annotations

import time
from typing import Callable

import httpx

from ..core.extractor import is_pdf
from ..models import WatchSource
from ..ports import ConnectorError

RETRY_STATUS = {502, 503, 504}
MAX_ATTEMPTS = 3
TIMEOUT_S = 10.0
USER_AGENT = "NormaClara/1.0 (+https://github.com/norma-clara)"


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

    def fetch(self, source: WatchSource, advance: bool = True) -> tuple[bytes, str]:
        url = source.source_url
        if not url.lower().startswith(("https://", "http://")):
            raise ConnectorError(f"URL no soportada: {url}")
        last_error = "sin respuesta"
        with httpx.Client(
            timeout=TIMEOUT_S,
            follow_redirects=True,
            transport=self.transport,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            for attempt in range(MAX_ATTEMPTS):
                if attempt:
                    self.sleep(self.base_delay_s * (2 ** (attempt - 1)))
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
                if not is_pdf(resp.content):
                    raise ConnectorError("La respuesta no es un PDF")
                return resp.content, str(resp.url)
        raise ConnectorError(f"Reintentos agotados ({last_error})")
