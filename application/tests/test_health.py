
from fastapi.testclient import TestClient

from app.main import app as coordinator_app
from app.shard.main import app as shard_app


def test_coordinator_health_check() -> None:
    client = TestClient(coordinator_app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_shard_health_check() -> None:
    client = TestClient(shard_app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
