import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app as coordinator_app
from app.services.record_service import record_service
from app.services.routing_record_backend import RoutingRecordBackend
from app.services.shard_client import ShardHttpClient
from app.services.shard_registry import shard_registry
from app.services.shard_router import ShardRouter
from app.services.table_registry import table_registry
from app.shard.main import app as shard_app


@pytest.fixture
def distributed_environment(tmp_path, monkeypatch):
    live_shard_id = "shard-1"
    unavailable_shard_id = "shard-2"

    live_base_url = "http://shard-1:8001"
    live_replica_urls = [
        live_base_url,
        "http://shard-1-follower-2:8102",
        "http://shard-1-follower-3:8103",
    ]
    unavailable_base_url = "http://shard-2:8002"
    unavailable_replica_urls = set()

    shard_registry.clear()
    table_registry.clear()

    original_backend = record_service.backend

    try:
        with TestClient(coordinator_app) as coordinator_client:

            async def register_with_test_coordinator(
                coordinator_url: str,
                shard_id: str,
                replica_id: str,
                role: str,
                base_url: str,
            ) -> dict:
                response = coordinator_client.post(
                    "/v1/internal/shards/register",
                    json={
                        "shardId": shard_id,
                        "replicaId": replica_id,
                        "role": role,
                        "baseUrl": base_url,
                    },
                )

                response.raise_for_status()
                return response.json()

            monkeypatch.setattr(
                "app.shard.main.register_with_coordinator",
                register_with_test_coordinator,
            )

            monkeypatch.setenv("SHARD_ID", live_shard_id)
            monkeypatch.setenv("SHARD_REPLICA_ID", "replica-1")
            monkeypatch.setenv("SHARD_ROLE", "leader")
            monkeypatch.setenv(
                "SHARD_BASE_URL",
                live_base_url,
            )
            monkeypatch.setenv(
                "COORDINATOR_URL",
                "http://coordinator:8000",
            )
            monkeypatch.setenv(
                "SHARD_DB_PATH",
                str(tmp_path / "shard.sqlite3"),
            )

            with TestClient(shard_app) as shard_client:
                for replica_number, replica_url in enumerate(
                    live_replica_urls[1:],
                    start=2,
                ):
                    follower_response = coordinator_client.post(
                        "/v1/internal/shards/register",
                        json={
                            "shardId": live_shard_id,
                            "replicaId": f"replica-1-follower-{replica_number}",
                            "role": "follower",
                            "baseUrl": replica_url,
                        },
                    )
                    assert follower_response.status_code == 201

                for replica_number in (2, 3):
                    unavailable_response = coordinator_client.post(
                        "/v1/internal/shards/register",
                        json={
                            "shardId": unavailable_shard_id,
                            "replicaId": f"replica-2-follower-{replica_number}",
                            "role": "follower",
                            "baseUrl": (
                                "http://shard-2-follower-"
                                f"{replica_number}:82{replica_number}0"
                            ),
                        },
                    )
                    assert unavailable_response.status_code == 201

                registration_response = coordinator_client.post(
                    "/v1/internal/shards/register",
                    json={
                        "shardId": unavailable_shard_id,
                        "replicaId": "replica-2",
                        "role": "leader",
                        "baseUrl": unavailable_base_url,
                    },
                )

                assert registration_response.status_code == 201
                shard_registry.activate_group(
                    live_shard_id,
                    shard_registry.get_replicas(live_shard_id),
                )
                shard_registry.activate_group(
                    unavailable_shard_id,
                    shard_registry.get_replicas(unavailable_shard_id),
                )
                shard_registry.set_target_topology(
                    (live_shard_id, unavailable_shard_id)
                )
                shard_registry.commit_target_topology()

                calls = []

                def dispatch_shard_request(
                    request: httpx.Request,
                ) -> httpx.Response:
                    base_url = str(request.url.copy_with(path="", query=None)).rstrip(
                        "/"
                    )

                    calls.append(base_url)

                    if base_url in unavailable_replica_urls:
                        raise httpx.ConnectError(
                            "Simulated replica unavailability",
                            request=request,
                        )

                    if base_url == unavailable_base_url:
                        raise httpx.ConnectError(
                            "Simulated Shard unavailability",
                            request=request,
                        )

                    if base_url not in live_replica_urls:
                        raise httpx.ConnectError(
                            "Unknown Shard",
                            request=request,
                        )

                    response = shard_client.request(
                        request.method,
                        request.url.path,
                        content=request.content,
                        headers={
                            "content-type": request.headers.get(
                                "content-type",
                                "application/json",
                            )
                        },
                    )

                    return httpx.Response(
                        status_code=response.status_code,
                        headers=response.headers,
                        content=response.content,
                        request=request,
                    )

                transport = httpx.MockTransport(dispatch_shard_request)

                router = ShardRouter(shard_registry)

                record_service.backend = RoutingRecordBackend(
                    router=router,
                    client=ShardHttpClient(
                        transport=transport,
                    ),
                )

                yield {
                    "coordinator": coordinator_client,
                    "router": router,
                    "calls": calls,
                    "live_base_url": live_base_url,
                    "live_replica_urls": live_replica_urls,
                    "unavailable_replica_urls": unavailable_replica_urls,
                    "unavailable_base_url": unavailable_base_url,
                }

    finally:
        record_service.backend = original_backend
        shard_registry.clear()
        table_registry.clear()


