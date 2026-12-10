# ADR-015: Shard Rebalancing and Data Migration

- **Status:** Proposed
- **Date:** 2026-12-11
- **Milestone:** 5

## Context

The system currently uses SHA-256 consistent hashing with 128 virtual nodes per logical shard group.

The hash ring supports adding and removing shard IDs, but changing ring membership alone does not migrate existing records.

Milestone 5 requires safe data redistribution when logical shard group membership changes.

The migration must preserve record versions, deletion tombstones, and existing Leader-based replication behavior.

## Decision Drivers

- Preserve existing consistent hash behavior.
- Avoid routing requests to destinations before their data is available.
- Preserve acknowledged writes during migration.
- Preserve record versions and deletion tombstones.
- Reuse the existing replication log.
- Support migration interruption and recovery.
- Avoid deleting source data before successful verification.
- Keep the migration implementation testable locally.

## Decision

We will implement snapshot-and-catch-up migration with a controlled final write barrier.

### Topology Management

The system will maintain:

- A committed routing topology.
- A target routing topology.

The committed topology remains active while migration is in progress.

The target topology is calculated using the existing consistent hash implementation.

### Migration Snapshot

The source Leader will provide a consistent snapshot of the affected record states.

The snapshot will be associated with a replication log high-watermark.

The snapshot must include versioned deletion tombstones where they are relevant to migration correctness.

### Bulk Copy

Only keys whose ownership changes between the committed and target topologies will be transferred.

The destination must preserve the original record versions.

The migration process must not overwrite a newer destination state with an older source state.

### Catch-Up

After bulk copying, the migration process will consume relevant source replication events after the snapshot watermark.

This ensures that changes made during bulk copying are not silently omitted.

### Final Write Barrier

Before cutover, the system will temporarily coordinate writes for affected keys.

The migration process will:

1. Prevent new affected writes from being acknowledged against the old ownership.
2. Process all remaining relevant source events.
3. Verify the destination state.
4. Commit the new routing topology.
5. Release the write barrier.

Requests encountering the barrier must receive a controlled response or be safely queued. The implementation must not report successful writes that are not safely persisted.

### Migration Persistence

Migration jobs and their state transitions will be persisted.

The implementation will support inspection and retry after recoverable interruption.

### Scale-Down

Scale-down uses the same migration mechanism.

A source group must be fully evacuated and verified before removal.

The source must remain intact after migration failure.

## Alternatives Considered

### Change the Hash Ring Immediately

Not selected because requests could be routed to a destination that does not contain the required records.

### Stop All Writes During Migration

Not selected because it unnecessarily interrupts unrelated operations.

### Copy Records Without Catch-Up

Not selected because concurrent source writes and deletes could be lost.

### Delete Source Records Immediately After Copy

Not selected because migration failure could cause data loss.

### Replace Existing Replication

Not selected because the current replication log and offset mechanism already provide ordered change information.

## Consequences

### Positive

- Existing routing and replication mechanisms are reused.
- The committed topology remains valid until cutover.
- Concurrent record changes can be incorporated.
- Version and tombstone semantics remain preserved.
- Failed migration does not require deleting source data.

### Negative

- Snapshot and catch-up require additional storage and service operations.
- The final write barrier temporarily affects migrating keys.
- Migration requires persistent job tracking.
- Recovery and retry logic increase implementation complexity.

## Scope

This decision applies to local Milestone 5 implementation.

It does not introduce multi-Leader writes, automatic Leader election, or a new distributed replication protocol.
