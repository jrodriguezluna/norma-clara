"""Aviso por correo en Modo_Local: solo deja el `.eml` en el ObjectStore (Req. 41.11)."""
from __future__ import annotations

import uuid
from typing import Any

from ...actions.artifacts import build_eml, notice_key
from ...ports import ObjectStore


class LocalNotifier:
    service_label = "Correo local (.eml)"

    def __init__(self, store: ObjectStore, sender: str = "") -> None:
        self.store = store
        self.sender = sender or "norma-clara@localhost"

    def send_notice(self, subject: str, body: str, recipient: str, ctx: dict[str, Any]) -> dict:
        message_id = f"<local-{uuid.uuid4().hex[:12]}@norma-clara.local>"
        key = notice_key(ctx)
        eml = build_eml(self.sender, recipient, subject, body, message_id, kind="aviso")
        self.store.put(key, eml, "message/rfc822")
        return {"external_id": message_id, "artifact_key": key}
