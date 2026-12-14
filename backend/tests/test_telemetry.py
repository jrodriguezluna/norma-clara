import json
from types import SimpleNamespace
from unittest.mock import Mock

from norma import telemetry


def test_aws_span_records_operation_not_payload(monkeypatch):
    trace = Mock()
    monkeypatch.setattr(telemetry, "trace", trace)
    model = SimpleNamespace(name="Converse", service_model=SimpleNamespace(service_id="Bedrock Runtime"))
    context = {}
    telemetry.aws_call_started(model, context, params={"prompt": "private"})
    span = context["norma_span"]
    assert trace.get_tracer.return_value.start_span.call_args.args == ("Bedrock Runtime.Converse",)
    assert trace.get_tracer.return_value.start_span.call_args.kwargs["attributes"] == {
        "rpc.system": "aws-api", "rpc.service": "Bedrock Runtime", "rpc.method": "Converse",
    }
    telemetry.aws_call_finished(context, http_response=SimpleNamespace(status_code=429), parsed={"secret": "private"})
    span.set_status.assert_called_once_with(trace.StatusCode.ERROR)
    span.end.assert_called_once_with()
    assert context == {}


def test_invocation_correlates_sampled_native_trace(monkeypatch, caplog):
    monkeypatch.setattr(telemetry, "trace", None)
    trace_id = "1-12345678-123456789012345678901234"
    monkeypatch.setenv("_X_AMZN_TRACE_ID", f"Root={trace_id};Sampled=1")
    with caplog.at_level("INFO"):
        telemetry.log_invocation(SimpleNamespace(aws_request_id="lambda"), gateway_request_id="gateway")
    assert json.loads(caplog.records[-1].message) == {
        "msg": "invocation", "trace_id": trace_id, "lambda_request_id": "lambda", "gateway_request_id": "gateway",
    }
