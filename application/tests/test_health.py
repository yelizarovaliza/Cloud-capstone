from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.routes import health as health_routes
from app.core.config import settings
from app.main import app as coordinator_app
from app.shard.main import app as shard_app


def test_coordinator_health_reports_process_and_group_readiness(
    monkeypatch,
):
    replica = SimpleNamespace(role="leader")

    monkeypatch.setattr(
        health_routes.shard_registry,
        "get_topology",
        lambda topology: ("shard-1",),
    )
    monkeypatch.setattr(
        health_routes.shard_registry,
        "get_replicas",
        lambda shard_id: [
            replica,
            SimpleNamespace(role="follower"),
            SimpleNamespace(role="follower"),
        ],
    )
    monkeypatch.setattr(
        health_routes.shard_registry,
        "get_lifecycle_state",
        lambda shard_id: health_routes.ShardGroupLifecycle.ACTIVE,
    )

    async def ready_check(shard_id, replicas):
        return SimpleNamespace(ready=True, replica_errors={})

    monkeypatch.setattr(
        health_routes.shard_readiness_checker,
        "check_group",
        ready_check,
    )

    response = TestClient(coordinator_app).get("/health")

    assert response.status_code == 200
    body = response.json()

    assert body["processHealthy"] is True
    assert body["ready"] is True
    assert body["committedShardGroups"] == 1
    assert body["readyShardGroups"] == 1
    assert body["shardGroups"][0]["ready"] is True


def test_coordinator_reports_incomplete_group_as_not_ready(monkeypatch):
    monkeypatch.setattr(
        health_routes.shard_registry,
        "get_topology",
        lambda topology: ("shard-1",),
    )
    monkeypatch.setattr(
        health_routes.shard_registry,
        "get_replicas",
        lambda shard_id: [SimpleNamespace(role="leader")],
    )
    monkeypatch.setattr(
        health_routes.shard_registry,
        "get_lifecycle_state",
        lambda shard_id: health_routes.ShardGroupLifecycle.INITIALIZING,
    )

    response = TestClient(coordinator_app).get("/health")
    body = response.json()

    assert response.status_code == 200
    assert body["processHealthy"] is True
    assert body["ready"] is False
    assert body["readyShardGroups"] == 0
    assert body["shardGroups"][0]["ready"] is False
    assert "<group>" in body["shardGroups"][0]["replicaErrors"]


def test_coordinator_without_committed_groups_is_not_ready(monkeypatch):
    monkeypatch.setattr(
        health_routes.shard_registry,
        "get_topology",
        lambda topology: (),
    )

    response = TestClient(coordinator_app).get("/health")
    body = response.json()

    assert body["processHealthy"] is True
    assert body["ready"] is False
    assert body["committedShardGroups"] == 0


def test_version_endpoint():
    response = TestClient(coordinator_app).get("/version")

    assert response.status_code == 200
    assert response.json() == {
        "applicationName": settings.app_name,
        "version": settings.app_version,
        "buildIdentifier": settings.build_identifier,
    }


def test_shard_health_reports_process_and_replica_readiness(
    monkeypatch,
):
    monkeypatch.setattr(
        shard_app.state,
        "record_store",
        object(),
        raising=False,
    )
    monkeypatch.setattr(
        shard_app.state,
        "role",
        "leader",
        raising=False,
    )
    monkeypatch.setattr(
        shard_app.state,
        "shard_id",
        "shard-1",
        raising=False,
    )
    monkeypatch.setattr(
        shard_app.state,
        "replica_id",
        "replica-1",
        raising=False,
    )
    monkeypatch.setattr(
        shard_app.state,
        "follower_synchronizer",
        None,
        raising=False,
    )

    response = TestClient(shard_app).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "processHealthy": True,
        "ready": True,
        "replicaReady": True,
        "storageReady": True,
        "replicationReady": True,
        "shardId": "shard-1",
        "replicaId": "replica-1",
        "role": "leader",
    }


def test_follower_health_requires_synchronization_readiness(monkeypatch):
    monkeypatch.setattr(
        shard_app.state,
        "record_store",
        object(),
        raising=False,
    )
    monkeypatch.setattr(
        shard_app.state,
        "role",
        "follower",
        raising=False,
    )
    monkeypatch.setattr(
        shard_app.state,
        "follower_synchronizer",
        SimpleNamespace(is_ready=False),
        raising=False,
    )

    response = TestClient(shard_app).get("/health")
    body = response.json()

    assert body["processHealthy"] is True
    assert body["ready"] is False
    assert body["replicaReady"] is False
    assert body["replicationReady"] is False
