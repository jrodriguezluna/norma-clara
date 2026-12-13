"""Cliente de Amazon Bedrock Converse con Tool Use forzado (Req. 7.1-7.4, 7.6, 7.10, 8.7)."""
from __future__ import annotations

import logging
import random
import time
from typing import Any, Callable

from ..core.deadline import Deadline
from ..models import TOOL_NAME, TOOL_SPEC
from .base import (
    MIN_ATTEMPT_BUDGET_S,
    MIN_RETRY_BUDGET_S,
    AnalysisError,
    AnalysisRequest,
    AnalysisResult,
    validate_tool_input,
)
from .prompts import SYSTEM_PROMPT, build_retry_prompt, build_user_prompt

log = logging.getLogger("norma.bedrock")

MAX_THROTTLE_ATTEMPTS = 3
CONNECT_TIMEOUT_S = 3
MAX_TOKENS = 4096


def default_client_factory(region: str) -> Callable[[float], Any]:
    def factory(read_timeout: float) -> Any:
        import boto3
        from botocore.config import Config

        cfg = Config(
            connect_timeout=CONNECT_TIMEOUT_S,
            read_timeout=max(1, int(read_timeout)),
            retries={"max_attempts": 1, "mode": "standard"},
        )
        return boto3.client("bedrock-runtime", region_name=region, config=cfg)

    return factory


def _is_throttling(exc: Exception) -> bool:
    code = getattr(exc, "response", {}).get("Error", {}).get("Code") if hasattr(exc, "response") else None
    return code == "ThrottlingException" or exc.__class__.__name__ == "ThrottlingException"


class BedrockAnalyzer:
    cacheable = True

    def __init__(
        self,
        model_id: str,
        region: str = "us-east-1",
        client_factory: Callable[[float], Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.model_id = model_id
        self.client_factory = client_factory or default_client_factory(region)
        self.sleep = sleep
        self.calls = 0

    # -------------------------------------------------------------- llamadas
    def _converse(self, messages: list[dict], deadline: Deadline, min_budget: float) -> dict:
        for attempt in range(MAX_THROTTLE_ATTEMPTS):
            remaining = deadline.remaining()
            if remaining < min_budget:
                raise AnalysisError(f"Presupuesto de tiempo insuficiente ({remaining:.1f} s)")
            client = self.client_factory(remaining)
            self.calls += 1
            try:
                return client.converse(
                    modelId=self.model_id,
                    system=[{"text": SYSTEM_PROMPT}],
                    messages=messages,
                    inferenceConfig={"temperature": 0.0, "maxTokens": MAX_TOKENS},
                    toolConfig={"tools": [TOOL_SPEC], "toolChoice": {"tool": {"name": TOOL_NAME}}},
                )
            except Exception as exc:  # botocore.ClientError, timeouts, etc.
                if _is_throttling(exc) and attempt < MAX_THROTTLE_ATTEMPTS - 1:
                    delay = min(4.0, (2**attempt) * 0.5 + random.random() * 0.25)
                    if deadline.remaining() - delay < min_budget:
                        raise AnalysisError("Throttling y sin presupuesto para reintentar") from exc
                    log.warning("Bedrock throttling, reintento %s en %.2fs", attempt + 1, delay)
                    self.sleep(delay)
                    continue
                if _is_throttling(exc):
                    raise AnalysisError("Reintentos por ThrottlingException agotados") from exc
                raise AnalysisError(f"Error de Bedrock: {exc.__class__.__name__}") from exc
        raise AnalysisError("Reintentos por ThrottlingException agotados")

    @staticmethod
    def _tool_use(response: dict) -> tuple[dict, dict]:
        message = response.get("output", {}).get("message", {})
        for block in message.get("content", []):
            tool_use = block.get("toolUse")
            if tool_use and tool_use.get("name") == TOOL_NAME:
                return message, tool_use
        raise AnalysisError("Bedrock no invocó record_compliance_analysis")

    # ----------------------------------------------------------------- API
    def analyze(self, req: AnalysisRequest, deadline: Deadline) -> AnalysisResult:
        messages = [{"role": "user", "content": [{"text": build_user_prompt(req)}]}]
        response = self._converse(messages, deadline, MIN_ATTEMPT_BUDGET_S)
        message, tool_use = self._tool_use(response)
        data = tool_use.get("input")
        return AnalysisResult(
            analysis=validate_tool_input(data),
            raw=data,
            conversation=messages + [message],
            tool_use_id=tool_use.get("toolUseId"),
        )

    def retry(
        self, req: AnalysisRequest, previous: AnalysisResult, failures: list[dict], deadline: Deadline
    ) -> AnalysisResult:
        if not previous.conversation or not previous.tool_use_id:
            raise AnalysisError("No hay conversación previa para reintentar")
        messages = previous.conversation + [
            {
                "role": "user",
                "content": [
                    {
                        "toolResult": {
                            "toolUseId": previous.tool_use_id,
                            "content": [{"text": build_retry_prompt(failures)}],
                            "status": "error",
                        }
                    }
                ],
            }
        ]
        response = self._converse(messages, deadline, MIN_RETRY_BUDGET_S)
        message, tool_use = self._tool_use(response)
        data = tool_use.get("input")
        return AnalysisResult(
            analysis=validate_tool_input(data),
            raw=data,
            conversation=messages + [message],
            tool_use_id=tool_use.get("toolUseId"),
        )
