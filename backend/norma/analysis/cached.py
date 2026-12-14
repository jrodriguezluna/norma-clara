"""Cache_de_Analisis reproducible (Req. 31).

Con `temperature = 0`, el mismo mensaje al mismo modelo produce el mismo
análisis. La clave incluye los SHA-256 de ambas Versiones, el modelo, la versión
del prompt y un hash del mensaje de usuario (que ya contiene los Hunks enviados
y el `team_profile` sin `owner_email`). Si cambia el filtro de Hunks o el perfil
del equipo, la clave cambia y no se reutiliza un análisis desactualizado.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re

from ..core.deadline import Deadline
from ..ports import ObjectStore
from .base import AnalysisError, AnalysisRequest, AnalysisResult, Analyzer, validate_tool_input
from .prompts import PROMPT_VERSION, SYSTEM_PROMPT, build_user_prompt

log = logging.getLogger("norma.cache")
CACHE_PREFIX = "analysis_cache"


def prompt_hash(req: AnalysisRequest) -> str:
    body = SYSTEM_PROMPT + "\n" + build_user_prompt(req)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def cache_key(source_id: str, sha_v1: str, sha_v2: str, model_id: str, prompt_version: str, phash: str) -> str:
    safe_model = re.sub(r"[^A-Za-z0-9._-]", "_", model_id)
    return f"{CACHE_PREFIX}/{source_id}/{sha_v1}_{sha_v2}_{safe_model}_{prompt_version}_{phash}.json"


class CachedAnalyzer:
    """Envuelve un analizador y reutiliza respuestas validadas.

    `write=False` (modo mock) solo lee la cache: nunca guarda la respuesta fija.
    """

    cacheable = True

    def __init__(self, inner: Analyzer, store: ObjectStore, model_id: str, write: bool = True) -> None:
        self.inner = inner
        self.store = store
        self.model_id = model_id
        self.write = write
        self.written: list[str] = []  # claves guardadas (la Carga_Historica las exporta)
        self.hits: list[str] = []  # claves reutilizadas de la cache (también deben quedar versionadas)
        # Pares (source_id, sha_v1, sha_v2) cuyo análisis se rehace: se ignora la cache y se sobrescribe.
        self.bypass: set[tuple[str, str, str]] = set()

    @property
    def service_label(self) -> str:
        return getattr(self.inner, "service_label", "Analizador")

    def key(self, req: AnalysisRequest) -> str:
        return cache_key(req.source.source_id, req.sha_v1, req.sha_v2, self.model_id, PROMPT_VERSION, prompt_hash(req))

    def lookup(self, req: AnalysisRequest) -> AnalysisResult | None:
        if (req.source.source_id, req.sha_v1, req.sha_v2) in self.bypass:
            return None
        key = self.key(req)
        if not self.store.exists(key):
            return None
        try:
            data = json.loads(self.store.get(key))
            result = AnalysisResult(analysis=validate_tool_input(data), raw=data, cached=True)
            self.hits.append(key)
            return result
        except (AnalysisError, ValueError):
            log.warning("Cache inválida en %s; se ignora", key)
            return None

    def analyze(self, req: AnalysisRequest, deadline: Deadline) -> AnalysisResult:
        hit = self.lookup(req)
        if hit is not None:
            return hit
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
        if self.write:
            body = json.dumps(result.raw, ensure_ascii=False, indent=1).encode("utf-8")
            key = self.key(req)
            self.store.put(key, body, "application/json")
            self.written.append(key)
