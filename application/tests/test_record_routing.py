import pytest

from app.schemas.record_response import Record, ReplicaRecordState
from app.schemas.record_version import RecordVersion
from app.schemas.shard import ShardRegistration
from app.services.routing_record_backend import RoutingRecordBackend
from app.services.shard_registry import ShardRegistry
from app.services.shard_router import NoRegisteredShardsError, ShardRouter


class FakeShardClient:
    def __init__(self):
        self.calls = []
        self.states = {}
        self.unavailable_urls = set()
        self.read_barrier = None

    def create(self, base_url, table_name, partition_key, value):
        self.calls.append(("create", base_url, table_name, partition_key))
        return Record(
            tableName=table_name,
            partitionKey=partition_key,
            value=value,
        )

    def read_versioned(self, base_url, table_name, partition_key):
        self.calls.append(("read", base_url, table_name, partition_key))
        if self.read_barrier is not None:
            self.read_barrier.wait(timeout=2)
        if base_url in self.unavailable_urls:
            from app.services.record_errors import ShardUnavailableError

            raise ShardUnavailableError("Replica unavailable")
        return self.states.get(
            base_url,
            ReplicaRecordState(
                tableName=table_name,
                partitionKey=partition_key,
                version=1,
                deleted=False,
                value={"name": "test"},
            ),
        )

    def exists(self, base_url, table_name, partition_key):
        self.calls.append(("exists", base_url, table_name, partition_key))
        return True

    def delete(self, base_url, table_name, partition_key):
        self.calls.append(("delete", base_url, table_name, partition_key))
        return True


@pytest.fixture
def routing_setup():
    registry = ShardRegistry()

    for shard_id, leader_port in (("shard-1", 8001), ("shard-2", 8101)):
        registry.register(
            ShardRegistration(
                shardId=shard_id,
                replicaId=f"{shard_id}-leader",
                role="leader",
                baseUrl=f"http://127.0.0.1:{leader_port}",
            )
        )
        registry.register(
            ShardRegistration(
                shardId=shard_id,
                replicaId=f"{shard_id}-follower-2",
                role="follower",
                baseUrl=f"http://127.0.0.1:{leader_port + 1}",
            )
        )
        registry.register(
            ShardRegistration(
                shardId=shard_id,
                replicaId=f"{shard_id}-follower-3",
                role="follower",
                baseUrl=f"http://127.0.0.1:{leader_port + 2}",
            )
        )
        registry.activate_group(shard_id, registry.get_replicas(shard_id))

    registry.set_target_topology(("shard-1", "shard-2"))
    registry.commit_target_topology()

    router = ShardRouter(registry)
    client = FakeShardClient()

    backend = RoutingRecordBackend(
        router=router,
        client=client,
    )

    return registry, router, client, backend


def test_all_operations_use_the_same_shard(routing_setup):
    registry, router, client, backend = routing_setup

    table_name = "Users"
    partition_key = "user-123"

    expected_registration = router.resolve(
        table_name,
        partition_key,
    )
    expected_url = str(expected_registration.base_url).rstrip("/")
    register_two_followers(registry, expected_registration.shard_id)

    created = backend.create(
        table_name,
        partition_key,
        {"name": "test"},
    )
    read = backend.read(table_name, partition_key)
    exists = backend.exists(table_name, partition_key)
    deleted = backend.delete(table_name, partition_key)

    assert created.partition_key == partition_key
    assert read is not None
    assert exists is True
    assert deleted is True

    assert len(client.calls) == 8

    assert client.calls[0][1] == expected_url
    assert client.calls[-1][1] == expected_url
    read_urls = {call[1] for call in client.calls[1:4]}
    exists_urls = {call[1] for call in client.calls[4:7]}
    assert len(read_urls) == 3
    assert read_urls == exists_urls

    assert [call[0] for call in client.calls] == [
        "create",
        "read",
        "read",
        "read",
        "read",
        "read",
        "read",
        "delete",
    ]


def test_same_partition_key_in_different_tables_is_qualified(
    routing_setup,
):
    _, router, _, _ = routing_setup

    users_owner = router.resolve(
        "Users",
        "record-1",
    )
    orders_owner = router.resolve(
        "Orders",
        "record-1",
    )

    assert users_owner.shard_id in ("shard-1", "shard-2")
    assert orders_owner.shard_id in ("shard-1", "shard-2")


