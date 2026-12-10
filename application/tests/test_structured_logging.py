import json
import logging
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.observability.logging import JsonFormatter


def test_json_formatter_produces_structured_log():
    formatter = JsonFormatter()

    record = logging.LogRecord(
        name="cloud_capstone",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="HTTP request completed",
        args=(),
        exc_info=None,
    )
    record.event = "http_request"
    record.service = "coordinator"
    record.trace_id = str(uuid.uuid4())
    record.method = "GET"
    record.path = "/health"
    record.status_code = 200
    record.duration_ms = 12.5

    result = json.loads(formatter.format(record))

    assert result["message"] == "HTTP request completed"
    assert result["event"] == "http_request"
    assert result["service"] == "coordinator"
    assert result["method"] == "GET"
    assert result["path"] == "/health"
    assert result["status_code"] == 200
    assert result["duration_ms"] == 12.5
    assert result["trace_id"] == record.trace_id
    assert "timestamp" in result


def test_request_receives_trace_id():
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert uuid.UUID(response.headers["X-Trace-ID"])


def test_request_preserves_valid_trace_id():
    client = TestClient(app)
    trace_id = str(uuid.uuid4())

    response = client.get(
        "/health",
        headers={"X-Trace-ID": trace_id},
    )

    assert response.status_code == 200
    assert response.headers["X-Trace-ID"] == trace_id
