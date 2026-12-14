"""Conector_BCN: versión vigente de una norma en Ley Chile (Req. 27).

La exportación PDF de BCN se genera en cada solicitud e incluye la fecha de
generación, así que dos descargas de la misma vigencia en días distintos tienen
bytes distintos. Por eso el conector consulta primero los metadatos de vigencia
y, si no hay una vigencia nueva, reentrega los bytes ya guardados (D21).
"""
from __future__ import annotations

import json
import re
import time
from typing import Callable

import httpx

from ..core.extractor import is_pdf
from ..models import Version, WatchSource
from ..ports import ConnectorError, FetchResult, ObjectStore
from .http_connector import HttpConnector, get_with_retries

BCN_SCHEME = "bcn://"
BCN_API = "https://nuevo.leychile.cl/servicios"
_ID_RE = re.compile(r"^\d{1,10}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def norma_id(source_url: str) -> str:
    raw = source_url[len(BCN_SCHEME) :] if source_url.startswith(BCN_SCHEME) else ""
    if not _ID_RE.fullmatch(raw):
        raise ConnectorError(f"source_url BCN inválida: {source_url} (formato bcn://<idNorma>)")
    return raw


def metadata_url(id_norma: str) -> str:
    return f"{BCN_API}/Navegar/get_norma_json?idNorma={id_norma}"


def export_url(id_norma: str, vigencia: str) -> str:
    return (
        f"{BCN_API}/Consulta/Exportar?radioExportar=Normas&exportar_formato=pdf"
        f"&nombrearchivo={id_norma}_{vigencia}&exportar_con_notas_bcn=False"
        f"&exportar_con_notas_originales=False&exportar_con_notas_al_pie=False"
        f"&hddResultadoExportar={id_norma}.{vigencia}.0.0%23"
    )


def reference_url(id_norma: str) -> str:
    return f"https://www.bcn.cl/leychile/navegar?idNorma={id_norma}"


def vigencias(metadata: dict) -> list[str]:
    """Fechas de inicio de vigencia, ordenadas de la más antigua a la más reciente."""
    try:
        items = metadata["metadatos"]["vigencias"]
    except (KeyError, TypeError) as exc:
        raise ConnectorError("Los metadatos de BCN no traen vigencias") from exc
    dates = sorted({v.get("desde") for v in items if isinstance(v, dict) and _DATE_RE.match(str(v.get("desde")))})
    if not dates:
        raise ConnectorError("Los metadatos de BCN no traen vigencias")
    return dates


def origin_note(vigencia: str) -> str:
    y, m, d = vigencia.split("-")
    return f"BCN Ley Chile, versión vigente desde {d}-{m}-{y}"


class BcnConnector:
    service_label = "Ley Chile (BCN)"  # Recorrido (Req. 40.3)
    def __init__(
        self,
        repo,
        store: ObjectStore,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        base_delay_s: float = 1.0,
    ) -> None:
        self.repo = repo
        self.store = store
        self.http = HttpConnector(transport=transport, sleep=sleep, base_delay_s=base_delay_s)

    def latest_vigencia(self, id_norma: str) -> str:
        with self.http.client() as client:
            resp = get_with_retries(client, metadata_url(id_norma), self.http.sleep, self.http.base_delay_s)
        try:
            data = resp.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ConnectorError("Los metadatos de BCN no son JSON") from exc
        return vigencias(data)[-1]

    def _known(self, source: WatchSource, vigencia: str) -> Version | None:
        """Versión ya guardada de esa vigencia: la base o una pendiente de análisis."""
        if source.latest_version_ts:
            base = self.repo.get_version(source.source_id, source.latest_version_ts)
            if base is not None and base.published_at == vigencia:
                return base
        for v in reversed(self.repo.list_versions(source.source_id)):
            if v.published_at == vigencia and v.pipeline_outcome == "ANALYSIS_FAILED":
                return v
        return None

    def fetch(self, source: WatchSource, advance: bool = True) -> FetchResult:
        id_norma = norma_id(source.source_url)
        vigencia = self.latest_vigencia(id_norma)
        url = export_url(id_norma, vigencia)
        known = self._known(source, vigencia)
        if known is not None:
            return FetchResult(self.store.get(known.s3_raw_key), url, vigencia, known.origin_note, reused=True)
        with self.http.client() as client:
            resp = get_with_retries(client, url, self.http.sleep, self.http.base_delay_s)
        if not is_pdf(resp.content):
            raise ConnectorError("La exportación de BCN no es un PDF")
        return FetchResult(resp.content, url, vigencia, origin_note(vigencia))
