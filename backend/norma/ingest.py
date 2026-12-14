"""Vigilancia programada sobre todas las fuentes (Req. 11.1, 11.2, 11.4, 11.5)."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from .core.notice import due_for_retry
from .models import CheckResult, CheckRun, utcnow

log = logging.getLogger("norma.ingest")


def record_check_run(repo: Any, trigger: str, results: list[Any]) -> CheckRun | None:
    """Guarda la Revision (Req. 32.1). Un error al guardarla no invalida la revisión."""
    run = CheckRun(
        trigger=trigger,
        results=[
            CheckResult(
                source_id=r.source_id,
                outcome=r.outcome,
                stage_stopped=r.stage_stopped,
                event_id=r.event_id,
                message=r.message,
            )
            for r in results
        ],
    )
    try:
        repo.put_check_run(run)
        return run
    except Exception as exc:  # noqa: BLE001
        log.error(json.dumps({"msg": "check_run_not_saved", "error": repr(exc)}, ensure_ascii=False))
        return None


class _ErrorResult:
    def __init__(self, source_id: str, error: str) -> None:
        self.source_id, self.outcome, self.stage_stopped, self.event_id = source_id, "ERROR", None, None
        self.message = error


def retry_pending_notices(container: Any, now: datetime | None = None, skip: set[str] | None = None) -> int:
    """Reintenta los Avisos PENDING de las últimas 48 h y los SENDING abandonados (Req. 41.10).

    `skip` son los Eventos creados en esta misma pasada, que ya tuvieron su intento.
    Devuelve cuántos Avisos se intentaron.
    """
    now = now or utcnow()
    skip = skip or set()
    tried = 0
    try:
        events = container.repo.list_events_by_type("CRITICAL")
    except Exception as exc:  # noqa: BLE001 - los reintentos nunca invalidan la revisión
        log.error(json.dumps({"msg": "notice_retry_failed", "error": repr(exc)}, ensure_ascii=False))
        return 0
    for event in events:
        if event.event_id in skip or not due_for_retry(event, now):
            continue
        container.pipeline.try_notice(event, now=now)
        tried += 1
    return tried


def run_scheduled(container: Any) -> dict[str, Any]:
    """Recorre todas las fuentes; un error en una no detiene a las demás.

    Las fuentes DEMO se re-verifican sin avanzar su secuencia. Las Versiones
    pendientes se reprocesan solas: el conector vuelve a entregar los mismos
    bytes y el pipeline reutiliza la Versión_Pendiente desde la Etapa 1.
    """
    results: list[dict[str, Any]] = []
    cycles: list[Any] = []
    errors = 0
    for source in container.repo.list_sources():
        if source.connector_type == "MANUAL":
            continue  # solo cambian cuando alguien sube un PDF
        advance = source.connector_type != "DEMO"
        try:
            res = container.pipeline.run(source.source_id, mode="scheduled", advance=advance)
            cycles.append(res)
            results.append({"source_id": source.source_id, "outcome": res.outcome, "stage": res.stage_stopped})
        except Exception as exc:  # noqa: BLE001 - se registra y se continúa
            errors += 1
            log.error(
                json.dumps(
                    {"msg": "scheduled_source_failed", "source_id": source.source_id, "error": repr(exc)},
                    ensure_ascii=False,
                )
            )
            results.append({"source_id": source.source_id, "outcome": "ERROR", "error": exc.__class__.__name__})
            cycles.append(_ErrorResult(source.source_id, exc.__class__.__name__))
    record_check_run(container.repo, "SCHEDULED", cycles)
    created = {c.event_id for c in cycles if c.event_id}
    notices = retry_pending_notices(container, skip=created)
    return {"processed": len(results), "errors": errors, "results": results, "notices_retried": notices}
