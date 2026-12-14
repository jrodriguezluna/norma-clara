"""Adaptador de acciones AWS: SES, EventBridge Scheduler y DynamoDB (Req. 15.2, 15.3, 15.6)."""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import boto3

from ...actions.artifacts import build_eml, build_ics, outbox_key, parse_due_date
from ...models import ChecklistItem
from ...ports import AdapterError, ObjectStore, Repository

CHILE_TZ = ZoneInfo("America/Santiago")
REMINDER_HOUR = time(9, 0)
MIN_LEAD = timedelta(minutes=5)
SES_SEND_TARGET = "arn:aws:scheduler:::aws-sdk:sesv2:sendEmail"


def reminder_time(due: date, now: datetime) -> datetime:
    """09:00 America/Santiago del día anterior a `due`, o ahora + 5 min si eso está a < 5 min."""
    target = datetime.combine(due - timedelta(days=1), REMINDER_HOUR, tzinfo=CHILE_TZ)
    now_cl = now.astimezone(CHILE_TZ)
    if target < now_cl + MIN_LEAD:
        target = now_cl + MIN_LEAD
    return target.replace(microsecond=0)


def schedule_name(ctx: dict[str, Any]) -> str:
    raw = f"nc-{ctx['event_id']}-{ctx['action_id']}"
    return re.sub(r"[^0-9A-Za-z_.-]", "-", raw)[:64]


def _ses_input(sender: str, recipient: str, subject: str, body: str) -> dict[str, Any]:
    return {
        "FromEmailAddress": sender,
        "Destination": {"ToAddresses": [recipient]},
        "Content": {
            "Simple": {
                "Subject": {"Data": subject[:200], "Charset": "UTF-8"},
                "Body": {"Text": {"Data": body, "Charset": "UTF-8"}},
            }
        },
    }


class AwsActionAdapter:
    def __init__(
        self,
        store: ObjectStore,
        repo: Repository,
        sender: str,
        scheduler_role_arn: str,
        schedule_group: str,
        region: str = "us-east-1",
        ses_client=None,
        scheduler_client=None,
        now=lambda: datetime.now(timezone.utc),
    ) -> None:
        self.store = store
        self.repo = repo
        self.sender = sender
        self.scheduler_role_arn = scheduler_role_arn
        self.schedule_group = schedule_group
        self.region = region
        self._ses = ses_client
        self._scheduler = scheduler_client
        self.now = now

    @property
    def ses(self):
        if self._ses is None:
            self._ses = boto3.client("sesv2", region_name=self.region)
        return self._ses

    @property
    def scheduler(self):
        if self._scheduler is None:
            self._scheduler = boto3.client("scheduler", region_name=self.region)
        return self._scheduler

    def draft_email(self, subject: str, body: str, recipient: str, ctx: dict[str, Any]) -> dict:
        if not self.sender:
            raise AdapterError("SES_SENDER no está configurado")
        resp = self.ses.send_email(**_ses_input(self.sender, recipient, subject, body))
        message_id = resp["MessageId"]
        key = outbox_key(ctx, "eml")
        try:
            self.store.put(key, build_eml(self.sender, recipient, subject, body, f"<{message_id}>"), "message/rfc822")
        except Exception:
            logging.getLogger(__name__).warning("action_email_copy_failed", extra={"external_id": message_id})
            key = None
        return {"external_id": message_id, "artifact_key": key}

    def create_deadline_event(
        self, title: str, due_date: str, description: str, recipient: str, ctx: dict[str, Any]
    ) -> dict:
        due = parse_due_date(due_date)
        if due is None:
            raise AdapterError("Fecha inválida")
        if not (self.sender and self.scheduler_role_arn):
            raise AdapterError("SES_SENDER o SCHEDULER_ROLE_ARN no están configurados")
        when = reminder_time(due, self.now())
        name = schedule_name(ctx)
        subject = f"Recordatorio: {title} vence el {due.isoformat()}"
        body = f"{description}\n\nFecha límite: {due.isoformat()}\nFuente: {ctx.get('source_name', '')}"
        self.scheduler.create_schedule(
            Name=name,
            GroupName=self.schedule_group,
            ScheduleExpression=f"at({when.strftime('%Y-%m-%dT%H:%M:%S')})",
            ScheduleExpressionTimezone="America/Santiago",
            FlexibleTimeWindow={"Mode": "OFF"},
            ActionAfterCompletion="DELETE",
            Target={
                "Arn": SES_SEND_TARGET,
                "RoleArn": self.scheduler_role_arn,
                "Input": json.dumps(_ses_input(self.sender, recipient, subject, body), ensure_ascii=False),
                "RetryPolicy": {"MaximumRetryAttempts": 3},
            },
            Description=f"Norma Clara: {title}"[:512],
        )
        key = outbox_key(ctx, "ics")
        uid = f"{ctx['event_id']}-{ctx['action_id']}"
        self.store.put(key, build_ics(uid, title, due, description), "text/calendar")
        return {"external_id": name, "artifact_key": key, "scheduled_for": when.isoformat()}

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
        return {"external_id": f"checklist-{source_id}-{ctx.get('action_id', '')}", "artifact_key": None}
