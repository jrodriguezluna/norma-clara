"""API REST (FastAPI). Misma app en Uvicorn (local) y Lambda vía Mangum (Req. 18.3).

Local:  uvicorn norma.api.app:create_app --factory --port 8000
"""
from __future__ import annotations

import logging
import mimetypes
from typing import Annotated, Any

from fastapi import FastAPI, File, Path, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from ..actions.artifacts import build_ics, parse_due_date
from ..actions.dispatcher import DispatchError
from ..connectors.manual import upload_key
from ..container import Container, build_container
from ..core.extractor import is_pdf
from ..core.pipeline import SourceNotFound
from ..demo import ResetTooSoon, reset_demo
from ..models import DispatchRequest, Event, WatchSource

log = logging.getLogger("norma.api")

MAX_UPLOAD_BYTES = 4 * 1024 * 1024
URL_TTL_S = 900

SourceId = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
EventId = Annotated[str, Path(pattern=r"^evt-\d{8}T\d{6}Z-[0-9a-f]{6}$")]
ActionId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,40}$")]

LOCAL_FILE_PREFIXES = ("raw/", "outbox/")
CONTENT_TYPES = {".pdf": "application/pdf", ".ics": "text/calendar", ".eml": "message/rfc822"}


class ApiError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


def _source_view(s: WatchSource) -> dict[str, Any]:
    data = s.model_dump(mode="json", exclude={"checklist"})
    data["checklist_count"] = len(s.checklist)
    data["owner_email"] = s.team_profile.owner_email
    return data


