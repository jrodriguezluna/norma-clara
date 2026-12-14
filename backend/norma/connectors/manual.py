"""Conector manual: entrega el último PDF cargado por la API (Req. 2.10)."""
from __future__ import annotations

from ..core.extractor import is_pdf
from ..models import WatchSource
from ..ports import ConnectorError, FetchResult, ObjectStore


def upload_key(source_id: str) -> str:
    return f"uploads/{source_id}/pending.pdf"


class ManualConnector:
    service_label = "PDF subido"  # Recorrido (Req. 40.3)
    def __init__(self, store: ObjectStore) -> None:
        self.store = store

    def fetch(self, source: WatchSource, advance: bool = True) -> FetchResult:
        key = upload_key(source.source_id)
        if not self.store.exists(key):
            raise ConnectorError("No hay un PDF cargado para esta fuente")
        data = self.store.get(key)
        if not is_pdf(data):
            raise ConnectorError("El archivo cargado no es un PDF")
        return FetchResult(data, f"upload://{key}", origin_note="Carga manual")
