"""Allowlisted application spans. The optional ADOT layer owns the SDK/exporter."""
from __future__ import annotations

import json
import logging
import os
import re
from contextlib import contextmanager

try:
    from opentelemetry import trace
except ImportError:  # Local mode and deployments without the ADOT layer.
    trace = None

log = logging.getLogger(__name__)


@contextmanager
def pipeline_span(key):
    if trace is None:
        yield None
        return
    with trace.get_tracer(__name__).start_as_current_span(
        f"pipeline.{key}", record_exception=False, set_status_on_exception=False
    ) as span:
        yield span


def aws_call_started(model, context, **_):
    service = model.service_model.service_id
    context["norma_span"] = trace.get_tracer(__name__).start_span(
        f"{service}.{model.name}", kind=trace.SpanKind.CLIENT,
        attributes={"rpc.system": "aws-api", "rpc.service": service, "rpc.method": model.name},
    )


def aws_call_finished(context, http_response=None, exception=None, **_):
    span = context.pop("norma_span", None)
    if span is None:
        return
    if http_response is not None:
        span.set_attribute("http.response.status_code", http_response.status_code)
    if exception is not None or (http_response is not None and http_response.status_code >= 400):
        span.set_status(trace.StatusCode.ERROR)
    span.end()


def instrument_aws_calls():
    if trace is None or os.environ.get("AWS_LAMBDA_EXEC_WRAPPER") != "/opt/otel-instrument":
        return
    import boto3

    if boto3.DEFAULT_SESSION is None:
        boto3.setup_default_session()
    session = boto3.DEFAULT_SESSION
    session.events.register("before-call", aws_call_started, unique_id="norma-start-span")
    session.events.register("after-call", aws_call_finished, unique_id="norma-end-span")
    session.events.register("after-call-error", aws_call_finished, unique_id="norma-error-span")


def log_invocation(context, *, gateway_request_id=None, **fields):
    trace_id = None
    if trace is not None:
        span = trace.get_current_span().get_span_context()
        if span.is_valid and span.trace_flags.sampled:
            value = f"{span.trace_id:032x}"
            trace_id = f"1-{value[:8]}-{value[8:]}"
    if trace_id is None:
        header = dict(part.split("=", 1) for part in os.environ.get("_X_AMZN_TRACE_ID", "").split(";") if "=" in part)
        if header.get("Sampled") == "1" and re.fullmatch(r"1-[0-9a-f]{8}-[0-9a-f]{24}", header.get("Root", "")):
            trace_id = header["Root"]
    log.info(json.dumps({"msg": "invocation", "lambda_request_id": getattr(context, "aws_request_id", None),
                         "gateway_request_id": gateway_request_id, "trace_id": trace_id, **fields}))
