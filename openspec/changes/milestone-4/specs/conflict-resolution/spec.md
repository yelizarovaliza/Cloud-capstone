# Conflict Resolution

## Purpose

The system must compare competing record states deterministically and prevent stale replicated states from replacing newer states.

## ADDED Requirements

### Requirement: Record Versioning

Every committed record state change MUST have an explicit version.

The version MUST support deterministic comparison between competing states.

The record version MUST remain distinct from the replication log offset.

#### Scenario: Create a versioned record

- WHEN a record is created
- THEN the stored record state MUST include its version.

#### Scenario: Update a record version

- WHEN a record state changes
- THEN the new state MUST receive a version that can be compared with previous states.

### Requirement: Last-Write-Wins Resolution

The system MUST implement Last-Write-Wins (LWW) conflict resolution.

The version comparison MUST produce a deterministic winner.

#### Scenario: Newer version wins

- WHEN two states for the same record have different versions
- THEN the state with the greater version MUST be selected.

#### Scenario: Equal timestamps

- WHEN two states have equal timestamps
- THEN the deterministic tie-breaker MUST select the same winner on every replica.

### Requirement: Tombstone Conflict Resolution

A DELETE operation MUST preserve a versioned tombstone.

A tombstone MUST participate in LWW comparison like any other record state.

#### Scenario: Newer deletion wins

- WHEN a tombstone has a greater version than an existing record state
- THEN the record MUST be considered deleted.

#### Scenario: Stale state cannot resurrect a record

- WHEN an older CREATE or UPDATE state is compared with a newer tombstone
- THEN the older state MUST NOT make the record visible again.

### Requirement: Replication Compatibility

Record versions MUST be preserved when replication events are applied by Followers.

Replication log offsets MUST continue to determine event ordering within a logical shard group.

#### Scenario: Replicate a versioned state

- WHEN a Follower applies a replication event
- THEN it MUST preserve the record version carried by that event.

#### Scenario: Keep ordering mechanisms separate

- WHEN replication events are ordered
- THEN the system MUST use replication offsets rather than record timestamps.
