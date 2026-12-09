# ADR-008: Replication Model and Quorum Configuration

- Status: Accepted
- Date: 2026-12-04
- Milestone: 3

## Context

Milestone 2 introduced a distributed key-value store using a Coordinator, logical shards, consistent hashing, and SQLite storage.

Each logical shard currently relies on a single physical storage node. This creates a single point of failure for the data assigned to that shard.

Milestone 3 requires replication, durable writes, replica synchronization, and quorum-based reads.

The design must preserve the existing logical shard routing architecture while introducing multiple physical replicas per logical shard.

## Decision

We will implement leader-based replication.

Each logical shard group will contain three physical replicas:

- One Leader.
- Two Followers.

The Leader is responsible for accepting client writes and maintaining the authoritative replication log.

Followers asynchronously retrieve and apply events from the Leader.

The consistent hash ring will continue mapping partition keys to logical shard groups, not individual physical replicas.

### Quorum Configuration

The system will use:

| Parameter | Value | Description                             |
| --------- | ----: | --------------------------------------- |
| N         |     3 | Total replicas per logical shard        |
| W         |     1 | Required durable write acknowledgements |
| R         |     3 | Replicas queried during a read          |

The quorum intersection condition is:

`R + W > N`

For the selected configuration:

`3 + 1 > 3`

A write is acknowledged after the Leader commits its local durable transaction. Follower acknowledgements are not required.

A read queries all three replicas and selects the newest available version. This provides equal read-request participation across all replicas through fan-out. It does not reduce the total read work: every client read generates one read request per replica. If fewer than three valid responses are received, the Coordinator returns an availability error.

## Alternatives Considered

### Leaderless Replication

Every replica could accept writes, with conflict resolution performed across replicas.

Rejected because it requires conflict resolution, concurrent version handling, and more complex write coordination than necessary for this milestone.

### Leader-Based Replication with W=2

The Leader could wait for at least one Follower to persist each write before acknowledging it.

Not selected because the assignment suggests W=1 for a single-Leader design. W=2 would improve acknowledged-write durability but increase write latency and reduce write availability during replica failures.

### Asynchronous Follower Replication

Followers could replicate after the Leader acknowledges the write.

Selected because it keeps the write path simple and avoids waiting for follower network and disk latency.

## Consequences

### Positive

- Each logical shard has multiple physical copies.
- The existing consistent-hashing design remains intact.
- Writes have a simple single-Leader coordination path.
- Followers can recover by replaying events after their stored offsets.
- Reads can compare versions across replicas.

### Negative

- An acknowledged write can be lost if the Leader permanently fails before a Follower receives it.
- Quorum reads require all three replicas and become unavailable if any replica cannot respond.
- Asynchronous replication can temporarily leave Followers behind the Leader.
- The Leader remains a single point of write availability.
- Automatic Leader election and split-brain prevention are not implemented in this milestone.

## Consistency and Durability Limitations

The condition `R + W > N` provides replica-set intersection under the assumptions of the quorum model. It does not independently guarantee that the intersecting replica contains the newest committed write.

With W=1 and asynchronous follower replication, the only replica that acknowledged a write may fail before propagation.

Therefore, the selected configuration provides version-aware quorum reads during normal operation, but does not guarantee survival of every acknowledged write after permanent Leader loss.

The implementation will fail closed when the required read quorum is unavailable rather than silently returning stale data.

## Scope

This decision applies to local Milestone 3 implementation and testing.

Automatic Leader election, multi-Leader replication, and AWS deployment are outside the scope of this milestone.
