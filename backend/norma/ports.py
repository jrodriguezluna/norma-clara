"""Puertos (interfaces) entre el núcleo y la infraestructura (Req. 18.1).

El núcleo de compliance nunca importa `boto3`: recibe estas interfaces ya
construidas por `norma.container.build_container()`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from .models import CheckRun, Event, Version, WatchSource


class ConnectorError(Exception):
    """El conector no pudo obtener un PDF válido (resultado FETCH_FAILED)."""


@dataclass(frozen=True)
class FetchResult:
    """PDF obtenido por un conector, con su procedencia (Req. 26.3, 27)."""

    pdf: bytes
    origin_url: str
    published_at: str | None = None  # Fecha_del_Documento YYYY-MM-DD
    origin_note: str | None = None
    reused: bool = False  # el conector no descargó: entregó la copia ya guardada (Req. 27.2)


class AdapterError(Exception):
    """El adaptador de acciones falló (HTTP 502)."""


@runtime_checkable
class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def presigned_url(self, key: str, expires_s: int = 900) -> str: ...
    def delete_prefix(self, prefix: str) -> int: ...


@runtime_checkable
class Repository(Protocol):
    # Fuentes
    def get_source(self, source_id: str) -> WatchSource | None: ...
    def put_source(self, s: WatchSource) -> None: ...
    def list_sources(self) -> list[WatchSource]: ...
    def update_source_version(
        self,
        source_id: str,
        expected_sha: str | None,
        new_sha: str,
        label: str,
        version_ts: str,
        status: str | None,
    ) -> bool: ...
    def set_source_fields(self, source_id: str, patch: dict[str, Any]) -> None: ...
    def claim_manual_check(self, source_id: str, now: str, not_after: str) -> bool: ...  # Req. 32.4
    def incr_noise(self, source_id: str) -> None: ...
    def append_checklist(self, source_id: str, item: dict[str, Any]) -> None: ...
    # Versiones
    def put_version(self, v: Version) -> None: ...
    def update_version_outcome(self, source_id: str, version_ts: str, outcome: str) -> None: ...
    def get_version(self, source_id: str, version_ts: str) -> Version | None: ...
    def find_pending_version(self, source_id: str, sha256: str) -> Version | None: ...
    def list_versions(self, source_id: str) -> list[Version]: ...  # orden de version_ts
    # Metadatos y contadores (registro __meta__)
    def incr_counter(self, key: str) -> int: ...
    def get_meta(self, key: str) -> str | None: ...
    def put_meta(self, key: str, value: str) -> None: ...
    # Eventos
    def put_check_run(self, run: CheckRun) -> None: ...
    def list_check_runs(self, before: str | None = None, limit: int = 200) -> list[CheckRun]: ...

    def put_event(self, e: Event) -> None: ...
    def get_event(self, source_id: str, event_id: str) -> Event | None: ...
    def list_events_by_type(self, event_type: str) -> list[Event]: ...
    def list_events_for_source(self, source_id: str) -> list[Event]: ...  # orden de created_at
    def transition_action(
        self,
        source_id: str,
        event_id: str,
        action_id: str,
        to_status: str,
        patch: dict[str, Any],
        expected_status: str = "PENDING_APPROVAL",
    ) -> bool: ...
    # Estado_del_Aviso (Req. 41.8): escribe `patch` en `notification` solo si su estado e
    # intentos son los esperados (y su `claimed_at`, si se indica). Devuelve si ganó.
    def set_event_notification(
        self,
        source_id: str,
        event_id: str,
        patch: dict[str, Any],
        expected_status: str,
        expected_attempts: int,
        expected_claimed_at: str | None = None,
    ) -> bool: ...
    # Reinicio de demo
    def delete_source_data(self, source_id: str) -> None: ...
    # Borra la fuente completa: registro (con su checklist), versiones y eventos. Nunca `__meta__`.
    def delete_source(self, source_id: str) -> None: ...


@runtime_checkable
class OcrProvider(Protocol):
    def ocr_page(self, png_bytes: bytes, fallback_text: str = "") -> str: ...


@runtime_checkable
class Connector(Protocol):
    def fetch(self, source: WatchSource, advance: bool = True) -> FetchResult:
        """Devuelve el PDF y su procedencia. Lanza ConnectorError si falla."""
        ...


@runtime_checkable
class Notifier(Protocol):
    """Envía el Aviso por correo al dueño de la fuente (Req. 41.11). No es una Acción_Propuesta."""

    service_label: str

    # Devuelve {"external_id": str, "artifact_key": str}; lanza una excepción si no pudo enviarlo.
    def send_notice(self, subject: str, body: str, recipient: str, ctx: dict[str, Any]) -> dict: ...


@runtime_checkable
class ActionAdapter(Protocol):
    # Cada operación devuelve {"external_id": str, "artifact_key": str | None}
    def draft_email(self, subject: str, body: str, recipient: str, ctx: dict[str, Any]) -> dict: ...
    def create_deadline_event(
        self, title: str, due_date: str, description: str, recipient: str, ctx: dict[str, Any]
    ) -> dict: ...
    def update_checklist(
        self, source_id: str, item_label: str, priority: str, source_url: str, ctx: dict[str, Any] | None = None
    ) -> dict: ...
