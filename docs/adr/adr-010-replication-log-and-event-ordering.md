# ADR-010: Replication Log and Event Ordering

- Status: Accepted
- Date: 2026-12-04
- Milestone: 3

## Context

Milestone 3 requires Followers to reproduce the Leader's record state through an ordered replication log.

The log must support durable event storage, ordered delivery, follower recovery, and correct handling of record deletion.

The existing application uses SQLite for shard storage. The replication mechanism should reuse SQLite instead of introducing an external message broker.

## Decision

Each Leader will maintain an append-only replication log in its local SQLite database.

The log will be the source of events consumed by Followers.

### Event Structure

Each replication event will contain:

- `event_id`: unique event identifier.
- `shard_id`: logical shard group identifier.
- `offset`: monotonically increasing event position within the logical shard group.
- `table_name`: target table.
- `partition_key`: record key.
- `operation`: CREATE or DELETE.
- `value`: record value for CREATE events.
- `version`: record version corresponding to the event.

### Event Ordering

The Leader assigns monotonically increasing offsets within each logical shard group.

Events are retrieved in ascending offset order.

Followers apply events sequentially and must not skip missing offsets.

The offset is the authoritative ordering mechanism for events within a logical shard group.

### Atomic Persistence

The Leader must persist the record state change and its corresponding event in the same SQLite transaction.

If the transaction fails, neither the record state change nor the event may become visible as committed.

The Leader acknowledges the write only after the transaction commits.

### Record Versioning

Every record state change receives a version derived from its corresponding log offset.

The version allows the Coordinator to compare states returned by different replicas.

The implementation must use a deterministic comparison within a logical shard group.

### Delete Tombstones

DELETE operations are represented by tombstones rather than immediately removing all version information.

A tombstone contains the record identity and deletion version.

Followers apply tombstones in the same ordered manner as CREATE events.

During a read, the Coordinator must treat the newest tombstone as the current state and return the public API's not-found response.

This prevents an older replica from making a deleted record appear to exist again.

### Log Retention

The replication log will be retained for the duration of Milestone 3.

Automatic compaction, truncation, and snapshot-based recovery are excluded.

## Alternatives Considered

### Kafka or RabbitMQ

An external event broker could provide event distribution and consumer offsets.

Not selected because it introduces additional services and deployment complexity.

### S3-Based Log Storage

The Leader could store replication events as objects in S3.

Not selected because it would introduce cloud dependencies into a milestone intended to be implemented and tested locally.

### Timestamp-Based Ordering

Events could use wall-clock timestamps to determine which record version is newer.

Not selected because clocks can differ between machines and timestamps do not provide a reliable total ordering of events.

## Consequences

### Positive

- SQLite provides durable local event storage.
- Record changes and log events can be committed atomically.
- Monotonically increasing offsets provide deterministic ordering.
- Followers can resume from persisted offsets.
- Tombstones preserve deletion information across replicas.
- No external broker is required.

### Negative

- The Leader maintains an additional log alongside record data.
- The log grows over time because compaction is excluded.
- The Leader is responsible for assigning ordered offsets.
- Permanent loss of the Leader's database can affect recovery if Followers have not received all acknowledged events.

## Scope

This decision applies to local Milestone 3 implementation and testing.

External event brokers, S3-based logs, log compaction, snapshots, and Merkle-tree divergence detection are outside the scope of this milestone.
