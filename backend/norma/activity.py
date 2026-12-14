"""Actividad_Reciente y Linea_de_Tiempo (Req. 33).

Funciones puras sobre Eventos, Revisiones y Versiones ya leídos del repositorio.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable

from .models import CheckRun, Event, Version, WatchSource, parse_iso

# Resultados de una revisión que no merecen una línea propia en la actividad:
# los cambios ya aparecen como Eventos y "sin cambios" se agrupa.
QUIET_OUTCOMES = {"NO_CHANGE", "NOISE", "CRITICAL", "INITIAL_SNAPSHOT"}
SCHEDULE_INTERVAL = timedelta(hours=6)
ACTIVITY_TYPES = {"CRITICAL", "NOISE", "CHECK"}
MAX_LIMIT = 50


_EPOCH = parse_iso("1970-01-01")


def _ts(value: str | None) -> datetime:
    return parse_iso(value) if value else _EPOCH


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def actions_summary(event: Event) -> dict[str, int]:
    out = {"total": len(event.proposed_actions), "PENDING_APPROVAL": 0, "DISPATCHED": 0, "DISMISSED": 0, "SUPERSEDED": 0}
    for a in event.proposed_actions:
        out[a.status] = out.get(a.status, 0) + 1
    return out


def review_summary(e: Event) -> dict[str, str] | None:
    """Decisión humana que reclasificó el Evento, para listas y línea de tiempo (Req. 30.10)."""
    r = e.human_review
    return None if r is None else {"decision": r.decision, "reason": r.reason, "reviewed_at": r.reviewed_at}


def event_occurred_at(e: Event) -> str:
    return e.occurred_at or e.created_at


def event_item(e: Event, names: dict[str, str]) -> dict[str, Any]:
    return {
        "kind": "event",
        "id": e.event_id,
        "occurred_at": event_occurred_at(e),
        "source_id": e.source_id,
        "source_name": names.get(e.source_id, e.source_id),
        "event_type": e.event_type,
        "severity": e.severity,
        "summary_title": e.summary_title,
        "noise_reason": e.noise_reason,
        "v1_label": e.v1_label,
        "v2_label": e.v2_label,
        "published_at": e.published_at_v2,
        "processed_at": e.created_at,
        "ingest_mode": e.ingest_mode,
        "hunks_truncated": e.hunks_truncated,
        "actions": actions_summary(e),
        "human_review": review_summary(e),
    }


def is_quiet(run: CheckRun) -> bool:
    return all(r.outcome in QUIET_OUTCOMES for r in run.results)


def _run_item(run: CheckRun, names: dict[str, str]) -> dict[str, Any]:
    return {
        "kind": "check",
        "id": run.run_id,
        "occurred_at": run.started_at,
        "trigger": run.trigger,
        "sources_checked": len(run.results),
        "issues": [
            {"source_id": r.source_id, "source_name": names.get(r.source_id, r.source_id),
             "outcome": r.outcome, "message": r.message}
            for r in run.results
            if r.outcome not in QUIET_OUTCOMES
        ],
    }


def build_activity(
    events: Iterable[Event],
    runs: Iterable[CheckRun],
    names: dict[str, str],
    type_filter: str | None = None,
    before: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Eventos y Revisiones de la más reciente a la más antigua (Req. 33.3-33.5).

    Las Revisiones tranquilas consecutivas (sin fallas) se agrupan en un solo
    elemento "N revisiones sin cambios". `before` es el cursor `occurred_at|id`
    devuelto como `next_cursor`.
    """
    limit = max(1, min(limit, MAX_LIMIT))
    entries: list[tuple[datetime, str, Any]] = []
    if type_filter in (None, "CRITICAL", "NOISE"):
        for e in events:
            if type_filter is None or e.event_type == type_filter:
                entries.append((_ts(event_occurred_at(e)), e.event_id, e))
    if type_filter in (None, "CHECK"):
        for r in runs:
            entries.append((_ts(r.started_at), r.run_id, r))
    entries.sort(key=lambda x: (x[0], x[1]), reverse=True)
    if before:
        cut_ts, _, cut_id = before.partition("|")
        cut = (_ts(cut_ts), cut_id)
        entries = [x for x in entries if (x[0], x[1]) < cut]

    items: list[dict[str, Any]] = []
    last_key: tuple[datetime, str] | None = None
    consumed = 0
    for ts, key, obj in entries:
        if isinstance(obj, CheckRun) and is_quiet(obj):
            group = items[-1] if items and items[-1]["kind"] == "checks" else None
            if group is None:
                if len(items) >= limit:
                    break
                group = {"kind": "checks", "id": obj.run_id, "occurred_at": obj.started_at,
                         "oldest_at": obj.started_at, "count": 0, "sources_checked": 0}
                items.append(group)
            group["count"] += 1
            group["oldest_at"] = obj.started_at
            group["sources_checked"] = max(group["sources_checked"], len(obj.results))
        else:
            if len(items) >= limit:
                break
            items.append(event_item(obj, names) if isinstance(obj, Event) else _run_item(obj, names))
        last_key = (ts, key)
        consumed += 1
    has_more = consumed < len(entries)
    next_cursor = f"{iso(last_key[0])}|{last_key[1]}" if has_more and last_key else None
    return {"items": items, "next_cursor": next_cursor}


def next_check_at(source: WatchSource, runs: Iterable[CheckRun]) -> str | None:
    """Próxima vigilancia programada estimada: última Revision programada + 6 h (Req. 33.2)."""
    if source.connector_type == "MANUAL":
        return None
    scheduled = [r.started_at for r in runs if r.trigger == "SCHEDULED"]
    if not scheduled:
        return None
    return iso(_ts(max(scheduled, key=_ts)) + SCHEDULE_INTERVAL)


def timeline_versions(
    versions: list[Version], events: list[Event], url_for: Any
) -> list[dict[str, Any]]:
    """Versiones en orden cronológico con el Evento que produjo cada una (Req. 33.1)."""
    by_v2 = {e.v2_ts: e for e in events}
    out = []
    for v in sorted(versions, key=lambda v: v.version_ts):
        e = by_v2.get(v.version_ts)
        out.append(
            {
                "version_label": v.version_label,
                "version_ts": v.version_ts,
                "published_at": v.published_at,
                "processed_at": v.created_at,
                "origin_note": v.origin_note,
                "origin_url": v.origin_url,
                "pipeline_outcome": v.pipeline_outcome,
                "page_count": v.page_count,
                "sha256": v.sha256,
                "pdf_url": url_for(v.s3_raw_key),
                "event": None
                if e is None
                else {
                    "event_id": e.event_id,
                    "event_type": e.event_type,
                    "severity": e.severity,
                    "summary_title": e.summary_title,
                    "noise_reason": e.noise_reason,
                    "ingest_mode": e.ingest_mode,
                    "hunks_truncated": e.hunks_truncated,
                    "actions": actions_summary(e),
                    "human_review": review_summary(e),
                },
            }
        )
    return out
