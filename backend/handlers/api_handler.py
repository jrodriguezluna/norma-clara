"""Lambda de la API: FastAPI detrás de API Gateway HTTP API vía Mangum (Req. 18.3)."""
from __future__ import annotations

import logging

from mangum import Mangum

from norma.api.app import create_app
from norma.telemetry import instrument_aws_calls, log_invocation

logging.getLogger().setLevel(logging.INFO)

instrument_aws_calls()
app = create_app()
_adapter = Mangum(app, lifespan="off")


def handler(event, context):
    response = _adapter(event, context)
    log_invocation(context, gateway_request_id=(event.get("requestContext") or {}).get("requestId"),
                   status=response.get("statusCode"))
    return response
