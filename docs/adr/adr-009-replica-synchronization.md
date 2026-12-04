# ADR-009: Replica Synchronization and Recovery

- Status: Accepted
- Date: 2026-12-04
- Milestone: 3

## Context

Milestone 3 introduces three physical replicas per logical shard group: one Leader and two Followers.

Followers must maintain local copies of the Leader's record state. They must also recover synchronization progress after restarts without downloading the entire replication history again.

The synchronization mechanism must preserve event ordering, support repeated delivery, and avoid introducing unnecessary external infrastructure.

## Decision

We will implement pull-based replication over internal HTTP endpoints.

Each Follower periodically requests replication events from its Leader, starting after its last successfully applied offset.

The Leader returns events in ascending offset order.

### Synchronization Process

1. The Follower reads its persisted last applied offset.
2. The Follower requests events with offsets greater than that value.
3. The Leader returns the next ordered batch of events.
4. The Follower validates the event sequence.
5. The Follower applies each event to its local SQLite database.
6. The Follower updates its persisted offset in the same transaction as the corresponding record update.
7. The Follower continues requesting events until it catches up.

### Offset Management

Each Follower maintains a persistent replication offset for its logical shard group.

An offset represents the highest event successfully applied by that Follower.

The offset and the corresponding record changes must be committed atomically.

A Follower must not advance its offset if applying the corresponding event fails.

### Idempotency

Event application must be idempotent.

If a Follower receives an event whose offset has already been applied, it must not apply the state change again.

The Follower must not skip missing offsets. Events must be applied in the expected sequence.

### Recovery

After a Follower restarts, it resumes from its persisted offset.

It requests only events after that offset rather than replaying the entire log.

The Leader retains the replication log for the duration of this milestone. Log compaction and truncation are excluded.

### Temporary Leader Unavailability

If the Leader is temporarily unavailable:

- The Follower retains its local records.
- The Follower retains its last applied offset.
- Synchronization pauses.
- The Follower retries when the Leader becomes available.

Followers do not accept client writes or independently become Leaders.

## Alternatives Considered

### Push-Based Replication

The Leader could send every event directly to each Follower after committing a write.

Not selected because it couples the write path to follower communication and requires additional delivery and retry handling.

### Message Broker (Kafka or RabbitMQ)

A dedicated broker could distribute ordered events to Followers.

Not selected because it introduces additional infrastructure and operational complexity beyond the requirements of this milestone.

### Full Snapshot Synchronization

A restarting Follower could download the entire Leader state.

Not selected because it transfers more data than necessary when only a small number of events have been missed.

## Consequences

### Positive

- Followers control their own synchronization progress.
- A restarted Follower can resume from its last applied offset.
- Ordered event delivery simplifies state reconstruction.
- Repeated event delivery can be handled safely.
- No external message broker is required.

### Negative

- Polling introduces synchronization delay.
- The Leader must retain events needed by Followers.
- A long-unavailable Follower may accumulate a large backlog.
- Followers may temporarily serve older versions of records. The Coordinator must not return a successful client read based on a single potentially stale Follower response. It must collect all three valid replica responses and select the newest version.

## Scope

This decision applies to local Milestone 3 implementation and testing.

Automatic Leader election, log compaction, snapshot transfer, and external message brokers are outside the scope of this milestone.