def register_users_table(client):
    response = client.post(
        "/v1/tables",
        json={
            "name": "Users",
            "primaryKey": "partitionKey",
        },
    )

    assert response.status_code == 201


def find_key_for_shard(router, shard_id):
    for index in range(10000):
        partition_key = f"record-{index}"

        registration = router.resolve(
            "Users",
            partition_key,
        )

        if registration.shard_id == shard_id:
            return partition_key

    raise AssertionError(f"Could not find a key assigned to {shard_id}")


def test_registration_routing_and_read_after_write(
    distributed_environment,
):
    client = distributed_environment["coordinator"]
    router = distributed_environment["router"]
    calls = distributed_environment["calls"]
    live_replica_urls = distributed_environment["live_replica_urls"]

    # The live Shard must have registered during startup.
    assert shard_registry.get("shard-1") is not None
    assert shard_registry.get("shard-2") is not None

    register_users_table(client)

    # Find a key assigned to the available Shard.
    partition_key = find_key_for_shard(
        router,
        "shard-1",
    )

    record_url = f"/v1/tables/Users/records/{partition_key}"

    # CREATE
    create_response = client.post(
        record_url,
        json={
            "value": {
                "name": "Alice",
            }
        },
    )

    assert create_response.status_code == 201

    # READ immediately after CREATE.
    read_response = client.get(record_url)

    assert read_response.status_code == 200
    assert read_response.json()["value"] == {
        "name": "Alice",
    }

    # EXISTS
    exists_response = client.get(f"{record_url}/exists")

    assert exists_response.status_code == 200
    assert exists_response.json()["exists"] is True

    # All operations must reach the same responsible Shard.
    assert len(calls) == 7
    assert set(calls) == set(live_replica_urls)


def test_unavailable_follower_fails_public_quorum_read(distributed_environment):
    client = distributed_environment["coordinator"]
    router = distributed_environment["router"]
    calls = distributed_environment["calls"]
    replica_urls = distributed_environment["live_replica_urls"]
    unavailable_urls = distributed_environment["unavailable_replica_urls"]

    register_users_table(client)
    partition_key = find_key_for_shard(router, "shard-1")
    record_url = f"/v1/tables/Users/records/{partition_key}"
    create_response = client.post(
        record_url,
        json={"value": {"name": "Alice"}},
    )
    assert create_response.status_code == 201

    unavailable_urls.add(replica_urls[-1])
    calls.clear()
    response = client.get(record_url)

    assert response.status_code == 503
    assert set(calls) == set(replica_urls)


def test_public_read_returns_not_found_for_newest_tombstone(
    distributed_environment,
):
    client = distributed_environment["coordinator"]
    router = distributed_environment["router"]

    register_users_table(client)
    partition_key = find_key_for_shard(router, "shard-1")
    record_url = f"/v1/tables/Users/records/{partition_key}"

    created = client.post(
        record_url,
        json={"value": {"name": "Alice"}},
    )
    assert created.status_code == 201

    deleted = client.delete(record_url)
    assert deleted.status_code == 204

    read_response = client.get(record_url)
    exists_response = client.get(f"{record_url}/exists")

    assert read_response.status_code == 404
    assert exists_response.status_code == 200
    assert exists_response.json()["exists"] is False


def test_unavailable_shard_returns_503_without_fallback(
    distributed_environment,
):
    client = distributed_environment["coordinator"]
    router = distributed_environment["router"]
    calls = distributed_environment["calls"]
    unavailable_base_url = distributed_environment["unavailable_base_url"]

    register_users_table(client)

    # Find a key assigned to the unavailable Shard.
    partition_key = find_key_for_shard(
        router,
        "shard-2",
    )

    calls.clear()

    response = client.post(
        f"/v1/tables/Users/records/{partition_key}",
        json={
            "value": {
                "name": "Bob",
            }
        },
    )

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")

    assert calls == [unavailable_base_url]
