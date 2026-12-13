"""Cache_de_Analisis para fuentes DEMO (Req. 7.11)."""
from __future__ import annotations

import json
import logging
import re

from ..core.deadline import Deadline
from ..ports import ObjectStore
from .base import AnalysisError, AnalysisRequest, AnalysisResult, Analyzer, validate_tool_input

log = logging.getLogger("norma.cache")


def cache_key(source_id: str, sha_v1: str, sha_v2: str, model_id: str) -> str:
    safe_model = re.sub(r"[^A-Za-z0-9._-]", "_", model_id)
    return f"analysis_cache/{source_id}/{sha_v1}_{sha_v2}_{safe_model}.json"


class CachedAnalyzer:
    """Envuelve un analizador real y reutiliza respuestas validadas por par de SHA y modelo."""

    cacheable = True

    def __init__(self, inner: Analyzer, store: ObjectStore, model_id: str) -> None:
        self.inner = inner
        self.store = store
        self.model_id = model_id

    def _key(self, req: AnalysisRequest) -> str:
        return cache_key(req.source.source_id, req.sha_v1, req.sha_v2, self.model_id)

    def _applies(self, req: AnalysisRequest) -> bool:
        return req.source.connector_type == "DEMO"

    def analyze(self, req: AnalysisRequest, deadline: Deadline) -> AnalysisResult:
        if self._applies(req):
            key = self._key(req)
            if self.store.exists(key):
                try:
                    data = json.loads(self.store.get(key))
                    return AnalysisResult(analysis=validate_tool_input(data), raw=data, cached=True)
                except (AnalysisError, ValueError):
                    log.warning("Cache inválida en %s; se ignora", key)
        result = self.inner.analyze(req, deadline)
        self._store(req, result)
        return result

    def retry(
        self, req: AnalysisRequest, previous: AnalysisResult, failures: list[dict], deadline: Deadline
    ) -> AnalysisResult:
        result = self.inner.retry(req, previous, failures, deadline)
        self._store(req, result)
        return result

    def _store(self, req: AnalysisRequest, result: AnalysisResult) -> None:
        if self._applies(req):
            body = json.dumps(result.raw, ensure_ascii=False).encode("utf-8")
            self.store.put(self._key(req), body, "application/json")
