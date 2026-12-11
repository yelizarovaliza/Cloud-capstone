import asyncio

import httpx
import pytest

from app.schemas.shard import ShardRegistration
from app.services.shard_lifecycle_service import (
    ShardGroupNotReadyError,
    activate_shard_group,
)
from app.services.shard_readiness_checker import (
    ReadinessResult,
    ShardReadinessChecker,
)
from app.services.shard_registry import (
    ShardGroupLifecycle,
    ShardRegistry,
    ShardReplicaSetChangedError,
)


def make_replicas():
    return [
        ShardRegistration(
            shardId="shard-1",
            replicaId=f"replica-{index}",
            role="leader" if index == 1 else "follower",
            baseUrl=f"http://127.0.0.1:{8000 + index}",
        )
        for index in range(1, 4)
    ]


def health_payload(replica):
    return {
        "status": "ok",
        "ready": True,
        "storageReady": True,
        "replicationReady": True,
        "shardId": replica.shard_id,
        "replicaId": replica.replica_id,
        "role": replica.role,
    }


def ready_transport(replicas, unready_replica_id=None):
    replicas_by_port = {
        replica.base_url.port: replica for replica in replicas
    }

    def handle(request: httpx.Request) -> httpx.Response:
        replica = replicas_by_port[request.url.port]
        payload = health_payload(replica)
        if replica.replica_id == unready_replica_id:
            payload.update(
                ready=False,
                shardId="wrong-shard",
                replicaId="wrong-replica",
                role="leader",
            )
        return httpx.Response(200, json=payload, request=request)

    return httpx.MockTransport(handle)


def create_registry():
    registry = ShardRegistry()
    for replica in make_replicas():
        registry.register(replica)
    return registry


def test_ready_replicas_activate_group():
    registry = create_registry()
    replicas = registry.get_replicas("shard-1")
    checker = ShardReadinessChecker(transport=ready_transport(replicas))

    try:
        state = asyncio.run(
            activate_shard_group(
                "shard-1",
                registry=registry,
                readiness_checker=checker,
            )
        )
        assert state == ShardGroupLifecycle.ACTIVE
    finally:
        registry.close()


def test_unready_replica_keeps_group_initializing():
    registry = create_registry()
    replicas = registry.get_replicas("shard-1")
    checker = ShardReadinessChecker(
        transport=ready_transport(replicas, unready_replica_id="replica-2")
    )

    try:
        with pytest.raises(ShardGroupNotReadyError):
            asyncio.run(
                activate_shard_group(
                    "shard-1",
                    registry=registry,
                    readiness_checker=checker,
                )
            )
        assert registry.get_lifecycle_state("shard-1") == (
            ShardGroupLifecycle.INITIALIZING
        )
    finally:
        registry.close()


@pytest.mark.parametrize("failure", ["request", "timeout", "http", "json"])
def test_failed_health_request_is_not_ready(failure):
    replicas = make_replicas()

    def handle(request: httpx.Request) -> httpx.Response:
        if failure == "request":
            raise httpx.ConnectError("unavailable", request=request)
        if failure == "timeout":
            raise httpx.TimeoutException("timed out", request=request)
        if failure == "http":
            return httpx.Response(500, request=request)
        return httpx.Response(
            200,
            content=b"not-json",
            headers={"content-type": "application/json"},
            request=request,
        )

    result = asyncio.run(
        ShardReadinessChecker(
            transport=httpx.MockTransport(handle)
        ).check_group("shard-1", replicas)
    )

    assert result.ready is False
    assert set(result.replica_errors) == {
        replica.replica_id for replica in replicas
    }


def test_activation_rejects_changed_replica_set():
    registry = create_registry()

    class ChangingChecker:
        async def check_group(self, shard_id, checked_replicas):
            registry.register(
                ShardRegistration(
                    shardId=shard_id,
                    replicaId="replica-2",
                    role="follower",
                    baseUrl="http://127.0.0.1:9002",
                )
            )
            return ReadinessResult(ready=True, replica_errors={})

    try:
        with pytest.raises(ShardReplicaSetChangedError):
            asyncio.run(
                activate_shard_group(
                    "shard-1",
                    registry=registry,
                    readiness_checker=ChangingChecker(),
                )
            )
        assert registry.get_lifecycle_state("shard-1") == (
            ShardGroupLifecycle.INITIALIZING
        )
    finally:
        registry.close()
