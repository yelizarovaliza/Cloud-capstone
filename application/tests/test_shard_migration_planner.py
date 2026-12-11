import pytest

from app.services.consistent_hash import (
    ConsistentHashRing,
    EmptyHashRingError,
)
from app.services.shard_migration_planner import (
    KeyOwnershipChange,
    find_moved_keys,
)


def build_ring(shard_ids: tuple[str, ...]) -> ConsistentHashRing:
    ring = ConsistentHashRing()

    for shard_id in shard_ids:
        ring.add_shard(shard_id)

    return ring


def test_adding_shard_identifies_only_keys_that_change_owner():
    source_ring = build_ring(("shard-a", "shard-b"))
    target_ring = build_ring(("shard-a", "shard-b", "shard-c"))

    keys = [("users", f"user-{index}") for index in range(5000)]

    changes = find_moved_keys(
        keys,
        source_ring,
        target_ring,
    )

    assert changes
    assert all(isinstance(change, KeyOwnershipChange) for change in changes)
    assert all(change.source_shard_id in {"shard-a", "shard-b"} for change in changes)
    assert all(change.destination_shard_id == "shard-c" for change in changes)


def test_removing_shard_identifies_keys_owned_by_removed_shard():
    source_ring = build_ring(("shard-a", "shard-b", "shard-c"))
    target_ring = build_ring(("shard-a", "shard-c"))

    keys = [("users", f"user-{index}") for index in range(5000)]

    changes = find_moved_keys(
        keys,
        source_ring,
        target_ring,
    )

    assert changes
    assert all(change.source_shard_id == "shard-b" for change in changes)
    assert all(
        change.destination_shard_id in {"shard-a", "shard-c"} for change in changes
    )


def test_unchanged_topology_produces_no_migrations():
    source_ring = build_ring(("shard-a", "shard-b"))
    target_ring = build_ring(("shard-a", "shard-b"))

    changes = find_moved_keys(
        [
            ("users", "user-1"),
            ("users", "user-2"),
            ("orders", "order-1"),
        ],
        source_ring,
        target_ring,
    )

    assert changes == ()


def test_duplicate_keys_are_processed_once():
    source_ring = build_ring(("shard-a", "shard-b"))
    target_ring = build_ring(("shard-a", "shard-b", "shard-c"))

    keys = [
        ("users", "user-1"),
        ("users", "user-1"),
        ("users", "user-2"),
        ("users", "user-2"),
    ]

    changes = find_moved_keys(
        keys,
        source_ring,
        target_ring,
    )

    changed_keys = [(change.table_name, change.partition_key) for change in changes]

    assert len(changed_keys) == len(set(changed_keys))


def test_result_is_deterministic():
    source_ring = build_ring(("shard-a", "shard-b"))
    target_ring = build_ring(("shard-a", "shard-b", "shard-c"))

    keys = [("users", f"user-{index}") for index in range(1000)]

    first = find_moved_keys(
        keys,
        source_ring,
        target_ring,
    )
    second = find_moved_keys(
        reversed(keys),
        source_ring,
        target_ring,
    )

    assert first == second


def test_table_name_is_part_of_the_routing_key():
    source_ring = build_ring(("shard-a", "shard-b"))
    target_ring = build_ring(("shard-a", "shard-b", "shard-c"))

    changes = find_moved_keys(
        [
            ("users", "same-key"),
            ("orders", "same-key"),
        ],
        source_ring,
        target_ring,
    )

    assert all(change.table_name in {"users", "orders"} for change in changes)


def test_empty_source_ring_raises_error():
    source_ring = ConsistentHashRing()
    target_ring = build_ring(("shard-a",))

    with pytest.raises(EmptyHashRingError):
        find_moved_keys(
            [("users", "user-1")],
            source_ring,
            target_ring,
        )


def test_empty_target_ring_raises_error():
    source_ring = build_ring(("shard-a",))
    target_ring = ConsistentHashRing()

    with pytest.raises(EmptyHashRingError):
        find_moved_keys(
            [("users", "user-1")],
            source_ring,
            target_ring,
        )


def test_empty_key_collection_returns_empty_result():
    source_ring = build_ring(("shard-a",))
    target_ring = build_ring(("shard-a", "shard-b"))

    assert (
        find_moved_keys(
            [],
            source_ring,
            target_ring,
        )
        == ()
    )
