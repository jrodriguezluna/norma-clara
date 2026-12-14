"""Registro de fuentes y reinicio del modo demo (Req. 1.3, 1.4, 17.3-17.5, 17.7).

Las fuentes se declaran en un Archivo_de_Fuentes YAML (ver `norma.sources_file`).
"""
from __future__ import annotations

import time
from typing import Any

from .analysis.base import due_date_is_past
from .models import WatchSource, utcnow

DEMO_PREFIXES = ("raw", "parsed", "diffs", "outbox")
# Prefijos por fuente que borra --prune (no incluye analysis_cache).
PURGE_PREFIXES = ("raw", "parsed", "diffs", "outbox", "uploads")
# Casos que el reinicio deja ya procesados como ruido (Req. 17.4).
PRELOAD_NOISE_CASES = {"case_2_cosmetic_noise"}
LAST_RESET_KEY = "last_demo_reset_at"


class ResetTooSoon(Exception):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__(f"Reinicio reciente; espera {retry_after_s} s")
        self.retry_after_s = retry_after_s


DESCRIPTIVE_FIELDS = ("name", "agency", "domain", "source_url", "connector_type", "team_profile", "reference_url")


def upsert_sources(repo: Any, sources: list[WatchSource]) -> list[str]:
    """Registra o sobrescribe los atributos descriptivos sin duplicar (Req. 1.4)."""
    done = []
    for s in sources:
        current = repo.get_source(s.source_id)
        if current is None:
            repo.put_source(s)
        else:
            merged = current.model_copy(update={f: getattr(s, f) for f in DESCRIPTIVE_FIELDS})
            repo.put_source(merged)
        done.append(s.source_id)
    return done


def _case_name(source: WatchSource) -> str:
    return source.source_url.removeprefix("demo://")


REOPEN_FROM = ("DISPATCHED", "DISMISSED")
CLEARED_ACTION_FIELDS = {"dispatched_at": None, "dismissed_at": None, "artifact_key": None, "external_id": None}


def reopen_latest_actions(container: Any, source: WatchSource) -> int:
    """Devuelve a PENDING_APPROVAL las acciones ya decididas del último crítico (Req. 38.3).

    No borra Versiones, Eventos ni Revisiones: solo los artefactos y los ítems de
    checklist que esas acciones crearon. Una fecha vencida queda marcada (Req. 38.4).
    """
    repo, store = container.repo, container.store
    sid, eid = source.source_id, source.latest_critical_event_id
    event = repo.get_event(sid, eid) if eid else None
    if event is None:
        return 0
    today = utcnow().date()
    reopened = 0
    for action in event.proposed_actions:
        if action.status not in REOPEN_FROM:
            continue
        patch = dict(CLEARED_ACTION_FIELDS)
        if action.type == "CREATE_DEADLINE_EVENT":
            patch["due_date_past"] = due_date_is_past(action.payload.due_date, today)
        if repo.transition_action(sid, eid, action.action_id, "PENDING_APPROVAL", patch, expected_status=action.status):
            reopened += 1
    if reopened:
        store.delete_prefix(f"outbox/{sid}/{eid}/")
        current = repo.get_source(sid)
        kept = [i.model_dump(mode="json") for i in current.checklist if i.event_id != eid]
        repo.set_source_fields(sid, {"checklist": kept, "current_status": "CRITICAL_CHANGE"})
    return reopened


def find_orphan_sources(repo: Any, keep_ids: set[str] | list[str]) -> list[dict[str, Any]]:
    """Fuentes de la base que no están en `keep_ids`, con sus conteos (`__meta__` nunca aparece)."""
    keep = set(keep_ids)
    return [
        {
            "source_id": s.source_id,
            "name": s.name,
            "versions": len(repo.list_versions(s.source_id)),
            "events": len(repo.list_events_for_source(s.source_id)),
        }
        for s in repo.list_sources()
        if s.source_id not in keep
    ]


def delete_source_completely(container: Any, source_id: str, keep_ids: set[str] | list[str] = ()) -> int:
    """Borra la fuente (registro, versiones, eventos, checklist) y sus objetos; devuelve los objetos borrados.

    Se niega a borrar una fuente de `keep_ids`. En S3 versionado deja marcadores de borrado
    y no purga versiones antiguas. No toca `analysis_cache/`.
    """
    if source_id in set(keep_ids):
        raise ValueError(f"La fuente {source_id} figura en el archivo; no se borra")
    container.repo.delete_source(source_id)
    return sum(container.store.delete_prefix(f"{p}/{source_id}/") for p in PURGE_PREFIXES)


def reset_demo(container: Any, cooldown_s: int | None = None, now: float | None = None) -> dict[str, Any]:
    """Reinicia las fuentes DEMO de prueba y reabre las acciones del último crítico de las demás.

    Si no hay nada que reiniciar ni reabrir, no cambia nada y lo dice en `message`.
    """
    repo, store, pipeline = container.repo, container.store, container.pipeline
    cooldown = container.settings.demo_reset_cooldown_s if cooldown_s is None else cooldown_s
    now = time.time() if now is None else now
    last = repo.get_meta(LAST_RESET_KEY)
    if last is not None and cooldown > 0:
        elapsed = now - float(last)
        if elapsed < cooldown:
            raise ResetTooSoon(int(cooldown - elapsed) + 1)
    repo.put_meta(LAST_RESET_KEY, str(now))

    results: dict[str, Any] = {}
    for source in repo.list_sources():
        if source.connector_type != "DEMO":
            reopened = reopen_latest_actions(container, source)
            if reopened:
                results[source.source_id] = {"reopened_actions": reopened}
            continue
        sid = source.source_id
        repo.delete_source_data(sid)
        for prefix in DEMO_PREFIXES:
            store.delete_prefix(f"{prefix}/{sid}/")
        repo.set_source_fields(
            sid,
            {
                "last_sha256": None,
                "latest_version_label": None,
                "latest_version_ts": None,
                "latest_critical_event_id": None,
                "current_status": "OK",
                "noise_discarded_count": 0,
                "last_checked_at": None,
                "checklist": [],
                "demo_cursor": 0,
            },
        )
        cycles = [pipeline.run(sid, mode="scheduled", advance=True).outcome]
        if _case_name(source) in PRELOAD_NOISE_CASES:
            cycles.append(pipeline.run(sid, mode="scheduled", advance=True).outcome)
        results[sid] = cycles
    out: dict[str, Any] = {"reset": True, "sources": results}
    if not results:
        out["message"] = "No hay fuentes DEMO ni acciones decididas que reabrir; no se cambió nada"
    return out
