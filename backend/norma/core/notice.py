"""Aviso por correo de cambios críticos: decisión, texto y estados (Req. 41).

Funciones puras: no hacen I/O ni llaman a Amazon Bedrock. El texto se arma solo
con datos del Evento y de la Fuente_Vigilada; no incluye `business_impact` ni
texto de `changes`, para no reenviar texto del modelo fuera del Guardrail_de_Citas.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..models import Event, Notification, WatchSource, parse_iso

CHILE_TZ = ZoneInfo("America/Santiago")
LIVE_MODES = frozenset({"LIVE", "SCHEDULED"})
MAX_ATTEMPTS = 3
RETRY_WINDOW = timedelta(hours=48)
STALE_SENDING = timedelta(minutes=15)
MIN_NOTICE_BUDGET_S = 3.0  # Req. 41.13
NO_RECIPIENT = "NO_RECIPIENT"
DAILY_CAP = "DAILY_CAP"
MAX_REASON = 200
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

SEVERITY_LABEL = {
    "CRITICAL": "crítica",
    "HIGH": "alta",
    "MEDIUM": "media",
    "LOW": "baja",
    "NONE": "sin clasificar",
}
CLOSING = "Este correo es solo un aviso: no ejecuta ninguna acción."
NO_LINK = "Entra a Norma Clara para revisarlo."
UNVERIFIED = "Hay citas que no se pudieron verificar: revísalas en la app antes de actuar."


@dataclass(frozen=True)
class Notice:
    subject: str
    body: str


def should_notify(event: Event) -> bool:
    """Solo los críticos detectados en vivo y sin revisión humana avisan (Req. 41.1, 41.2)."""
    return event.event_type == "CRITICAL" and event.ingest_mode in LIVE_MODES and event.human_review is None


def _one_line(text: str) -> str:
    return " ".join((text or "").split())


def _day(value: str) -> str:
    """`YYYY-MM-DD` → `dd-mm-aaaa`, sin pasar por la zona horaria."""
    y, m, d = value[:10].split("-")
    return f"{d}-{m}-{y}"


def processed_at_chile(created_at: str) -> str:
    """`dd-mm-aaaa HH:MM` en America/Santiago."""
    return parse_iso(created_at).astimezone(CHILE_TZ).strftime("%d-%m-%Y %H:%M")


def document_date_line(event: Event, source: WatchSource) -> str | None:
    """"Vigente desde" para BCN (fecha de vigencia) y "Publicada el" para las demás."""
    if not event.published_at_v2:
        return None
    verb = "Vigente desde el" if source.connector_type == "CHILE_BCN" else "Publicada el"
    return f"{verb} {_day(event.published_at_v2)}"


def notice_link(app_url: str, event: Event) -> str | None:
    if not app_url or not event.v2_label:
        return None
    return f"{app_url.rstrip('/')}/fuentes/{event.source_id}/{event.v2_label}"


def _pending_line(n: int) -> str:
    if n == 0:
        return "No hay acciones propuestas pendientes."
    if n == 1:
        return "1 acción propuesta espera tu aprobación en la app. Nada se envía sin que la apruebes."
    return f"{n} acciones propuestas esperan tu aprobación en la app. Nada se envía sin que las apruebes."


def build_notice(event: Event, source: WatchSource, app_url: str = "") -> Notice:
    """Asunto y cuerpo en texto plano del Aviso (Req. 41.3 a 41.6)."""
    name = _one_line(source.name)
    title = _one_line(event.summary_title) or f"Cambio que obliga a actuar en {name}"
    lines = [
        title,
        "",
        f"Fuente: {name}",
        f"Organismo: {_one_line(source.agency)}",
        f"Urgencia: {SEVERITY_LABEL.get(event.severity, 'sin clasificar')}",
    ]
    doc_date = document_date_line(event, source)
    if doc_date:
        lines.append(doc_date)
    lines.append(f"Procesada por Norma Clara el {processed_at_chile(event.created_at)} (hora de Chile)")
    warnings = []
    if event.hunks_truncated:
        warnings.append(
            f"Análisis parcial: se analizaron {event.hunks_sent} de {event.hunks_total} bloques modificados."
        )
    if any(not c.citation_verified for c in event.changes):
        warnings.append(UNVERIFIED)
    if warnings:
        lines += ["", *warnings]
    pending = sum(1 for a in event.proposed_actions if a.status == "PENDING_APPROVAL")
    lines += ["", _pending_line(pending), ""]
    link = notice_link(app_url, event)
    lines.append(f"Revisa el cambio: {link}" if link else NO_LINK)
    lines += ["", CLOSING]
    return Notice(subject=f"Norma Clara: cambio crítico en {name}", body="\n".join(lines) + "\n")


def _ts(now: datetime) -> str:
    return now.strftime(TS_FORMAT)


def is_stale(n: Notification, now: datetime) -> bool:
    """Un `SENDING` de más de 15 minutos se considera abandonado (Req. 41.10)."""
    if n.status != "SENDING":
        return False
    if not n.claimed_at:
        return True
    return now - parse_iso(n.claimed_at) > STALE_SENDING


def claimable(n: Notification | None, now: datetime) -> bool:
    return n is not None and (n.status == "PENDING" or is_stale(n, now))


def due_for_retry(event: Event, now: datetime) -> bool:
    """La vigilancia programada reintenta los Avisos pendientes de las últimas 48 horas."""
    if not claimable(event.notification, now):
        return False
    return now - parse_iso(event.created_at) <= RETRY_WINDOW


def next_notice_state(
    current: Notification,
    outcome: str,
    now: datetime,
    *,
    recipient: str | None = None,
    message_id: str | None = None,
    artifact_key: str | None = None,
    reason: str | None = None,
) -> Notification:
    """Transiciones: PENDING → SENDING → SENT | SKIPPED, y SENDING → PENDING (attempts+1) | FAILED.

    `outcome` ∈ claim | sent | failed | skipped.
    """
    if outcome == "claim":
        if not claimable(current, now):
            raise ValueError(f"No se puede reclamar un Aviso en {current.status}")
        return current.model_copy(update={"status": "SENDING", "claimed_at": _ts(now)})
    if current.status != "SENDING":
        raise ValueError(f"El Aviso debe estar en SENDING, está en {current.status}")
    if outcome == "sent":
        return current.model_copy(
            update={
                "status": "SENT",
                "sent_at": _ts(now),
                "recipient": recipient,
                "message_id": message_id,
                "artifact_key": artifact_key,
                "reason": None,
            }
        )
    if outcome == "skipped":
        return current.model_copy(update={"status": "SKIPPED", "recipient": recipient, "reason": reason})
    if outcome == "failed":
        attempts = current.attempts + 1
        return current.model_copy(
            update={
                "status": "FAILED" if attempts >= MAX_ATTEMPTS else "PENDING",
                "attempts": attempts,
                "claimed_at": None,
                "recipient": recipient,
                "reason": (reason or "Error al enviar")[:MAX_REASON],
            }
        )
    raise ValueError(f"Resultado desconocido: {outcome}")
