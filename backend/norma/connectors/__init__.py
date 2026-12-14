"""Conectores de ingesta (interfaz `Connector` en `norma.ports`)."""
from __future__ import annotations

from ..models import WatchSource
from ..ports import Connector, ConnectorError


class ConnectorRegistry:
    """Selecciona el conector según `connector_type`."""

    def __init__(self, http: Connector, demo: Connector, manual: Connector, bcn: Connector | None = None) -> None:
        self._by_type = {"CHILE_MP": http, "CHILE_ADUANA": http, "CHILE_HTTP": http, "DEMO": demo, "MANUAL": manual}
        if bcn is not None:
            self._by_type["CHILE_BCN"] = bcn

    def for_source(self, source: WatchSource) -> Connector:
        try:
            return self._by_type[source.connector_type]
        except KeyError as exc:
            raise ConnectorError(f"connector_type no soportado: {source.connector_type}") from exc
