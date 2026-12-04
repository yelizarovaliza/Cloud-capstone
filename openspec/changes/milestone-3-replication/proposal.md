# Milestone 3: Adding Durability with Replication

## Why

Milestone 2 introduced a distributed key-value store with a coordinator, logical shards, consistent hashing, and SQLite-based storage.

However, each logical shard currently depends on a single storage node. If that node becomes unavailable, its records cannot be served. The system also lacks replica synchronization, replicated write durability, and quorum-based reads.

Milestone 3 introduces replication to improve data durability and read availability while preserving the existing logical shard architecture.

## What Changes

- Introduce a replica set for each logical shard, consisting of one Leader and two Followers.
- Extend shard registration to identify individual replicas and their roles.
- Keep consistent hashing responsible for routing partition keys to logical shard groups rather than individual replica processes.
- Route writes through the Leader.
- Persist write events in an append-only SQLite replication log.
- Synchronize Followers asynchronously using ordered log events and persistent offsets.
- Support follower recovery by resuming replication from the last applied offset.
- Implement quorum reads using N=3, W=1, and R=3.
- Return the newest available record version from the queried replicas.
- Preserve delete operations through versioned tombstones.
- Add automated tests for replication, recovery, quorum reads, and replica failures.
- Extend YCSB benchmarking to compare Milestone 3 with the Milestone 2 baseline.

## Design Decisions

- Replication model: leader-based replication.
- Replication factor: N=3 replicas per logical shard.
- Write quorum: W=1.
- Read quorum: R=3.
- Replication transport: internal HTTP endpoints.
- Replication log: append-only SQLite table maintained by the Leader.
- Synchronization: Followers pull ordered events from the Leader.
- Versioning: monotonically increasing log offsets and versioned record states.
- Automatic Leader election is out of scope for this milestone.

## Scope

This milestone focuses on local implementation and testing. AWS deployment is not required.

Optional Merkle-tree-based divergence detection is excluded from the mandatory implementation scope.

## Impact

The existing Coordinator, ShardRegistry, ShardRouter, shard storage, and record request flow will be extended.

The existing Milestone 2 API behavior and create-only record semantics must remain compatible unless explicitly changed by the replication requirements.