def test_new_registration_updates_ring_membership(
    routing_setup,
):
    registry, router, _, _ = routing_setup

    router.resolve("Users", "user-123")

    assert router.ring.shard_count == 2

    for replica_id, role, port in [
        ("replica-3", "leader", 8201),
        ("replica-3-follower-2", "follower", 8202),
        ("replica-3-follower-3", "follower", 8203),
    ]:
        registry.register(
            ShardRegistration(
                shardId="shard-3",
                replicaId=replica_id,
                role=role,
                baseUrl=f"http://127.0.0.1:{port}",
            )
        )
    registry.activate_group("shard-3", registry.get_replicas("shard-3"))
    registry.set_target_topology(
        (*registry.get_topology("committed"), "shard-3")
    )

    router.resolve("Users", "user-123")

    assert registry.get_topology("target") == ("shard-1", "shard-2", "shard-3")
    assert registry.get_topology("committed") == ("shard-1", "shard-2")
    assert router.ring.shard_count == 2

    registry.commit_target_topology()
    router.resolve("Users", "user-123")

    assert router.ring.shard_count == 3
    assert router.ring.ring_size == 3 * 128


def test_router_excludes_committed_groups_that_are_not_active(routing_setup):
    registry, router, _, _ = routing_setup
    router.resolve("Users", "seed")
    registry.set_lifecycle_state("shard-2", "DRAINING")

    key_for_draining_group = next(
        f"user-{index}"
        for index in range(10000)
        if router.ring.get_shard("Users", f"user-{index}") == "shard-2"
    )
    with pytest.raises(NoRegisteredShardsError):
        router.resolve("Users", key_for_draining_group)

    key_for_active_group = next(
        f"user-{index}"
        for index in range(10000)
        if router.ring.get_shard("Users", f"user-{index}") == "shard-1"
    )
    assert router.resolve("Users", key_for_active_group).shard_id == "shard-1"
    assert router.ring.shards == ("shard-1", "shard-2")


def test_repeated_registration_does_not_duplicate_ring_nodes(
    routing_setup,
):
    registry, router, _, _ = routing_setup

    router.resolve("Users", "user-123")

    assert router.ring.ring_size == 2 * 128

    registry.register(
        ShardRegistration(
            shardId="shard-1",
            replicaId="shard-1-leader",
            role="leader",
            baseUrl="http://127.0.0.1:8011",
        )
    )

    registration = router.resolve("Users", "user-123")

    assert router.ring.shard_count == 2
    assert router.ring.ring_size == 2 * 128

    if registration.shard_id == "shard-1":
        assert str(registration.base_url).rstrip("/") == ("http://127.0.0.1:8011")


def test_follower_replicas_do_not_change_hash_ring_membership(
    routing_setup,
):
    registry, router, _, _ = routing_setup

    router.resolve("Users", "user-123")

    assert router.ring.shard_count == 2
    assert router.ring.ring_size == 2 * 128

    registry.register(
        ShardRegistration(
            shardId="shard-1",
            replicaId="shard-1-follower-2",
            role="follower",
            baseUrl="http://127.0.0.1:8011",
        )
    )
    registry.register(
        ShardRegistration(
            shardId="shard-1",
            replicaId="shard-1-follower-3",
            role="follower",
            baseUrl="http://127.0.0.1:8012",
        )
    )

    router.resolve("Users", "user-123")

    assert router.ring.shard_count == 2
    assert router.ring.ring_size == 2 * 128


def test_record_writes_are_routed_to_group_leader(routing_setup):
    registry, _, client, backend = routing_setup

    leader_url = str(registry.get("shard-1").base_url).rstrip("/")
    backend.create("Users", "user-123", {"name": "Alice"})
    backend.delete("Users", "user-123")

    assert [call[0] for call in client.calls] == ["create", "delete"]
    assert all(call[1] == leader_url for call in client.calls)


def test_empty_registry_has_no_responsible_shard():
    from app.services.record_errors import ShardUnavailableError

    registry = ShardRegistry()
    backend = RoutingRecordBackend(
        router=ShardRouter(registry),
        client=FakeShardClient(),
    )

    with pytest.raises(ShardUnavailableError):
        backend.read("Users", "user-123")


def register_two_followers(registry, shard_id):
    if len(registry.get_replicas(shard_id)) == 3:
        return

    for replica_number in (2, 3):
        registry.register(
            ShardRegistration(
                shardId=shard_id,
                replicaId=f"{shard_id}-follower-{replica_number}",
                role="follower",
                baseUrl=(
                    "http://127.0.0.1:"
                    f"{8800 + replica_number + (10 if shard_id == 'shard-2' else 0)}"
                ),
            )
        )


