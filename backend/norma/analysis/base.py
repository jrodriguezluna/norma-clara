"""Tipos comunes del Analizador_Semantico."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from pydantic import ValidationError

from ..core.deadline import Deadline
from ..core.diff_engine import Hunk
from ..models import ToolAnalysis, WatchSource

log = logging.getLogger("norma.analysis")

MIN_ATTEMPT_BUDGET_S = 5.0
MIN_RETRY_BUDGET_S = 8.0


class AnalysisError(Exception):
    """El análisis no se pudo obtener o no cumple el Tool Schema (ANALYSIS_FAILED)."""


@dataclass
class AnalysisRequest:
    source: WatchSource
    v1_label: str
    v2_label: str
    v1_page_count: int
    v2_page_count: int
    hunks: list[Hunk]
    sha_v1: str
    sha_v2: str
    mode: str = "manual"  # manual | scheduled | backfill (define maxTokens)


@dataclass
class AnalysisResult:
    analysis: ToolAnalysis
    raw: dict[str, Any]
    cached: bool = False
    conversation: list[dict[str, Any]] = field(default_factory=list)
    tool_use_id: str | None = None


class Analyzer(Protocol):
    cacheable: bool

    def analyze(self, req: AnalysisRequest, deadline: Deadline) -> AnalysisResult: ...

    def retry(
        self, req: AnalysisRequest, previous: AnalysisResult, failures: list[dict], deadline: Deadline
    ) -> AnalysisResult: ...


def validate_tool_input(data: Any) -> ToolAnalysis:
    """Valida la respuesta contra el Tool Schema; lanza AnalysisError si no cumple."""
    if not isinstance(data, dict):
        raise AnalysisError("La respuesta de la herramienta no es un objeto JSON")
    try:
        return ToolAnalysis.model_validate(data)
    except ValidationError as exc:
        # Solo ubicación y tipo de cada error: no se vuelca el documento ni el valor.
        for err in exc.errors():
            loc = ".".join(str(x) for x in err.get("loc", ()))
            log.warning("Tool Schema inválido: loc=%s tipo=%s", loc, err.get("type"))
        raise AnalysisError(f"Respuesta fuera del Tool Schema: {exc.error_count()} errores") from exc


def due_date_is_past(value: str | None, today: date) -> bool:
    from ..actions.artifacts import parse_due_date

    parsed = parse_due_date(value)
    return parsed is not None and parsed < today
