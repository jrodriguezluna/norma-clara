"""Lambda de ingesta programada (EventBridge Scheduler cada 6 horas, Req. 11.1)."""
from __future__ import annotations

import json
import logging

from norma.container import build_container
from norma.ingest import run_scheduled

logging.getLogger().setLevel(logging.INFO)
log = logging.getLogger("norma.ingest_handler")

_container = None


def handler(event, context):  # noqa: ARG001 - firma de Lambda
    global _container
    if _container is None:
        _container = build_container()
    summary = run_scheduled(_container)
    log.info(json.dumps({"msg": "scheduled_run", **{k: summary[k] for k in ("processed", "errors")}}))
    return summary
