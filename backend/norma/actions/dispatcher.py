"""Action_Dispatcher: ejecución de acciones aprobadas (Req. 14, 15)."""
from __future__ import annotations

import logging
from datetime import date
from typing import Callable

from ..models import EditedPayload, Event, ProposedAction, WatchSource, iso_now, utcnow
from ..ports import ActionAdapter, AdapterError, Repository
from .artifacts import parse_due_date

log = logging.getLogger("norma.dispatcher")

EMAIL_TYPES = {"DRAFT_EMAIL", "CREATE_DEADLINE_EVENT"}
PENDING = "PENDING_APPROVAL"


class DispatchError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _priority(severity: str) -> str:
    return {"CRITICAL": "HIGH", "HIGH": "HIGH", "MEDIUM": "MEDIUM"}.get(severity, "LOW")


class ActionDispatcher:
    def __init__(
        self,
        repo: Repository,
        adapter: ActionAdapter,
        daily_email_cap: int = 20,
        today: Callable[[], date] = lambda: utcnow().date(),
    ) -> None:
        self.repo = repo
        self.adapter = adapter
        self.daily_email_cap = daily_email_cap
        self.today = today

    # ---------------------------------------------------------------- lectura
    def _load(self, source_id: str, event_id: str, action_id: str) -> tuple[WatchSource, Event, ProposedAction]:
        source = self.repo.get_source(source_id)
        event = self.repo.get_event(source_id, event_id) if source else None
        if source is None or event is None:
            raise DispatchError(404, "Evento no encontrado")
        action = next((a for a in event.proposed_actions if a.action_id == action_id), None)
        if action is None:
            raise DispatchError(404, "Acción no encontrada")
        return source, event, action

    def _get_action(self, source_id: str, event_id: str, action_id: str) -> ProposedAction:
        _, _, action = self._load(source_id, event_id, action_id)
        return action

    def _refresh_status(self, source_id: str, event_id: str) -> None:
        source = self.repo.get_source(source_id)
        if source is None or source.latest_critical_event_id != event_id:
            return
        event = self.repo.get_event(source_id, event_id)
        if event is not None and not event.has_pending_actions() and source.current_status == "CRITICAL_CHANGE":
            self.repo.set_source_fields(source_id, {"current_status": "OK"})

    # --------------------------------------------------------------- descarte
    def dismiss(self, source_id: str, event_id: str, action_id: str) -> ProposedAction:
        _, _, action = self._load(source_id, event_id, action_id)
        if action.status != PENDING:
            raise DispatchError(409, f"La acción ya está en estado {action.status}")
        if not self.repo.transition_action(source_id, event_id, action_id, "DISMISSED", {"dismissed_at": iso_now()}):
            raise DispatchError(409, "La acción ya no está pendiente de aprobación")
        self._refresh_status(source_id, event_id)
        return self._get_action(source_id, event_id, action_id)

    # --------------------------------------------------------------- ejecución
    def dispatch(
        self, source_id: str, event_id: str, action_id: str, edited: EditedPayload | None = None
    ) -> ProposedAction:
        source, event, action = self._load(source_id, event_id, action_id)
        if action.status != PENDING:
            raise DispatchError(409, f"La acción ya está en estado {action.status}")

        payload = action.payload.model_copy(
            update={k: v for k, v in (edited.model_dump() if edited else {}).items() if v is not None}
        )
        recipient = source.team_profile.owner_email  # nunca se toma del payload (Req. 14.10)

        if action.type == "CREATE_DEADLINE_EVENT":
            due = parse_due_date(payload.due_date)
            if due is None:
                raise DispatchError(422, "La fecha límite no es una fecha ISO-8601 válida (AAAA-MM-DD)")
            if due < self.today():
                raise DispatchError(422, "La fecha límite ya pasó: ingresa una fecha futura")
            payload.due_date = due.isoformat()
        if action.type in EMAIL_TYPES and not recipient:
            raise DispatchError(422, "La fuente no tiene owner_email configurado")
        if action.type == "UPDATE_CHECKLIST" and not (payload.item_label or "").strip():
            raise DispatchError(422, "El ítem de checklist no puede estar vacío")

        if action.type in EMAIL_TYPES:
            count = self.repo.incr_counter(f"email_count#{utcnow().date().isoformat()}")
            if count > self.daily_email_cap:
                raise DispatchError(429, "Se alcanzó el tope diario de correos de la demo; intenta mañana")

        dispatched_at = iso_now()
        claim = {"payload": payload.model_dump(), "dispatched_at": dispatched_at}
        if not self.repo.transition_action(source_id, event_id, action_id, "DISPATCHED", claim):
            raise DispatchError(409, "La acción ya no está pendiente de aprobación")

        ctx = {
            "source_id": source_id,
            "event_id": event_id,
            "action_id": action_id,
            "source_name": source.name,
            "source_url": source.source_url,
        }
        try:
            if action.type == "DRAFT_EMAIL":
                result = self.adapter.draft_email(
                    payload.subject or event.summary_title, payload.body or event.business_impact, recipient, ctx
                )
            elif action.type == "CREATE_DEADLINE_EVENT":
                description = payload.body or f"{event.summary_title}\n\n{event.business_impact}"
                result = self.adapter.create_deadline_event(
                    payload.title or event.summary_title, payload.due_date, description, recipient, ctx
                )
            else:
                result = self.adapter.update_checklist(
                    source_id, payload.item_label or "", _priority(event.severity), source.source_url, ctx
                )
        except Exception as exc:  # el adaptador puede fallar por red, permisos, etc.
            log.error("Fallo del adaptador en %s/%s/%s: %s", source_id, event_id, action_id, exc)
            self.repo.transition_action(
                source_id,
                event_id,
                action_id,
                PENDING,
                {"dispatched_at": None, "payload": action.payload.model_dump()},
                expected_status="DISPATCHED",
            )
            detail = exc.args[0] if isinstance(exc, AdapterError) and exc.args else exc.__class__.__name__
            raise DispatchError(502, f"No se pudo ejecutar la acción: {detail}") from exc

        self.repo.transition_action(
            source_id,
            event_id,
            action_id,
            "DISPATCHED",
            {"artifact_key": result.get("artifact_key"), "external_id": result.get("external_id")},
            expected_status="DISPATCHED",
        )
        self._refresh_status(source_id, event_id)
        return self._get_action(source_id, event_id, action_id)
