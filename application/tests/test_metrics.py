
from fastapi.testclient import TestClient

from app.main import app


def test_metrics_endpoint_exposes_http_metrics() -> None:
    client = TestClient(app)

    health_response = client.get("/health")
    missing_response = client.get("/metrics-test-missing")
    metrics_response = client.get("/metrics")

    assert health_response.status_code == 200
    assert missing_response.status_code == 404
    assert metrics_response.status_code == 200

    metrics = metrics_response.text

    assert "http_requests_total" in metrics
    assert "http_request_errors_total" in metrics
    assert "http_request_duration_seconds_bucket" in metrics
    assert 'route="/health"' in metrics
