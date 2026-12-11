import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.observability.metrics import (
    ACTIVE_SHARD_GROUP_COUNT,
    SHARD_GROUP_LIFECYCLE_COUNT,
    SHARD_REPLICA_COUNT,
)
from app.services.shard_registry import ShardGroupLifecycle, shard_registry


@pytest.fixture(autouse=True)
def reset_registry():
    shard_registry.clear()
    yield
    shard_registry.clear()


@pytest.fixture
def client():
    return TestClient(app)


def register_replica(client, shard_id, replica_id, role, port):
    return client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": shard_id,
            "replicaId": replica_id,
            "role": role,
            "baseUrl": f"http://127.0.0.1:{port}",
        },
    )


def test_register_new_shard_returns_201(client):
    response = client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "leader",
            "baseUrl": "http://127.0.0.1:8001",
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "shardId": "shard-1",
        "registered": True,
        "virtualNodeCount": 128,
    }


def test_repeated_registration_returns_200(client):
    payload = {
        "shardId": "shard-1",
        "replicaId": "replica-1",
        "role": "leader",
        "baseUrl": "http://127.0.0.1:8001",
    }

    first = client.post(
        "/v1/internal/shards/register",
        json=payload,
    )

    updated = client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "leader",
            "baseUrl": "http://127.0.0.1:8011",
        },
    )

    assert first.status_code == 201
    assert updated.status_code == 200
    assert len(shard_registry.get_all()) == 1

    stored = shard_registry.get("shard-1")
    assert stored is not None
    assert str(stored.base_url).rstrip("/") == ("http://127.0.0.1:8011")


def test_different_shard_with_same_address_returns_409(client):
    client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "leader",
            "baseUrl": "http://127.0.0.1:8001",
        },
    )

    response = client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-2",
            "replicaId": "replica-2",
            "role": "leader",
            "baseUrl": "http://127.0.0.1:8001",
        },
    )

    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert len(shard_registry.get_all()) == 1


def test_second_leader_returns_409(client):
    client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "leader",
            "baseUrl": "http://127.0.0.1:8001",
        },
    )

    response = client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-2",
            "role": "leader",
            "baseUrl": "http://127.0.0.1:8002",
        },
    )

    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")


def test_replica_role_change_returns_409(client):
    client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "leader",
            "baseUrl": "http://127.0.0.1:8001",
        },
    )

    response = client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "follower",
            "baseUrl": "http://127.0.0.1:8001",
        },
    )

    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert shard_registry.get("shard-1").role == "leader"


def test_invalid_registration_returns_400(client):
    response = client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "",
            "replicaId": "",
            "role": "leader",
            "baseUrl": "not-a-url",
        },
    )

    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")


def test_registration_rejects_unknown_replica_role(client):
    response = client.post(
        "/v1/internal/shards/register",
        json={
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "candidate",
            "baseUrl": "http://127.0.0.1:8001",
        },
    )

    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")


def test_registration_endpoint_is_in_runtime_openapi(client):
    schema = client.get("/openapi.json").json()

    operation = schema["paths"]["/v1/internal/shards/register"]["post"]

    assert "201" in operation["responses"]
    assert "200" in operation["responses"]
    assert "400" in operation["responses"]
    assert "409" in operation["responses"]

    replicas_operation = schema["paths"]["/v1/internal/shards/{shard_id}/replicas"][
        "get"
    ]
    assert "200" in replicas_operation["responses"]
    assert "404" in replicas_operation["responses"]


def test_get_replicas_returns_all_replicas_of_shard_group(client):
    register_replica(client, "shard-1", "replica-1", "leader", 8001)
    register_replica(client, "shard-1", "replica-2", "follower", 8002)
    register_replica(client, "shard-1", "replica-3", "follower", 8003)

    response = client.get("/v1/internal/shards/shard-1/replicas")

    assert response.status_code == 200
    replicas = response.json()
    assert len(replicas) == 3
    assert {replica["replicaId"] for replica in replicas} == {
        "replica-1",
        "replica-2",
        "replica-3",
    }
    assert {replica["role"] for replica in replicas} == {
        "leader",
        "follower",
    }
    assert all(replica["shardId"] == "shard-1" for replica in replicas)


def test_registration_rejects_more_than_three_replicas(client):
    register_replica(client, "shard-1", "replica-1", "leader", 8001)
    register_replica(client, "shard-1", "replica-2", "follower", 8002)
    register_replica(client, "shard-1", "replica-3", "follower", 8003)

    response = register_replica(
        client,
        "shard-1",
        "replica-4",
        "follower",
        8004,
    )

    assert response.status_code == 409
    assert len(shard_registry.get_replicas("shard-1")) == 3


def test_get_replicas_returns_404_for_unknown_shard_group(client):
    response = client.get("/v1/internal/shards/unknown/replicas")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


def test_registration_updates_shard_replica_metrics(client):
    register_replica(client, "shard-metrics", "replica-1", "leader", 8101)
    register_replica(client, "shard-metrics", "replica-2", "follower", 8102)
    register_replica(client, "shard-metrics", "replica-3", "follower", 8103)

    assert (
        SHARD_REPLICA_COUNT.labels(
            shard_id="shard-metrics",
            role="leader",
        )._value.get()
        == 1
    )
    assert (
        SHARD_REPLICA_COUNT.labels(
            shard_id="shard-metrics",
            role="follower",
        )._value.get()
        == 2
    )


def test_lifecycle_metrics_track_active_and_initializing_groups(client):
    register_replica(client, "shard-lifecycle", "leader", "leader", 8201)
    register_replica(client, "shard-lifecycle", "follower-1", "follower", 8202)
    register_replica(client, "shard-lifecycle", "follower-2", "follower", 8203)

    assert (
        SHARD_GROUP_LIFECYCLE_COUNT.labels(
            state=ShardGroupLifecycle.INITIALIZING.value
        )._value.get()
        == 1
    )
    assert ACTIVE_SHARD_GROUP_COUNT._value.get() == 0

    shard_registry.activate_group(
        "shard-lifecycle",
        shard_registry.get_replicas("shard-lifecycle"),
    )
    response = client.get("/metrics")

    assert response.status_code == 200
    assert ACTIVE_SHARD_GROUP_COUNT._value.get() == 1
    assert 'state="ACTIVE"} 1.0' in response.text