def test_quorum_reads_all_three_replicas_in_parallel_and_selects_newest(
    routing_setup,
):
    from threading import Barrier

    registry, router, client, backend = routing_setup
    table_name = "Users"
    partition_key = "user-quorum"
    leader = router.resolve(table_name, partition_key)
    register_two_followers(registry, leader.shard_id)
    replica_urls = [
        str(replica.base_url).rstrip("/")
        for replica in registry.get_replicas(leader.shard_id)
    ]
    client.read_barrier = Barrier(3)
    client.states = {
        replica_urls[0]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=1,
            deleted=False,
            value={"name": "old"},
        ),
        replica_urls[1]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=3,
            deleted=False,
            value={"name": "new"},
        ),
        replica_urls[2]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=2,
            deleted=False,
            value={"name": "middle"},
        ),
    }

    result = backend.read(table_name, partition_key)

    assert result is not None
    assert result.value == {"name": "new"}
    assert {call[1] for call in client.calls} == set(replica_urls)


def test_newest_tombstone_wins_over_stale_replica_records(routing_setup):
    registry, router, client, backend = routing_setup
    table_name = "Users"
    partition_key = "user-deleted"
    leader = router.resolve(table_name, partition_key)
    register_two_followers(registry, leader.shard_id)
    replica_urls = [
        str(replica.base_url).rstrip("/")
        for replica in registry.get_replicas(leader.shard_id)
    ]
    client.states = {
        replica_urls[0]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=1,
            deleted=False,
            value={"name": "stale"},
        ),
        replica_urls[1]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=2,
            deleted=True,
            value=None,
        ),
        replica_urls[2]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=1,
            deleted=False,
            value={"name": "stale"},
        ),
    }

    assert backend.read(table_name, partition_key) is None


def test_quorum_read_selects_by_record_version_not_numeric_counter(
    routing_setup,
):
    registry, router, client, backend = routing_setup
    table_name = "Users"
    partition_key = "logical-version"
    leader = router.resolve(table_name, partition_key)
    register_two_followers(registry, leader.shard_id)
    replica_urls = [
        str(replica.base_url).rstrip("/")
        for replica in registry.get_replicas(leader.shard_id)
    ]

    client.states = {
        replica_urls[0]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=100,
            recordVersion=RecordVersion(
                timestamp="2026-12-10T10:00:00Z",
                writerId="leader-a",
            ),
            deleted=False,
            value={"name": "old"},
        ),
        replica_urls[1]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=1,
            recordVersion=RecordVersion(
                timestamp="2026-12-10T10:00:02Z",
                writerId="leader-a",
            ),
            deleted=False,
            value={"name": "new"},
        ),
        replica_urls[2]: ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=50,
            recordVersion=RecordVersion(
                timestamp="2026-12-10T10:00:01Z",
                writerId="leader-a",
            ),
            deleted=False,
            value={"name": "middle"},
        ),
    }

    result = backend.read(table_name, partition_key)

    assert result is not None
    assert result.value == {"name": "new"}


def test_quorum_read_fails_when_any_replica_is_unavailable(routing_setup):
    from app.services.record_errors import ShardUnavailableError

    registry, router, client, backend = routing_setup
    leader = router.resolve("Users", "user-unavailable")
    register_two_followers(registry, leader.shard_id)
    client.unavailable_urls.add(
        str(registry.get_replicas(leader.shard_id)[-1].base_url).rstrip("/")
    )

    with pytest.raises(ShardUnavailableError):
        backend.read("Users", "user-unavailable")

    assert len(client.calls) == 3


def test_quorum_read_fails_when_leader_is_unavailable(routing_setup):
    from app.services.record_errors import ShardUnavailableError

    registry, router, client, backend = routing_setup
    leader = router.resolve("Users", "user-leader-unavailable")
    register_two_followers(registry, leader.shard_id)
    client.unavailable_urls.add(str(leader.base_url).rstrip("/"))

    with pytest.raises(ShardUnavailableError):
        backend.read("Users", "user-leader-unavailable")

    assert len(client.calls) == 3


def test_quorum_read_fails_when_group_does_not_have_three_replicas(
):
    from app.services.record_errors import ShardUnavailableError

    registry = ShardRegistry()
    registry.register(
        ShardRegistration(
            shardId="shard-1",
            replicaId="replica-1",
            role="leader",
            baseUrl="http://127.0.0.1:8001",
        )
    )
    client = FakeShardClient()
    backend = RoutingRecordBackend(
        router=ShardRouter(registry),
        client=client,
    )

    with pytest.raises(ShardUnavailableError):
        backend.read("Users", "user-incomplete")

    assert client.calls == []
