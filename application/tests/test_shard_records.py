import asyncio

import pytest
from fastapi.testclient import TestClient

from app.shard.main import app


@pytest.fixture
def client(tmp_path, monkeypatch, request):
    monkeypatch.setenv("SHARD_ID", "shard-1")
    monkeypatch.setenv("SHARD_REPLICA_ID", "replica-1")
    role = getattr(request, "param", "leader")
    monkeypatch.setenv("SHARD_ROLE", role)
    monkeypatch.setenv(
        "SHARD_BASE_URL",
        "http://127.0.0.1:8001",
    )
    monkeypatch.setenv(
        "COORDINATOR_URL",
        "http://127.0.0.1:8000",
    )
    monkeypatch.setenv(
        "SHARD_DB_PATH",
        str(tmp_path / "shard.sqlite3"),
    )

    async def fake_register(
        coordinator_url: str,
        shard_id: str,
        replica_id: str,
        role: str,
        base_url: str,
    ) -> dict:
        return {
            "shardId": shard_id,
            "registered": True,
            "virtualNodeCount": 128,
        }

    monkeypatch.setattr(
        "app.shard.main.register_with_coordinator",
        fake_register,
    )
    if role == "follower":

        async def wait_for_shutdown(self):
            await asyncio.Event().wait()

        monkeypatch.setattr(
            "app.shard.main.FollowerSynchronizer.run_forever",
            wait_for_shutdown,
        )

    with TestClient(app) as test_client:
        yield test_client


def test_internal_crud_flow(client):
    url = "/v1/internal/tables/Users/records/user-1"

    # CREATE
    response = client.post(
        url,
        json={"value": {"name": "Alice"}},
    )

    assert response.status_code == 201
    assert response.json() == {
        "tableName": "Users",
        "partitionKey": "user-1",
        "value": {"name": "Alice"},
    }

    # READ
    response = client.get(url)

    assert response.status_code == 200
    assert response.json()["value"] == {"name": "Alice"}

    # EXISTS
    response = client.get(f"{url}/exists")

    assert response.status_code == 200
    assert response.json() == {
        "tableName": "Users",
        "partitionKey": "user-1",
        "exists": True,
    }

    # DELETE
    response = client.delete(url)

    assert response.status_code == 204
    events = app.state.record_store.get_events("shard-1")
    assert [event.operation for event in events] == ["CREATE", "DELETE"]
    assert [event.offset for event in events] == [1, 2]

    # EXISTS after DELETE
    response = client.get(f"{url}/exists")

    assert response.status_code == 200
    assert response.json()["exists"] is False
    state_response = client.get(f"{url}/state")
    assert state_response.status_code == 200
    state = state_response.json()
    record_version = state.pop("recordVersion")
    assert record_version["writerId"] == "shard-1"
    assert record_version["timestamp"]
    assert state == {
        "tableName": "Users",
        "partitionKey": "user-1",
        "version": 2,
        "deleted": True,
        "value": None,
    }


def test_internal_versioned_state_returns_version_for_live_and_missing_records(
    client,
):
    url = "/v1/internal/tables/Users/records/user-1/state"

    missing_response = client.get(url)
    assert missing_response.status_code == 200
    missing_state = missing_response.json()
    assert missing_state.pop("recordVersion") == {
        "timestamp": "1970-01-01T00:00:00Z",
        "writerId": "legacy",
    }
    assert missing_state == {
        "tableName": "Users",
        "partitionKey": "user-1",
        "version": 0,
        "deleted": False,
        "value": None,
    }

    client.post(
        "/v1/internal/tables/Users/records/user-1",
        json={"value": {"name": "Alice"}},
    )
    live_response = client.get(url)
    assert live_response.status_code == 200
    live_state = live_response.json()
    record_version = live_state.pop("recordVersion")
    assert record_version["writerId"] == "shard-1"
    assert record_version["timestamp"]
    assert live_state == {
        "tableName": "Users",
        "partitionKey": "user-1",
        "version": 1,
        "deleted": False,
        "value": {"name": "Alice"},
    }


