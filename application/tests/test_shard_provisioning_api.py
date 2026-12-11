from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.routes import shards as shards_route
from app.main import app
from app.schemas.shard import ShardRegistration
from app.services.shard_provisioner import ShardProvisioningError
from app.services.shard_registry import shard_registry


@pytest.fixture(autouse=True)
def reset_registry():
    shard_registry.clear()
    yield
    shard_registry.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def configured_settings(monkeypatch):
    monkeypatch.setattr(
        shards_route,
        "settings",
        SimpleNamespace(
            shard_provisioning_token="test-provisioning-token",
            shard_image="cloud-capstone:local",
            docker_network_name="cloud-capstone",
            coordinator_url="http://coordinator:8000",
        ),
    )


class FakeProvisioningService:
    async def provision_group(self, coordinator_url):
        shard_id = "shard-api-test"

        shard_registry.create_group(shard_id)

        for index, (replica_id, role) in enumerate(
            (
                ("api-leader", "leader"),
                ("api-follower-1", "follower"),
                ("api-follower-2", "follower"),
            )
        ):
            shard_registry.register(
                ShardRegistration(
                    shardId=shard_id,
                    replicaId=replica_id,
                    role=role,
                    baseUrl=f"http://127.0.0.1:{9100 + index}",
                )
            )

        replicas = shard_registry.get_replicas(shard_id)
        shard_registry.activate_group(shard_id, replicas)
        shard_registry.bootstrap_committed_topology(shard_id)

        return shard_id


def test_provision_endpoint_returns_503_when_token_is_not_configured(
    client,
    monkeypatch,
):
    monkeypatch.setattr(
        shards_route,
        "settings",
        SimpleNamespace(
            shard_provisioning_token="",
            shard_image="cloud-capstone:local",
            docker_network_name="cloud-capstone",
            coordinator_url="http://coordinator:8000",
        ),
    )

    response = client.post("/v1/internal/shards/provision")

    assert response.status_code == 503


def test_provision_endpoint_rejects_missing_token(
    client,
    configured_settings,
):
    response = client.post("/v1/internal/shards/provision")

    assert response.status_code == 401


def test_provision_endpoint_rejects_invalid_token(
    client,
    configured_settings,
):
    response = client.post(
        "/v1/internal/shards/provision",
        headers={"X-Provisioning-Token": "wrong-token"},
    )

    assert response.status_code == 401


def test_provision_endpoint_returns_active_shard_group(
    client,
    configured_settings,
    monkeypatch,
):
    monkeypatch.setattr(
        shards_route,
        "get_provisioning_service",
        lambda: FakeProvisioningService(),
    )

    response = client.post(
        "/v1/internal/shards/provision",
        headers={
            "X-Provisioning-Token": "test-provisioning-token",
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "shardId": "shard-api-test",
        "lifecycleState": "ACTIVE",
        "replicaCount": 3,
    }


def test_provision_endpoint_returns_502_on_provisioning_failure(
    client,
    configured_settings,
    monkeypatch,
):
    class FailingProvisioningService:
        async def provision_group(self, coordinator_url):
            raise ShardProvisioningError("Provisioning failed.")

    monkeypatch.setattr(
        shards_route,
        "get_provisioning_service",
        lambda: FailingProvisioningService(),
    )

    response = client.post(
        "/v1/internal/shards/provision",
        headers={
            "X-Provisioning-Token": "test-provisioning-token",
        },
    )

    assert response.status_code == 502


def test_provision_endpoint_returns_503_when_service_is_unavailable(
    client,
    configured_settings,
    monkeypatch,
):
    def unavailable_service():
        raise RuntimeError("Docker is unavailable.")

    monkeypatch.setattr(
        shards_route,
        "get_provisioning_service",
        unavailable_service,
    )

    response = client.post(
        "/v1/internal/shards/provision",
        headers={
            "X-Provisioning-Token": "test-provisioning-token",
        },
    )

    assert response.status_code == 503


def test_provision_endpoint_is_documented_in_openapi(client):
    schema = client.get("/openapi.json").json()

    operation = schema["paths"]["/v1/internal/shards/provision"]["post"]

    assert "201" in operation["responses"]
    assert "401" in operation["responses"]
    assert "502" in operation["responses"]
    assert "503" in operation["responses"]
