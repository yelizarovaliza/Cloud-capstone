import asyncio
from uuid import uuid4

import httpx
import pytest

from app.schemas.replication_event import ReplicationEvent
from app.services.follower_synchronizer import FollowerSynchronizer
from app.storage.sqlite_record_store import SQLiteRecordStore


def make_event(offset: int, operation: str, partition_key: str) -> ReplicationEvent:
    return ReplicationEvent(
        shardId="shard-1",
        eventId=uuid4(),
        offset=offset,
        tableName="Users",
        partitionKey=partition_key,
        operation=operation,
        version=offset,
        value={"name": partition_key} if operation == "CREATE" else None,
    )


def setup_store(tmp_path):
    store = SQLiteRecordStore(
        tmp_path / "follower.sqlite3",
        shard_id="shard-1",
    )
    store.initialize()
    return store


def test_synchronize_once_applies_events_in_order(tmp_path):
    store = setup_store(tmp_path)
    events = [
        make_event(1, "CREATE", "user-1"),
        make_event(2, "DELETE", "user-1"),
    ]

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "coordinator":
            return httpx.Response(
                200,
                json=[
                    {
                        "shardId": "shard-1",
                        "replicaId": "replica-leader",
                        "role": "leader",
                        "baseUrl": "http://leader:8001",
                    }
                ],
                request=request,
            )

        if request.url.path == "/v1/internal/replication/status":
            return httpx.Response(
                200,
                json={
                    "shardId": "shard-1",
                    "lastOffset": 2,
                },
                request=request,
            )

        after_offset = int(request.url.params["afterOffset"])
        return httpx.Response(
            200,
            json=[
                event.model_dump(mode="json", by_alias=True)
                for event in events
                if event.offset > after_offset
            ],
            request=request,
        )

    synchronizer = FollowerSynchronizer(
        coordinator_url="http://coordinator:8000",
        shard_id="shard-1",
        record_store=store,
        transport=httpx.MockTransport(handle),
    )

    assert synchronizer.is_ready is False
    applied = asyncio.run(synchronizer.synchronize_once())

    assert applied == 2
    assert synchronizer.is_ready is True
    assert synchronizer.last_leader_offset == 2
    assert synchronizer.last_follower_offset == 2
    assert store.get_last_applied_offset() == 2
    assert store.read("Users", "user-1") is None
    assert store.read_versioned("Users", "user-1").version == 2
    assert store.read_versioned("Users", "user-1").deleted is True
    assert store.read_versioned("Users", "user-1").value is None


def test_synchronizer_resumes_from_persisted_offset(tmp_path):
    database_path = tmp_path / "follower.sqlite3"
    first_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    first_store.initialize()
    first_store.apply_replication_event(make_event(1, "CREATE", "user-1"))

    restarted_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    restarted_store.initialize()
    requested_offsets = []
    second_event = make_event(2, "CREATE", "user-2")

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "coordinator":
            return httpx.Response(
                200,
                json=[
                    {
                        "shardId": "shard-1",
                        "replicaId": "replica-leader",
                        "role": "leader",
                        "baseUrl": "http://leader:8001",
                    }
                ],
                request=request,
            )

        if request.url.path == "/v1/internal/replication/status":
            return httpx.Response(
                200,
                json={
                    "shardId": "shard-1",
                    "lastOffset": second_event.offset,
                },
                request=request,
            )

        after_offset = int(request.url.params["afterOffset"])
        requested_offsets.append(after_offset)
        return httpx.Response(
            200,
            json=[second_event.model_dump(mode="json", by_alias=True)],
            request=request,
        )

    synchronizer = FollowerSynchronizer(
        coordinator_url="http://coordinator:8000",
        shard_id="shard-1",
        record_store=restarted_store,
        transport=httpx.MockTransport(handle),
    )

    assert asyncio.run(synchronizer.synchronize_once()) == 1

    assert requested_offsets == [1]
    assert restarted_store.get_last_applied_offset() == 2
    assert restarted_store.read("Users", "user-2").value == {"name": "user-2"}


@pytest.mark.parametrize("failure", ["request", "status"])
def test_synchronizer_becomes_unready_after_temporary_failure(
    tmp_path,
    monkeypatch,
    failure,
):
    store = setup_store(tmp_path)

    def handle(request: httpx.Request) -> httpx.Response:
        if failure == "request":
            raise httpx.ConnectError("Coordinator unavailable", request=request)
        return httpx.Response(503, request=request)

    synchronizer = FollowerSynchronizer(
        coordinator_url="http://coordinator:8000",
        shard_id="shard-1",
        record_store=store,
        transport=httpx.MockTransport(handle),
    )
    synchronizer.is_ready = True

    async def stop_after_failure(_delay):
        assert synchronizer.is_ready is False
        raise asyncio.CancelledError

    monkeypatch.setattr(
        "app.services.follower_synchronizer.asyncio.sleep",
        stop_after_failure,
    )

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(synchronizer.run_forever())

    assert synchronizer.is_ready is False


@pytest.mark.parametrize("failure_status", [408, 429, 503])
def test_synchronizer_retries_after_leader_unavailability(
    tmp_path,
    failure_status,
):
    store = setup_store(tmp_path)
    store.apply_replication_event(make_event(1, "CREATE", "user-1"))
    second_event = make_event(2, "CREATE", "user-2")
    leader_requests = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal leader_requests

        if request.url.host == "coordinator":
            return httpx.Response(
                200,
                json=[
                    {
                        "shardId": "shard-1",
                        "replicaId": "replica-leader",
                        "role": "leader",
                        "baseUrl": "http://leader:8001",
                    }
                ],
                request=request,
            )

        leader_requests += 1
        if leader_requests == 1:
            return httpx.Response(failure_status, request=request)

        if request.url.path == "/v1/internal/replication/status":
            return httpx.Response(
                200,
                json={
                    "shardId": "shard-1",
                    "lastOffset": second_event.offset,
                },
                request=request,
            )

        return httpx.Response(
            200,
            json=[second_event.model_dump(mode="json", by_alias=True)],
            request=request,
        )

    synchronizer = FollowerSynchronizer(
        coordinator_url="http://coordinator:8000",
        shard_id="shard-1",
        record_store=store,
        poll_interval=0.01,
        transport=httpx.MockTransport(handle),
    )

    async def wait_for_catch_up():
        task = asyncio.create_task(synchronizer.run_forever())
        try:

            async def wait_until_applied():
                while store.get_last_applied_offset() < 2:
                    await asyncio.sleep(0.005)

            await asyncio.wait_for(wait_until_applied(), timeout=1.0)
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    asyncio.run(wait_for_catch_up())

    assert leader_requests >= 2
    assert store.get_last_applied_offset() == 2
    assert store.read("Users", "user-1").value == {"name": "user-1"}
    assert store.read("Users", "user-2").value == {"name": "user-2"}
