import pytest

from app.schemas.shard import ShardRegistration
from app.services.shard_registry import (
    DuplicateLeaderError,
    DuplicateReplicaIdError,
    DuplicateShardAddressError,
    IncompleteShardGroupError,
    InvalidShardLifecycleTransitionError,
    ReplicaGroupFullError,
    ReplicaRoleConflictError,
    ShardGroupLifecycle,
    ShardRegistry,
)


@pytest.fixture
def registry():
    return ShardRegistry()


def make_registration(
    shard_id: str,
    replica_id: str,
    role: str,
    base_url: str,
) -> ShardRegistration:
    return ShardRegistration(
        shardId=shard_id,
        replicaId=replica_id,
        role=role,
        baseUrl=base_url,
    )


def test_register_new_leader(registry):
    registration = make_registration(
        "shard-1",
        "replica-1",
        "leader",
        "http://127.0.0.1:8001",
    )

    created, stored = registry.register(registration)

    assert created is True
    assert stored.replica_id == "replica-1"
    assert registry.get("shard-1").role == "leader"


def test_register_three_replicas_in_one_group(registry):
    registrations = [
        ("replica-1", "leader", "8001"),
        ("replica-2", "follower", "8002"),
        ("replica-3", "follower", "8003"),
    ]

    for replica_id, role, port in registrations:
        created, _ = registry.register(
            make_registration(
                "shard-1",
                replica_id,
                role,
                f"http://127.0.0.1:{port}",
            )
        )
        assert created is True

    replicas = registry.get_replicas("shard-1")

    assert len(replicas) == 3
    assert {replica.replica_id for replica in replicas} == {
        "replica-1",
        "replica-2",
        "replica-3",
    }


def test_replica_group_rejects_more_than_replication_factor(registry):
    for replica_id, role, port in [
        ("replica-1", "leader", 8001),
        ("replica-2", "follower", 8002),
        ("replica-3", "follower", 8003),
    ]:
        registry.register(
            make_registration(
                "shard-1",
                replica_id,
                role,
                f"http://127.0.0.1:{port}",
            )
        )

    with pytest.raises(ReplicaGroupFullError):
        registry.register(
            make_registration(
                "shard-1",
                "replica-4",
                "follower",
                "http://127.0.0.1:8004",
            )
        )


def test_get_returns_leader(registry):
    registry.register(
        make_registration("shard-1", "replica-1", "leader", "http://127.0.0.1:8001")
    )
    registry.register(
        make_registration("shard-1", "replica-2", "follower", "http://127.0.0.1:8002")
    )

    assert registry.get("shard-1").replica_id == "replica-1"


def test_get_all_returns_one_leader_per_group(registry):
    for shard_id, port in [("shard-1", 8001), ("shard-2", 8004)]:
        registry.register(
            make_registration(
                shard_id,
                f"{shard_id}-leader",
                "leader",
                f"http://127.0.0.1:{port}",
            )
        )
        registry.register(
            make_registration(
                shard_id,
                f"{shard_id}-follower",
                "follower",
                f"http://127.0.0.1:{port + 1}",
            )
        )

    leaders = registry.get_all()

    assert len(leaders) == 2
    assert all(replica.role == "leader" for replica in leaders)


def test_second_leader_is_rejected(registry):
    registry.register(
        make_registration("shard-1", "replica-1", "leader", "http://127.0.0.1:8001")
    )

    with pytest.raises(DuplicateLeaderError):
        registry.register(
            make_registration("shard-1", "replica-2", "leader", "http://127.0.0.1:8002")
        )


def test_same_address_cannot_be_used_by_different_replicas(registry):
    registry.register(
        make_registration("shard-1", "replica-1", "leader", "http://127.0.0.1:8001")
    )

    with pytest.raises(DuplicateShardAddressError):
        registry.register(
            make_registration(
                "shard-1", "replica-2", "follower", "http://127.0.0.1:8001"
            )
        )


def test_replica_id_cannot_be_reused_in_another_group(registry):
    registry.register(
        make_registration("shard-1", "replica-1", "leader", "http://127.0.0.1:8001")
    )

    with pytest.raises(DuplicateReplicaIdError):
        registry.register(
            make_registration("shard-2", "replica-1", "leader", "http://127.0.0.1:8002")
        )