def test_create_duplicate_returns_409(client):
    url = "/v1/internal/tables/Users/records/user-1"

    first = client.post(
        url,
        json={"value": {"name": "Alice"}},
    )
    second = client.post(
        url,
        json={"value": {"name": "Bob"}},
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.headers["content-type"].startswith("application/problem+json")

    # The original value must not be overwritten.
    response = client.get(url)

    assert response.status_code == 200
    assert response.json()["value"] == {"name": "Alice"}


def test_create_response_follows_durable_record_and_event_commit(client):
    response = client.post(
        "/v1/internal/tables/Users/records/user-1",
        json={"value": {"name": "Alice"}},
    )

    assert response.status_code == 201
    store = app.state.record_store
    assert store.read("Users", "user-1") is not None
    events = store.get_events("shard-1")
    assert len(events) == 1
    assert events[0].operation == "CREATE"
    assert events[0].offset == 1


def test_leader_serves_events_after_requested_offset(client):
    for partition_key in ("user-1", "user-2", "user-3"):
        response = client.post(
            f"/v1/internal/tables/Users/records/{partition_key}",
            json={"value": {"name": partition_key}},
        )
        assert response.status_code == 201

    response = client.get(
        "/v1/internal/replication/events",
        params={"afterOffset": 1},
    )

    assert response.status_code == 200
    assert [event["offset"] for event in response.json()] == [2, 3]
    assert [event["operation"] for event in response.json()] == [
        "CREATE",
        "CREATE",
    ]


@pytest.mark.parametrize("client", ["follower"], indirect=True)
def test_follower_rejects_record_writes_and_deletes(client):
    url = "/v1/internal/tables/Users/records/user-1"

    create_response = client.post(url, json={"value": {"name": "Alice"}})
    delete_response = client.delete(url)

    assert create_response.status_code == 403
    assert delete_response.status_code == 403
    assert create_response.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert app.state.record_store.read("Users", "user-1") is None
    assert app.state.record_store.get_events("shard-1") == []


@pytest.mark.parametrize("client", ["follower"], indirect=True)
def test_follower_does_not_serve_replication_events(client):
    response = client.get("/v1/internal/replication/events")

    assert response.status_code == 403


def test_replication_endpoint_is_in_runtime_openapi(client):
    schema = client.get("/openapi.json").json()

    state_path = "/v1/internal/tables/{tableName}/records/{partitionKey}/state"
    assert state_path in schema["paths"]
    state_operation = schema["paths"][state_path]["get"]
    assert "200" in state_operation["responses"]
    assert (
        state_operation["responses"]["200"]["content"]["application/json"]["schema"][
            "$ref"
        ]
        == "#/components/schemas/ReplicaRecordState"
    )

    operation = schema["paths"]["/v1/internal/replication/events"]["get"]

    assert "200" in operation["responses"]
    assert "403" in operation["responses"]
    assert any(
        parameter["name"] == "afterOffset" and parameter["in"] == "query"
        for parameter in operation["parameters"]
    )


def test_read_and_delete_missing_record_return_404(client):
    url = "/v1/internal/tables/Users/records/missing"

    read_response = client.get(url)
    delete_response = client.delete(url)

    assert read_response.status_code == 404
    assert delete_response.status_code == 404


def test_same_partition_key_is_isolated_by_table(client):
    users_url = "/v1/internal/tables/Users/records/item-1"
    orders_url = "/v1/internal/tables/Orders/records/item-1"

    client.post(users_url, json={"value": {"type": "user"}})
    client.post(orders_url, json={"value": {"type": "order"}})

    users_record = client.get(users_url).json()
    orders_record = client.get(orders_url).json()

    assert users_record["value"] == {"type": "user"}
    assert orders_record["value"] == {"type": "order"}
