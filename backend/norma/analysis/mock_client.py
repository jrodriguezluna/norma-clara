"""Analizador mock: respuesta fija del contrato sin red (Req. 7.5)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..core.deadline import Deadline
from .base import AnalysisRequest, AnalysisResult, validate_tool_input

FIXTURE = Path(__file__).parent / "fixtures" / "case_3.json"


class MockAnalyzer:
    service_label = "Modelo simulado"  # Recorrido (Req. 40.3)
    cacheable = False

    def __init__(self, response: dict[str, Any] | None = None) -> None:
        self.response = response if response is not None else json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.calls = 0
        self.retry_calls = 0

    def analyze(self, req: AnalysisRequest, deadline: Deadline) -> AnalysisResult:
        self.calls += 1
        data = json.loads(json.dumps(self.response))
        return AnalysisResult(analysis=validate_tool_input(data), raw=data)

    def retry(
        self, req: AnalysisRequest, previous: AnalysisResult, failures: list[dict], deadline: Deadline
    ) -> AnalysisResult:
        self.retry_calls += 1
        return previous
