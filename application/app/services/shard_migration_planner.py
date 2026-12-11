from collections.abc import Iterable
from dataclasses import dataclass

from app.services.consistent_hash import ConsistentHashRing


@dataclass(frozen=True)
class KeyOwnershipChange:
    """Describe a key that must move between logical shard groups."""

    table_name: str
    partition_key: str
    source_shard_id: str
    destination_shard_id: str


def find_moved_keys(
    keys: Iterable[tuple[str, str]],
    source_ring: ConsistentHashRing,
    target_ring: ConsistentHashRing,
) -> tuple[KeyOwnershipChange, ...]:
    """Find keys whose owners differ between two ring topologies.

    The input contains (table_name, partition_key) pairs.
    Duplicate keys are ignored and the result is deterministic.
    """

    unique_keys = sorted(set(keys))

    changes: list[KeyOwnershipChange] = []

    for table_name, partition_key in unique_keys:
        source_shard_id = source_ring.get_shard(
            table_name,
            partition_key,
        )
        destination_shard_id = target_ring.get_shard(
            table_name,
            partition_key,
        )

        if source_shard_id == destination_shard_id:
            continue

        changes.append(
            KeyOwnershipChange(
                table_name=table_name,
                partition_key=partition_key,
                source_shard_id=source_shard_id,
                destination_shard_id=destination_shard_id,
            )
        )

    return tuple(changes)
