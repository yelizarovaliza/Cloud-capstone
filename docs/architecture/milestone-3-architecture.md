# Milestone 3 Architecture

## 1. Status and Scope

Milestone 3 extends the Milestone 2 distributed key-value store with
Leader-based replication, persistent replication logs, asynchronous
Follower synchronization, and quorum reads.

The implementation uses Python, FastAPI, HTTP, and SQLite.

The milestone is implemented and tested locally. AWS deployment is
outside the scope of Milestone 3 and is not claimed.

The accepted architecture decisions are:

- ADR-008: replication model and quorum configuration.
- ADR-009: Follower synchronization and recovery.
- ADR-010: replication log and event ordering.

## 2. Logical Architecture

The system consists of a Coordinator and logical shard groups.

Each logical shard group contains three physical Shard processes:

- One Leader.
- Two Followers.

The consistent hash ring maps partition keys to logical shard groups,
not to individual physical replicas.

The Coordinator maintains replica registration information and
resolves the Leader for write operations.

## 3. Replica Identity and Registration

Each physical replica is identified by:

- `shardId`: logical shard group identifier.
- `replicaId`: physical replica identifier.
- `role`: `leader` or `follower`.
- `baseUrl`: internal HTTP address.

The Coordinator's ShardRegistry stores replicas by logical shard group.

The registry validates replica identity, addresses, and Leader role.
It rejects duplicate replica IDs, duplicate addresses, conflicting
roles, multiple Leaders, and groups exceeding the replication factor.

Replica registration is exposed through:

`POST /v1/internal/shards/register`

Replica discovery is exposed through:

`GET /v1/internal/shards/{shard_id}/replicas`

The registry is in-memory. Replica registrations are reconstructed
when Shards start and register with the Coordinator.

## 4. Replication Configuration

| Parameter | Value | Description                          |
| --------- | ----: | ------------------------------------ |
| N         |     3 | Replicas per logical shard group     |
| W         |     1 | Durable Leader acknowledgement       |
| R         |     3 | Replica responses required for reads |

The configured quorum relationship is:

`R + W > N`

For this implementation:

`3 + 1 > 3`

Writes are acknowledged after the Leader commits locally.
Followers synchronize asynchronously.

## 5. Write Flow

1. The client sends a write request to the Coordinator.
2. The Coordinator uses consistent hashing to resolve the logical shard.
3. The Coordinator forwards the write to the group's Leader.
4. The Leader validates the operation.
5. The Leader persists the record state and replication event in one
   SQLite transaction.
6. The Leader commits the transaction.
7. The Leader acknowledges the write.
8. The Coordinator returns the response to the client.
9. Followers retrieve the event asynchronously.

The Leader does not wait for Follower acknowledgements before returning
a successful write response.

## 6. Replication Log

Each Leader maintains an append-only replication log in SQLite.

Each event contains:

- Logical shard ID.
- Event ID.
- Monotonically increasing offset.
- Table name.
- Partition key.
- Operation type.
- Record version.
- Record value, when applicable.

CREATE and DELETE operations are represented as versioned events.
DELETE operations use tombstones.

Record state and its corresponding event are persisted atomically.

The log is retained for the duration of this milestone. Log compaction
is not implemented.

## 7. Follower Synchronization

Followers use pull-based synchronization over internal HTTP.

The synchronization process is:

1. The Follower loads its last applied offset.
2. It discovers the Leader through the Coordinator's replica registry.
3. It requests events after its stored offset.
4. The Leader returns events in ascending offset order.
5. The Follower applies events idempotently.
6. The Follower persists the record update and applied offset atomically.
7. The process repeats periodically.

After a restart, the Follower resumes from its persisted offset.

Temporary Leader unavailability does not remove previously applied
Follower state. Synchronization retries when the Leader becomes
available.

## 8. Read Flow

The Coordinator sends read requests to all three replicas in parallel.

Each replica returns a versioned record state, including tombstone
information.

The Coordinator selects the state with the newest version.

If the required three replica responses are not available, the read
fails with an availability error instead of returning potentially
stale data.

A newest tombstone is treated as a deleted record and prevents an
older replica value from being returned.

## 9. Failure Behavior and Limitations

The implementation deliberately does not provide automatic
Leader election.

If the Leader becomes unavailable:

- Writes to its logical shard group fail.
- Quorum reads fail if all three replicas cannot respond.
- Followers do not accept client writes.
- Recovery requires restoring the existing Leader.

If a Follower becomes unavailable, the Leader can continue accepting
writes. However, reads requiring all three replicas become unavailable.

Because replication is asynchronous, a write acknowledged by the
Leader may be lost if the Leader fails permanently before its event
reaches the Followers.

The implementation does not include automatic conflict resolution,
replica rebalancing, log compaction, or distributed consensus.

## 10. Testing and Benchmarking

Automated tests cover replica registration, role enforcement,
replication log ordering, atomic persistence, synchronization,
duplicate event delivery, restart recovery, quorum version selection,
tombstones, and replica failures.

Benchmark results are documented in:

- `benchmark/results/milestone-2/summary.txt`
- `benchmark/results/milestone-3/summary.md`
- `benchmark/results/comparison/m2-vs-m3.md`
- `benchmark/results/milestone-3/replication-verification.md`

The benchmarks were executed locally using YCSB 0.17.0 and the
existing custom Java binding.

The results are local measurements, not production performance
guarantees or AWS deployment measurements.

## 11. Out of Scope

The following are not implemented in Milestone 3:

- Automatic Leader election.
- Multi-Leader replication.
- Consensus protocols.
- Synchronous replication to Followers.
- Log compaction.
- Automatic replica rebalancing.
- Merkle-tree-based divergence detection.
- AWS deployment.

## 12. References

- `openspec/changes/milestone-3-replication/design.md`
- `openspec/changes/milestone-3-replication/proposal.md`
- `docs/adr/adr-008-replication-model-and-quorum.md`
- `docs/adr/adr-009-replica-synchronization.md`
- `docs/adr/adr-010-replication-log-and-event-ordering.md`
- `docs/api/openapi.yaml`
- `docs/testing/concurrency-and-test-behavior.md`
