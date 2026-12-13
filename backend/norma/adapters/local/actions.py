"""Adaptador de acciones local: `.eml`, `.ics` y checklist bajo `local_data/` (Req. 15.7)."""
from __future__ import annotations

import uuid
from typing import Any

from ...actions.artifacts import build_eml, build_ics, outbox_key, parse_due_date
from ...models import ChecklistItem
from ...ports import AdapterError, ObjectStore, Repository


class LocalActionAdapter:
    def __init__(self, store: ObjectStore, repo: Repository, sender: str = "norma-clara@localhost") -> None:
        self.store = store
        self.repo = repo
        self.sender = sender or "norma-clara@localhost"

    def draft_email(self, subject: str, body: str, recipient: str, ctx: dict[str, Any]) -> dict:
        message_id = f"<local-{uuid.uuid4().hex[:12]}@norma-clara.local>"
        key = outbox_key(ctx, "eml")
        self.store.put(key, build_eml(self.sender, recipient, subject, body, message_id), "message/rfc822")
        return {"external_id": message_id, "artifact_key": key}

    def create_deadline_event(
        self, title: str, due_date: str, description: str, recipient: str, ctx: dict[str, Any]
    ) -> dict:
        due = parse_due_date(due_date)
        if due is None:
            raise AdapterError("Fecha inválida")
        key = outbox_key(ctx, "ics")
        uid = f"{ctx['event_id']}-{ctx['action_id']}"
        self.store.put(key, build_ics(uid, title, due, description), "text/calendar")
        return {"external_id": f"local-schedule-{uid}", "artifact_key": key}

    def update_checklist(
        self, source_id: str, item_label: str, priority: str, source_url: str, ctx: dict[str, Any] | None = None
    ) -> dict:
        ctx = ctx or {}
        item = ChecklistItem(
            item_label=item_label,
            priority=priority,
            source_url=source_url,
            event_id=ctx.get("event_id"),
            action_id=ctx.get("action_id"),
        )
        self.repo.append_checklist(source_id, item.model_dump(mode="json"))
        return {"external_id": f"checklist-{source_id}-{ctx.get('action_id', uuid.uuid4().hex[:6])}", "artifact_key": None}
