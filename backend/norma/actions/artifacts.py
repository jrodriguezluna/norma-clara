"""Construcción de artefactos `.eml` y `.ics` compartida por ambos adaptadores."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid


def outbox_key(ctx: dict, ext: str) -> str:
    return f"outbox/{ctx['source_id']}/{ctx['event_id']}/{ctx['action_id']}.{ext}"


def notice_key(ctx: dict) -> str:
    """Copia del Aviso por correo; no choca con `{action_id}.eml` (Req. 41.11)."""
    return f"outbox/{ctx['source_id']}/{ctx['event_id']}/notice.eml"


def build_eml(
    sender: str,
    recipient: str,
    subject: str,
    body: str,
    message_id: str | None = None,
    kind: str = "accion-aprobada",
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg["Date"] = format_datetime(datetime.now(timezone.utc))
    msg["Message-ID"] = message_id or make_msgid(domain="norma-clara.local")
    msg["X-Norma-Clara"] = kind
    msg.set_content(body)
    return bytes(msg)


def parse_due_date(value: str | None) -> date | None:
    """Acepta `YYYY-MM-DD` o un datetime ISO-8601; devuelve None si es inválida."""
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    try:
        return date.fromisoformat(v)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _ics_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")
    )


def build_ics(uid: str, title: str, due: date, description: str) -> bytes:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    end = due + timedelta(days=1)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Norma Clara//Compliance//ES",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}@norma-clara",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{due.strftime('%Y%m%d')}",
        f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
        f"SUMMARY:{_ics_escape(title)}",
        f"DESCRIPTION:{_ics_escape(description)}",
        "BEGIN:VALARM",
        "TRIGGER:-P1D",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{_ics_escape(title)}",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")
