
from fastapi.testclient import TestClient

from app.main import app
from app.observability.metrics import REPLICATION_LAG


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


def test_replication_lag_metric_is_exposed() -> None:
    REPLICATION_LAG.labels(
        shard_id="shard-test",
        replica_id="replica-test",
    ).set(3)
    client = TestClient(app)
    response = client.get("/metrics")

    assert response.status_code == 200
    assert "replication_lag_events" in response.text
    assert 'shard_id="shard-test"' in response.text
    assert 'replica_id="replica-test"' in response.text
