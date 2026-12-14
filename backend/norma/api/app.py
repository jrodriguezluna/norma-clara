"""API REST (FastAPI). Misma app en Uvicorn (local) y Lambda vía Mangum (Req. 18.3).

Local:  uvicorn norma.api.app:create_app --factory --port 8000
"""
from __future__ import annotations

import logging
import mimetypes
from datetime import timedelta
from typing import Annotated, Any

import json

from fastapi import FastAPI, File, Path, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from ..actions.artifacts import build_ics, parse_due_date
from ..activity import ACTIVITY_TYPES, MAX_LIMIT, build_activity, next_check_at, review_summary, timeline_versions
from ..actions.dispatcher import DispatchError
from ..connectors.manual import upload_key
from ..container import Container, build_container
from ..core.extractor import is_pdf
from ..core.pipeline import SourceNotFound
from ..demo import ResetTooSoon, reset_demo
from ..ingest import record_check_run
from ..models import CheckResult, CheckRun, DispatchRequest, Event, WatchSource, iso_now, utcnow
from ..telemetry import log_invocation

log = logging.getLogger("norma.api")

MAX_UPLOAD_BYTES = 4 * 1024 * 1024
URL_TTL_S = 900
MAX_RUNS = 400  # Revisiones leídas para la actividad (90 días × 4 al día)
MAX_NOISE_HUNKS = 5
MAX_HUNK_TEXT = 4_000

