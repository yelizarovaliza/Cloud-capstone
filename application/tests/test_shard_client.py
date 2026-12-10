import uuid

import httpx
import pytest

from app.observability.logging import trace_id_context
from app.schemas.shard import ShardRegistration
from app.services.record_errors import ShardUnavailableError
from app.services.routing_record_backend import RoutingRecordBackend
from app.services.shard_client import ShardHttpClient
from app.services.shard_registry import ShardGroupLifecycle, ShardRegistry
from app.services.shard_router import ShardRouter


def test_server_error_raises_shard_unavailable():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            503,
            request=request,
        )
    )

    client = ShardHttpClient(transport=transport)

    with pytest.raises(ShardUnavailableError):
        client.read(
            "http://127.0.0.1:8001",
            "Users",
            "user-1",
        )


def test_unavailable_responsible_shard_has_no_fallback():
    requested_urls = []

    def handler(request):
        requested_urls.append(str(request.url))
        return httpx.Response(503, request=request)

    registry = ShardRegistry()
    registry.register(
        ShardRegistration(
            shardId="shard-1",
            replicaId="replica-1",
            role="leader",
            baseUrl="http://127.0.0.1:8001",
        )
    )
    registry.register(
        ShardRegistration(
            shardId="shard-2",
            replicaId="replica-2",
            role="leader",
            baseUrl="http://127.0.0.1:8002",
        )
    )
    registry.register(
        ShardRegistration(
            shardId="shard-1",
            replicaId="replica-1-follower-1",
            role="follower",
            baseUrl="http://127.0.0.1:8005",
        )
    )
    registry.register(
        ShardRegistration(
            shardId="shard-1",
            replicaId="replica-1-follower-2",
            role="follower",
            baseUrl="http://127.0.0.1:8006",
        )
    )
    registry.register(
        ShardRegistration(
            shardId="shard-2",
            replicaId="replica-2-follower-1",
            role="follower",
            baseUrl="http://127.0.0.1:8003",
        )
    )
    registry.register(
        ShardRegistration(
            shardId="shard-2",
            replicaId="replica-2-follower-2",
            role="follower",
            baseUrl="http://127.0.0.1:8004",
        )
    )

    for shard_id in ("shard-1", "shard-2"):
        registry.set_lifecycle_state(
            shard_id,
            ShardGroupLifecycle.ACTIVE,
        )
    registry.set_target_topology(("shard-1", "shard-2"))
    registry.commit_target_topology()

    router = ShardRouter(registry)
    registration = router.resolve("Users", "user-1")

    transport = httpx.MockTransport(handler)
    shard_client = ShardHttpClient(transport=transport)

    backend = RoutingRecordBackend(
        router=router,
        client=shard_client,
    )

    with pytest.raises(ShardUnavailableError):
        backend.read("Users", "user-1")

    assert len(requested_urls) == 3
    requested_bases = {url.split("/v1/", 1)[0] for url in requested_urls}
    assert requested_bases == {
        str(replica.base_url).rstrip("/")
        for replica in registry.get_replicas(registration.shard_id)
    }


def test_connection_error_raises_shard_unavailable():
    def handler(request):
        raise httpx.ConnectError(
            "Connection failed",
            request=request,
        )

    transport = httpx.MockTransport(handler)
    client = ShardHttpClient(transport=transport)

    with pytest.raises(ShardUnavailableError):
        client.read(
            "http://127.0.0.1:8001",
            "Users",
            "user-1",
        )


def test_invalid_versioned_response_raises_shard_unavailable():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"tableName": "Users"},
            request=request,
        )
    )
    client = ShardHttpClient(transport=transport)

    with pytest.raises(ShardUnavailableError):
        client.read_versioned(
            "http://127.0.0.1:8001",
            "Users",
            "user-1",
        )


def test_forwards_trace_id_to_shard():
    received_headers = {}

    def handler(request):
        received_headers.update(request.headers)
        return httpx.Response(
            200,
            json={
                "tableName": "Users",
                "partitionKey": "user-1",
                "value": {"name": "Alice"},
            },
            request=request,
        )

    trace_id = str(uuid.uuid4())
    token = trace_id_context.set(trace_id)

    try:
        client = ShardHttpClient(transport=httpx.MockTransport(handler))
        client.read(
            "http://127.0.0.1:8001",
            "Users",
            "user-1",
        )
    finally:
        trace_id_context.reset(token)

    assert received_headers["x-trace-id"] == trace_id
