"""Lambda de ingesta programada (EventBridge Scheduler cada 6 horas, Req. 11.1)."""
from __future__ import annotations

import logging

from norma.container import build_container
from norma.ingest import run_scheduled
from norma.telemetry import instrument_aws_calls, log_invocation

logging.getLogger().setLevel(logging.INFO)
instrument_aws_calls()

_container = None


def handler(event, context):  # noqa: ARG001 - firma de Lambda
    global _container
    if _container is None:
        _container = build_container()
    summary = run_scheduled(_container)
    log_invocation(context, trigger="scheduled", processed=summary["processed"], errors=summary["errors"])
    return summary