SourceId = Annotated[str, Path(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
EventId = Annotated[str, Path(pattern=r"^evt-\d{8}T\d{6}Z-[0-9a-f]{6}$")]
ActionId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,40}$")]

LOCAL_FILE_PREFIXES = ("raw/", "outbox/")
CONTENT_TYPES = {".pdf": "application/pdf", ".ics": "text/calendar", ".eml": "message/rfc822"}


class ApiError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail


def create_app(container: Container | None = None) -> FastAPI:
    c = container or build_container()
    public_demo = c.settings.app_mode == "aws" and c.settings.is_demo
    app = FastAPI(title="Norma Clara API", version="1.0.0")
    app.state.container = c
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(c.settings.allowed_origins),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    def _source_view(s: WatchSource) -> dict[str, Any]:
        data = s.model_dump(mode="json", exclude={"checklist", "team_profile"} if public_demo else {"checklist"})
        data["checklist_count"] = len(s.checklist)
        if not public_demo:
            data["owner_email"] = s.team_profile.owner_email
        return data

    @app.middleware("http")
    async def _protect_public_demo(request: Request, call_next):
        if public_demo and (request.method == "POST" or request.url.path.endswith("/ics")):
            return JSONResponse(status_code=403, content={"detail": "La demo pública en AWS es de solo lectura"})
        return await call_next(request)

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

    def _run_cycle(source_id: str, request: Request) -> dict[str, Any]:
        try:
            res = c.pipeline.run(source_id, mode="manual", advance=True)
        except SourceNotFound as exc:
            raise ApiError(404, "Fuente no encontrada") from exc
        run = record_check_run(c.repo, "MANUAL", [res])
        gateway = request.scope.get("aws.event", {}).get("requestContext", {})
        log_invocation(request.scope.get("aws.context"), gateway_request_id=gateway.get("requestId"),
                       trigger="manual", run_id=run.run_id if run else None,
                       source_id=source_id, event_id=res.event_id, outcome=res.outcome)
        return res.to_dict()

    def _noise_hunks(event: Event) -> list[dict[str, Any]]:
        """Hasta 5 bloques de un Evento de ruido, para mostrar qué cambió (Req. 36.2)."""
        if event.event_type != "NOISE" or not event.s3_diff_key or not c.store.exists(event.s3_diff_key):
            return []
        hunks = json.loads(c.store.get(event.s3_diff_key)).get("hunks", [])[:MAX_NOISE_HUNKS]
        return [
            {
                "removed_text": (h.get("removed_text") or "")[:MAX_HUNK_TEXT],
                "added_text": (h.get("added_text") or "")[:MAX_HUNK_TEXT],
                "page_v1": h.get("page_v1"),
                "page_v2": h.get("page_v2"),
            }
            for h in hunks
        ]

    def _action_view(a: Any, source_id: str, event_id: str) -> dict[str, Any]:
        data = a.model_dump(mode="json")
        if public_demo:
            for key in ("artifact_key", "external_id", "error_message"):
                data.pop(key, None)
            return data
        data["external_url"] = c.store.presigned_url(a.artifact_key, URL_TTL_S) if a.artifact_key else None
        if a.type == "CREATE_DEADLINE_EVENT" and a.status == "DISPATCHED":
            data["ics_path"] = f"/api/events/{source_id}/{event_id}/actions/{a.action_id}/ics"
        return data

    # ------------------------------------------------------------------ rutas
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        import fitz

        return {
            "status": "ok",
            "app_mode": c.settings.app_mode,
            "bedrock_mode": c.settings.bedrock_mode,
            "deployment_profile": c.settings.deployment_profile,
            "pymupdf": fitz.VersionBind,
            "read_only": public_demo,
        }

    def _radar_row(s: WatchSource) -> dict[str, Any]:
        """Fila del Radar con la Fecha_del_Documento de la versión vigente (Req. 36.6)."""
        data = _source_view(s)
        base = c.repo.get_version(s.source_id, s.latest_version_ts) if s.latest_version_ts else None
        data["latest_published_at"] = base.published_at if base else None
        return data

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
            "sources": [_radar_row(s) for s in sources],
        }

    @app.post("/api/sources/{source_id}/check")
    def check(source_id: SourceId, request: Request) -> dict[str, Any]:
        _source_or_404(source_id)
        cooldown = c.settings.manual_check_cooldown_s
        now = utcnow()
        not_after = (now - timedelta(seconds=cooldown)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if cooldown > 0 and not c.repo.claim_manual_check(source_id, iso_now(), not_after):
            return JSONResponse(
                status_code=429,
                content={"detail": "Esta fuente se revisó hace menos de un minuto"},
                headers={"Retry-After": str(cooldown)},
            )
        return _run_cycle(source_id, request)

    @app.get("/api/sources/{source_id}/timeline")
    def timeline(source_id: SourceId) -> dict[str, Any]:
        source = _source_or_404(source_id)
        versions = c.repo.list_versions(source_id)
        events = c.repo.list_events_for_source(source_id)
        return {
            "source": _source_view(source),
            "versions": timeline_versions(versions, events, lambda key: c.store.presigned_url(key, URL_TTL_S)),
            "next_check_at": next_check_at(source, c.repo.list_check_runs(limit=MAX_RUNS)),
        }

    @app.get("/api/activity")
    def activity(
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 10,
        before: Annotated[str | None, Query(max_length=120, pattern=r"^[0-9T:.\-Z]+\|[A-Za-z0-9_-]+$")] = None,
        type: Annotated[str | None, Query()] = None,  # noqa: A002 - nombre del contrato
    ) -> dict[str, Any]:
        if type is not None and type not in ACTIVITY_TYPES:
            raise ApiError(422, f"type debe ser uno de: {', '.join(sorted(ACTIVITY_TYPES))}")
        names = {s.source_id: s.name for s in c.repo.list_sources()}
        events = c.repo.list_events_by_type("CRITICAL") + c.repo.list_events_by_type("NOISE")
        return build_activity(events, c.repo.list_check_runs(limit=MAX_RUNS), names, type, before, limit)

    @app.post("/api/sources/{source_id}/upload")
    async def upload(source_id: SourceId, request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
        source = _source_or_404(source_id)
        if source.connector_type != "MANUAL":
            raise ApiError(409, "La carga manual solo está disponible para fuentes de tipo MANUAL")
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ApiError(413, "El archivo excede 4 MB")
        if not is_pdf(data):
            raise ApiError(422, "El archivo no es un PDF válido")
        c.store.put(upload_key(source_id), data, "application/pdf")
        return _run_cycle(source_id, request)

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
        for side, v in (("v1", v1), ("v2", v2)):
            data[f"{side}_published_at"] = v.published_at if v else None
            data[f"{side}_origin_note"] = v.origin_note if v else None
            data[f"{side}_processed_at"] = v.created_at if v else None
        data["noise_hunks"] = _noise_hunks(event)
        if event.notification is not None:  # Estado_del_Aviso (Req. 42.4)
            key = event.notification.artifact_key
            if public_demo:
                notice = data["notification"]
                notice["accepted_by_ses"] = bool(notice["message_id"]) and notice["status"] == "SENT"
                for field in ("recipient", "message_id", "artifact_key"):
                    notice.pop(field, None)
                if notice["reason"] not in ("NO_RECIPIENT", "DAILY_CAP"):
                    notice["reason"] = None
            else:
                data["notification"]["artifact_url"] = c.store.presigned_url(key, URL_TTL_S) if key else None
        data["source"] = (
            {
                "source_id": source.source_id,
                "name": source.name,
                "agency": source.agency,
                "source_url": source.source_url,
                **({} if public_demo else {"owner_email": source.team_profile.owner_email}),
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
                    "human_review": review_summary(e),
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
