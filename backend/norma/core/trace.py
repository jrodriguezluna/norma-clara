"""Recorrido de una ejecución del Pipeline (Req. 40).

Mide cada paso con el mismo reloj del Presupuesto_de_Tiempo, así la suma de
los pasos nunca supera `latency_ms`. Solo registra lo que ocurrió: un paso que
no se ejecutó queda `skipped` y sin `ms`.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Callable, Iterator

from ..telemetry import pipeline_span

TRACE_STEPS = ("fetch", "hash", "extract", "store", "diff", "semantic", "guardrail", "save")
SEP = " · "


def services(*names: str | None) -> str:
    """Une los servicios de un paso sin repetir ni dejar vacíos."""
    out: list[str] = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return SEP.join(out)


class StepHandle:
    """Permite fijar el resultado de un paso mientras se mide."""

    def __init__(self, service: str) -> None:
        self.status = "passed"
        self.detail: str | None = None
        self.service = service

    def set(self, status: str, detail: str | None = None, service: str | None = None) -> None:
        self.status = status
        self.detail = detail
        if service is not None:
            self.service = service


class Trace:
    def __init__(self, clock: Callable[[], float]) -> None:
        self.clock = clock
        self.items: dict[str, dict[str, Any]] = {
            k: {"step": k, "status": "skipped", "service": None, "ms": None, "detail": None} for k in TRACE_STEPS
        }

    @contextmanager
    def step(self, key: str, service: str) -> Iterator[StepHandle]:
        handle = StepHandle(service)
        start = self.clock()
        with pipeline_span(key) as span:
            try:
                yield handle
            except BaseException:
                handle.status = "failed"
                raise
            finally:
                ms = int((self.clock() - start) * 1000)
                self.items[key].update(status=handle.status, service=handle.service, ms=max(0, ms), detail=handle.detail)
                if span is not None:
                    span.set_attribute("norma.step.status", handle.status)

    def mark(self, key: str, status: str, service: str | None, detail: str | None) -> None:
        """Paso que el Pipeline no ejecutó ni midió (por ejemplo, la descarga de la Carga_Historica)."""
        self.items[key].update(status=status, service=service, ms=None, detail=detail)

    def set_detail(self, key: str, status: str, detail: str | None) -> None:
        self.items[key].update(status=status, detail=detail)

    def as_list(self) -> list[dict[str, Any]]:
        return [dict(self.items[k]) for k in TRACE_STEPS]