def test_repeated_registration_refreshes_replica(registry):
    first = make_registration("shard-1", "replica-1", "leader", "http://127.0.0.1:8001")
    updated = make_registration(
        "shard-1", "replica-1", "leader", "http://127.0.0.1:8011"
    )

    created_first, _ = registry.register(first)
    created_second, stored = registry.register(updated)

    assert created_first is True
    assert created_second is False
    assert str(stored.base_url).rstrip("/") == "http://127.0.0.1:8011"
    assert len(registry.get_replicas("shard-1")) == 1


def test_get_unknown_shard_returns_none(registry):
    assert registry.get("unknown") is None
    assert registry.get_replicas("unknown") == []


def test_clear_removes_all_replicas(registry):
    registry.register(
        make_registration("shard-1", "replica-1", "leader", "http://127.0.0.1:8001")
    )
    registry.register(
        make_registration("shard-1", "replica-2", "follower", "http://127.0.0.1:8002")
    )


def test_leader_cannot_change_to_follower(registry):
    registry.register(
        make_registration(
            "shard-1",
            "replica-1",
            "leader",
            "http://127.0.0.1:8001",
        )
    )

    with pytest.raises(ReplicaRoleConflictError):
        registry.register(
            make_registration(
                "shard-1",
                "replica-1",
                "follower",
                "http://127.0.0.1:8001",
            )
        )


def test_follower_cannot_become_second_leader(registry):
    registry.register(
        make_registration(
            "shard-1",
            "replica-1",
            "leader",
            "http://127.0.0.1:8001",
        )
    )
    registry.register(
        make_registration(
            "shard-1",
            "replica-2",
            "follower",
            "http://127.0.0.1:8002",
        )
    )

    with pytest.raises(ReplicaRoleConflictError):
        registry.register(
            make_registration(
                "shard-1",
                "replica-2",
                "leader",
                "http://127.0.0.1:8002",
            )
        )

    registry.clear()

    assert registry.get_all() == []
    assert registry.get_replicas("shard-1") == []


def test_lifecycle_activation_requires_complete_replica_group(tmp_path):
    registry = ShardRegistry(tmp_path / "registry.sqlite3")
    registry.register(
        make_registration(
            "shard-1",
            "replica-1",
            "leader",
            "http://127.0.0.1:8001",
        )
    )

    with pytest.raises(IncompleteShardGroupError):
        registry.set_lifecycle_state("shard-1", ShardGroupLifecycle.ACTIVE)

    assert registry.get_lifecycle_state("shard-1") == (
        ShardGroupLifecycle.INITIALIZING
    )
    registry.close()


def test_membership_and_lifecycle_survive_registry_restart(tmp_path):
    database_path = tmp_path / "registry.sqlite3"
    registry = ShardRegistry(database_path)
    assert registry.create_group("shard-1") is True
    assert registry.get_lifecycle_state("shard-1") == (
        ShardGroupLifecycle.PROVISIONING
    )

    for replica_id, role, port in [
        ("replica-1", "leader", 8001),
        ("replica-2", "follower", 8002),
        ("replica-3", "follower", 8003),
    ]:
        registry.register(
            make_registration(
                "shard-1",
                replica_id,
                role,
                f"http://127.0.0.1:{port}",
            )
        )

    assert registry.get_lifecycle_state("shard-1") == (
        ShardGroupLifecycle.INITIALIZING
    )
    registry.set_lifecycle_state("shard-1", ShardGroupLifecycle.ACTIVE)
    registry.set_target_topology(("shard-1",))
    registry.commit_target_topology()
    registry.close()

    restored = ShardRegistry(database_path)

    assert restored.get_lifecycle_state("shard-1") == (
        ShardGroupLifecycle.ACTIVE
    )
    assert restored.get("shard-1").replica_id == "replica-1"
    assert {
        replica.replica_id for replica in restored.get_replicas("shard-1")
    } == {"replica-1", "replica-2", "replica-3"}
    assert len(restored.get_all()) == 1
    assert restored.get_topology("committed") == ("shard-1",)
    restored.close()


def test_invalid_lifecycle_transition_is_rejected(registry):
    registry.register(
        make_registration(
            "shard-1",
            "replica-1",
            "leader",
            "http://127.0.0.1:8001",
        )
    )
    registry.set_lifecycle_state("shard-1", ShardGroupLifecycle.UNAVAILABLE)

    with pytest.raises(InvalidShardLifecycleTransitionError):
        registry.set_lifecycle_state("shard-1", ShardGroupLifecycle.ACTIVE)