def create_app(container: Container | None = None) -> FastAPI:
    c = container or build_container()
    app = FastAPI(title="Norma Clara API", version="1.0.0")
    app.state.container = c
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(c.settings.allowed_origins),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.exception_handler(DispatchError)
    async def _dispatch_error(_: Request, exc: DispatchError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    def _source_or_404(source_id: str) -> WatchSource:
        source = c.repo.get_source(source_id)
        if source is None:
            raise ApiError(404, "Fuente no encontrada")
        return source

    def _event_or_404(source_id: str, event_id: str) -> Event:
        event = c.repo.get_event(source_id, event_id)
        if event is None:
            raise ApiError(404, "Evento no encontrado")
        return event

    def _run_cycle(source_id: str) -> dict[str, Any]:
        try:
            return c.pipeline.run(source_id, mode="manual", advance=True).to_dict()
        except SourceNotFound as exc:
            raise ApiError(404, "Fuente no encontrada") from exc

    def _action_view(a: Any, source_id: str, event_id: str) -> dict[str, Any]:
        data = a.model_dump(mode="json")
        data["external_url"] = c.store.presigned_url(a.artifact_key, URL_TTL_S) if a.artifact_key else None
        if a.type == "CREATE_DEADLINE_EVENT" and a.status == "DISPATCHED":
            data["ics_path"] = f"/api/events/{source_id}/{event_id}/actions/{a.action_id}/ics"
        return data

    # ------------------------------------------------------------------ rutas
    @app.get("/api/health")
    def health() -> dict[str, str]:
        import fitz

        return {
            "status": "ok",
            "app_mode": c.settings.app_mode,
            "bedrock_mode": c.settings.bedrock_mode,
            "deployment_profile": c.settings.deployment_profile,
            "pymupdf": fitz.VersionBind,
        }

    @app.get("/api/radar")
    def radar() -> dict[str, Any]:
        sources = c.repo.list_sources()
        critical = c.repo.list_events_by_type("CRITICAL")
        noise = c.repo.list_events_by_type("NOISE")
        return {
            "metrics": {
                "watched": len(sources),
                "noise_discarded": sum(s.noise_discarded_count for s in sources),
                "critical_pending": sum(1 for e in critical if e.has_pending_actions()),
                "noise_events": len(noise),
            },
            "sources": [_source_view(s) for s in sources],
        }

    @app.post("/api/sources/{source_id}/check")
    def check(source_id: SourceId) -> dict[str, Any]:
        return _run_cycle(source_id)

    @app.post("/api/sources/{source_id}/upload")
    async def upload(source_id: SourceId, file: UploadFile = File(...)) -> dict[str, Any]:
        source = _source_or_404(source_id)
        if source.connector_type != "MANUAL":
            raise ApiError(409, "La carga manual solo está disponible para fuentes de tipo MANUAL")
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ApiError(413, "El archivo excede 4 MB")
        if not is_pdf(data):
            raise ApiError(422, "El archivo no es un PDF válido")
        c.store.put(upload_key(source_id), data, "application/pdf")
        return _run_cycle(source_id)

    @app.get("/api/events/{source_id}/{event_id}")
    def get_event(source_id: SourceId, event_id: EventId) -> dict[str, Any]:
        event = _event_or_404(source_id, event_id)
        source = c.repo.get_source(source_id)
        v1 = c.repo.get_version(source_id, event.v1_ts)
        v2 = c.repo.get_version(source_id, event.v2_ts)
        data = event.model_dump(mode="json")
        data["proposed_actions"] = [_action_view(a, source_id, event_id) for a in event.proposed_actions]
        data["presigned_url_v1"] = c.store.presigned_url(v1.s3_raw_key, URL_TTL_S) if v1 else None
        data["presigned_url_v2"] = c.store.presigned_url(v2.s3_raw_key, URL_TTL_S) if v2 else None
        data["v1_page_count"] = v1.page_count if v1 else None
        data["v2_page_count"] = v2.page_count if v2 else None
        data["v1_sha256"] = v1.sha256 if v1 else None
        data["v2_sha256"] = v2.sha256 if v2 else None
        data["source"] = (
            {
                "source_id": source.source_id,
                "name": source.name,
                "agency": source.agency,
                "source_url": source.source_url,
                "owner_email": source.team_profile.owner_email,
            }
            if source
            else None
        )
        return data

    @app.get("/api/noise-log")
    def noise_log() -> dict[str, Any]:
        names = {s.source_id: s.name for s in c.repo.list_sources()}
        events = c.repo.list_events_by_type("NOISE")
        return {
            "total": len(events),
            "events": [
                {
                    "source_id": e.source_id,
                    "event_id": e.event_id,
                    "source_name": names.get(e.source_id, e.source_id),
                    "created_at": e.created_at,
                    "v1_label": e.v1_label,
                    "v2_label": e.v2_label,
                    "stage_stopped": e.stage_stopped,
                    "noise_reason": e.noise_reason,
                    "token_reduction_pct": e.token_reduction_pct,
                    "alerts_sent": 0,
                }
                for e in events
            ],
        }

    @app.post("/api/events/{source_id}/{event_id}/actions/{action_id}/dispatch")
    def dispatch(
        source_id: SourceId, event_id: EventId, action_id: ActionId, body: DispatchRequest | None = None
    ) -> dict[str, Any]:
        edited = body.edited_payload if body else None
        action = c.dispatcher.dispatch(source_id, event_id, action_id, edited)
        return _action_view(action, source_id, event_id)

    @app.post("/api/events/{source_id}/{event_id}/actions/{action_id}/dismiss")
    def dismiss(source_id: SourceId, event_id: EventId, action_id: ActionId) -> dict[str, Any]:
        action = c.dispatcher.dismiss(source_id, event_id, action_id)
        return _action_view(action, source_id, event_id)

    @app.get("/api/events/{source_id}/{event_id}/actions/{action_id}/ics")
    def ics(source_id: SourceId, event_id: EventId, action_id: ActionId) -> Response:
        event = _event_or_404(source_id, event_id)
        action = next((a for a in event.proposed_actions if a.action_id == action_id), None)
        if action is None or action.type != "CREATE_DEADLINE_EVENT":
            raise ApiError(404, "Acción de plazo no encontrada")
        if action.status != "DISPATCHED":
            raise ApiError(409, "El evento de plazo aún no fue aprobado")
        if action.artifact_key and c.store.exists(action.artifact_key):
            body = c.store.get(action.artifact_key)
        else:
            due = parse_due_date(action.payload.due_date)
            if due is None:
                raise ApiError(409, "La acción no tiene una fecha válida")
            body = build_ics(
                f"{event_id}-{action_id}",
                action.payload.title or event.summary_title,
                due,
                action.payload.body or event.business_impact,
            )
        return Response(
            content=body,
            media_type="text/calendar",
            headers={"Content-Disposition": f'attachment; filename="{action_id}.ics"'},
        )

    @app.post("/api/demo/reset")
    def demo_reset() -> dict[str, Any]:
        if not c.settings.is_demo:
            raise ApiError(404, "No disponible en este despliegue")
        try:
            return reset_demo(c)
        except ResetTooSoon as exc:
            return JSONResponse(
                status_code=429,
                content={"detail": str(exc)},
                headers={"Retry-After": str(exc.retry_after_s)},
            )

    if c.settings.app_mode == "local":

        @app.get("/api/local-files/{key:path}")
        def local_file(key: str) -> Response:
            if not key.startswith(LOCAL_FILE_PREFIXES) or ".." in key:
                raise ApiError(404, "Archivo no encontrado")
            if not c.store.exists(key):
                raise ApiError(404, "Archivo no encontrado")
            ext = "." + key.rsplit(".", 1)[-1].lower() if "." in key else ""
            media = CONTENT_TYPES.get(ext) or mimetypes.guess_type(key)[0] or "application/octet-stream"
            filename = key.rsplit("/", 1)[-1]
            return Response(
                content=c.store.get(key),
                media_type=media,
                headers={"Content-Disposition": f'inline; filename="{filename}"'},
            )

    return app
