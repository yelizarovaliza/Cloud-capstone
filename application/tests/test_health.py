from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app as coordinator_app
from app.shard.main import app as shard_app


def test_coordinator_health_check() -> None:
    client = TestClient(coordinator_app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_shard_health_check(monkeypatch) -> None:
    monkeypatch.setattr(shard_app.state, "record_store", object(), raising=False)
    monkeypatch.setattr(shard_app.state, "role", "leader", raising=False)
    monkeypatch.setattr(shard_app.state, "shard_id", "shard-1", raising=False)
    monkeypatch.setattr(shard_app.state, "replica_id", "replica-1", raising=False)
    monkeypatch.setattr(
        shard_app.state,
        "follower_synchronizer",
        None,
        raising=False,
    )

    client = TestClient(shard_app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "ready": True,
        "storageReady": True,
        "replicationReady": True,
        "shardId": "shard-1",
        "replicaId": "replica-1",
        "role": "leader",
    }


def test_follower_health_requires_synchronization_readiness(monkeypatch) -> None:
    monkeypatch.setattr(shard_app.state, "record_store", object(), raising=False)
    monkeypatch.setattr(shard_app.state, "role", "follower", raising=False)
    monkeypatch.setattr(
        shard_app.state,
        "follower_synchronizer",
        SimpleNamespace(is_ready=False),
        raising=False,
    )

    response = TestClient(shard_app).get("/health")

    assert response.json()["ready"] is False
    assert response.json()["status"] == "not_ready"
    assert response.json()["replicationReady"] is False
