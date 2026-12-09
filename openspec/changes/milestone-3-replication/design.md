# Design: Milestone 3 Replication

## 1. Overview

Milestone 3 extends the existing distributed key-value store with replication.

The system retains its Coordinator and consistent-hashing architecture. Each logical shard becomes a replica group containing three physical shard processes:

- One Leader.
- Two Followers.

The consistent hash ring continues to distribute partition keys across logical shard groups. Replication happens inside each group.

## 2. Replica Group Architecture

Each logical shard has three replicas identified by:

- `shardId`: identifies the logical shard group.
- `replicaId`: uniquely identifies a physical replica.
- `role`: identifies the replica as `LEADER` or `FOLLOWER`.
- `baseUrl`: provides the replica's internal HTTP address.

Each group must have exactly one registered Leader. Replica IDs and addresses must be unique within the registry.

The Leader is responsible for accepting writes and maintaining the authoritative replication log.

Followers maintain local copies of the Leader's records.

## 3. Replication Configuration

The initial configuration is:

| Parameter | Value | Meaning                                            |
| --------- | ----: | -------------------------------------------------- |
| N         |     3 | Total replicas per logical shard                   |
| W         |     1 | Number of replicas required to acknowledge a write |
| R         |     3 | Number of replicas queried by a read               |

The quorum condition is:

`R + W > N`

For this configuration:

`3 + 1 > 3`

The Coordinator queries all three replicas during a read and selects the newest version.

The Leader acknowledges a write after its local durable transaction commits. Followers replicate asynchronously.

This configuration follows the assignment's single-Leader recommendation. It does not guarantee that an acknowledged write survives permanent Leader loss before replication reaches a Follower.

## 4. Write Flow

1. A client sends a write request to the Coordinator.
2. The Coordinator uses consistent hashing to identify the logical shard group.
3. The Coordinator resolves the group's Leader.
4. The Leader validates the operation.
5. The Leader writes the record state and a corresponding event to SQLite in one transaction.
6. The Leader commits the transaction.
7. The Leader acknowledges the write to the Coordinator.
8. The Coordinator returns the response to the client.
9. Followers asynchronously retrieve and apply the event.

The Leader assigns monotonically increasing offsets to events within its logical shard group.

## 5. Replication Log

Each Leader maintains an append-only SQLite event log.

An event contains:

- Logical shard ID.
- Event ID.
- Log offset.
- Table name.
- Partition key.
- Operation type.
- Record value, when applicable.
- Record version.

Supported operations include record creation and deletion.

Log entries are never updated or deleted during this milestone.

The log is the source used by Followers to synchronize their local state.

## 6. Follower Synchronization

Followers use pull-based HTTP synchronization.

Each Follower stores its last successfully applied log offset.

The synchronization process is:

1. The Follower requests events after its last applied offset.
2. The Leader returns events in ascending offset order.
3. The Follower applies each event idempotently.
4. The Follower updates its stored offset in the same local transaction as the record update.
5. The process repeats until the Follower catches up.

After a restart, a Follower resumes from its persisted offset and requests only subsequent events.

## 7. Read Flow and Quorum

The Coordinator resolves the logical shard group and queries all three replicas in parallel.

Each replica returns the record state together with its version, including tombstone information for deleted records.

The Coordinator compares versions and selects the newest state.

If all three replicas cannot be queried successfully, the Coordinator returns an availability error rather than silently returning potentially stale data.

A tombstone represents a deletion and prevents an older record version from being treated as current.

## 8. Failure Handling

The initial implementation does not include automatic Leader election.

If the Leader becomes unavailable:

- Writes to its logical shard group fail.
- Quorum reads fail because all three replicas are required.
- Followers do not independently accept writes.
- Recovery requires restoring the existing Leader.

If a Follower becomes unavailable, the Leader continues accepting writes, but quorum reads fail until all replicas are available again.

This deliberately favors consistency over availability during replica failures.

## 9. Versioning and Ordering

The Leader assigns strictly increasing offsets to events within its logical shard group.

Followers apply events in ascending offset order.

Duplicate event delivery must not produce duplicate state changes.

Record versions allow the Coordinator to compare replica responses and select the newest state.

Deletion events use tombstones so that stale replicas cannot resurrect deleted records.

## 10. Benchmarking

The existing YCSB binding will be extended with a Milestone 3 workload.

Milestone 2 and Milestone 3 will be benchmarked under equivalent workload settings.

The comparison will include:

- Throughput (operations per second).
- Average latency.
- p95 latency.
- p99 latency.

Benchmark results will document the performance overhead introduced by replication and quorum reads.

## 11. Out of Scope

The following are excluded from this milestone:

- Automatic Leader election.
- Multi-Leader or leaderless replication.
- Kafka or RabbitMQ integration.
- S3-based replication logs.
- Merkle-tree-based divergence detection.
- AWS deployment.
- Log compaction and automatic replica rebalancing.
