"""Vigilancia programada sobre todas las fuentes (Req. 11.1, 11.2, 11.4, 11.5)."""
from __future__ import annotations

import json
import logging
from typing import Any

log = logging.getLogger("norma.ingest")


def run_scheduled(container: Any) -> dict[str, Any]:
    """Recorre todas las fuentes; un error en una no detiene a las demás.

    Las fuentes DEMO se re-verifican sin avanzar su secuencia. Las Versiones
    pendientes se reprocesan solas: el conector vuelve a entregar los mismos
    bytes y el pipeline reutiliza la Versión_Pendiente desde la Etapa 1.
    """
    results: list[dict[str, Any]] = []
    errors = 0
    for source in container.repo.list_sources():
        advance = source.connector_type != "DEMO"
        try:
            res = container.pipeline.run(source.source_id, mode="scheduled", advance=advance)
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
    return {"processed": len(results), "errors": errors, "results": results}
