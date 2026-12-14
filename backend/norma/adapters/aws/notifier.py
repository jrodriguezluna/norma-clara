"""Aviso por correo en Modo_AWS: Amazon SES v2 más una copia `.eml` en S3 (Req. 41.11)."""
from __future__ import annotations

from typing import Any

import boto3

from ...actions.artifacts import build_eml, notice_key
from ...ports import AdapterError, ObjectStore
from .actions import _ses_input


class SesNotifier:
    service_label = "Amazon SES"

    def __init__(self, store: ObjectStore, sender: str, region: str = "us-east-1", ses_client=None) -> None:
        self.store = store
        self.sender = sender
        self.region = region
        self._ses = ses_client

    @property
    def ses(self):
        if self._ses is None:
            self._ses = boto3.client("sesv2", region_name=self.region)
        return self._ses

    def send_notice(self, subject: str, body: str, recipient: str, ctx: dict[str, Any]) -> dict:
        if not self.sender:
            raise AdapterError("SES_SENDER no está configurado")
        resp = self.ses.send_email(**_ses_input(self.sender, recipient, subject, body))
        message_id = resp["MessageId"]
        key = notice_key(ctx)
        eml = build_eml(self.sender, recipient, subject, body, f"<{message_id}>", kind="aviso")
        self.store.put(key, eml, "message/rfc822")
        return {"external_id": message_id, "artifact_key": key}
