# Shard Rebalancing

## Purpose

The system must redistribute records when logical shard group membership changes.

Data migration MUST preserve record versions, deletion tombstones, and existing replication semantics.

## ADDED Requirements

### Requirement: Dynamic Shard Membership

The Coordinator MUST support adding and removing logical shard groups.

Membership changes MUST be persisted.

#### Scenario: Coordinator restart

- WHEN the Coordinator restarts
- THEN previously persisted shard membership and lifecycle information MUST be restored.

### Requirement: Complete Shard Group Registration

A logical shard group MUST contain one Leader and two Followers.

#### Scenario: Incomplete replica registration

- WHEN a group has fewer than the required number of healthy replicas
- THEN it MUST NOT become eligible for normal client routing.

### Requirement: Separate Committed and Target Topology

The routing system MUST distinguish the committed hash ring from the target hash ring.

#### Scenario: Topology changes

- WHEN a new shard group is introduced
- THEN the system MUST calculate the target topology
- AND MUST NOT redirect requests to the new owner before the required migration has completed.

### Requirement: Migration Job Tracking

Every migration MUST have a persistent migration job.

The job MUST expose its source, destination, status, progress, and verification outcome.

#### Scenario: Inspect migration

- WHEN an operator requests migration information
- THEN the system MUST return the persisted migration status.

### Requirement: Snapshot-Based Data Migration

The system MUST support copying record states from a source shard group to a destination shard group.

The migration MUST record a source replication watermark corresponding to its consistent snapshot.

#### Scenario: Copy affected records

- WHEN a key changes ownership in the target topology
- THEN its state MUST be copied to the destination.

- AND keys whose ownership does not change MUST NOT be unnecessarily migrated.

### Requirement: Version Preservation

The migration MUST preserve record versions.

#### Scenario: Migrate a versioned record

- WHEN a record is copied to a destination
- THEN its original record version MUST be retained.

- AND an older state MUST NOT overwrite a newer destination state.

### Requirement: Tombstone Preservation

The migration MUST preserve deletion tombstones.

#### Scenario: Migrate a deleted record

- WHEN a deleted record is included in migration
- THEN its tombstone and version MUST be preserved
- AND an older snapshot MUST NOT resurrect the deleted record.

### Requirement: Replication Catch-Up

The migration MUST process relevant source replication events generated after the snapshot watermark.

#### Scenario: Writes during migration

- WHEN source records change during bulk copying
- THEN the migration MUST process the corresponding changes before cutover.

### Requirement: Safe Migration Cutover

The system MUST prevent acknowledged writes from being lost during routing cutover.

The final migration phase MUST coordinate writes for affected keys.

#### Scenario: Final migration phase

- WHEN migration reaches its final catch-up phase
- THEN affected writes MUST be safely coordinated
- AND the destination state MUST be verified before the committed routing topology changes.

### Requirement: Migration Failure Recovery

A failed migration MUST NOT invalidate the current committed routing topology.

#### Scenario: Migration interruption

- WHEN migration is interrupted
- THEN source data MUST remain intact
- AND the incomplete migration state MUST remain inspectable
- AND the migration MUST be retryable or explicitly marked for operator intervention.

### Requirement: Safe Shard Evacuation

A shard group MUST be evacuated before removal.

#### Scenario: Remove a shard group

- WHEN all records have been migrated and verified
- THEN the system MAY commit the topology without the source group
- AND stop its replicas.

#### Scenario: Evacuation failure

- WHEN evacuation fails
- THEN the source group MUST NOT be removed.

### Requirement: Migration Observability

The system MUST expose migration progress, duration, and failures.

#### Scenario: Inspect migration progress

- WHEN an operator monitors a migration
- THEN its progress and current state MUST be observable.
