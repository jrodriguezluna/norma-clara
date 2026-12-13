"""Registro de fuentes y reinicio del modo demo (Req. 1.3, 1.4, 17.3-17.5, 17.7).

Las fuentes se declaran en un Archivo_de_Fuentes YAML (ver `norma.sources_file`).
"""
from __future__ import annotations

import time
from typing import Any

from .models import WatchSource

DEMO_PREFIXES = ("raw", "parsed", "diffs", "outbox")
# Casos que el reinicio deja ya procesados como ruido (Req. 17.4).
PRELOAD_NOISE_CASES = {"case_2_cosmetic_noise"}
LAST_RESET_KEY = "last_demo_reset_at"


class ResetTooSoon(Exception):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__(f"Reinicio reciente; espera {retry_after_s} s")
        self.retry_after_s = retry_after_s


DESCRIPTIVE_FIELDS = ("name", "agency", "domain", "source_url", "connector_type", "team_profile")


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


def reset_demo(container: Any, cooldown_s: int | None = None, now: float | None = None) -> dict[str, Any]:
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
    return {"reset": True, "sources": results}
