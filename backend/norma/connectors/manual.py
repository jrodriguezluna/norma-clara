"""Conector manual: entrega el último PDF cargado por la API (Req. 2.10)."""
from __future__ import annotations

from ..core.extractor import is_pdf
from ..models import WatchSource
from ..ports import ConnectorError, ObjectStore


def upload_key(source_id: str) -> str:
    return f"uploads/{source_id}/pending.pdf"


class ManualConnector:
    def __init__(self, store: ObjectStore) -> None:
        self.store = store

    def fetch(self, source: WatchSource, advance: bool = True) -> tuple[bytes, str]:
        key = upload_key(source.source_id)
        if not self.store.exists(key):
            raise ConnectorError("No hay un PDF cargado para esta fuente")
        data = self.store.get(key)
        if not is_pdf(data):
            raise ConnectorError("El archivo cargado no es un PDF")
        return data, f"upload://{key}"
