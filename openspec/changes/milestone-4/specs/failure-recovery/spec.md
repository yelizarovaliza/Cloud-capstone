# Failure Detection and Recovery

## Purpose

The system must detect unavailable nodes and verify that Followers can resume replication after temporary failures.

## ADDED Requirements

### Requirement: Node Failure Detection

The monitoring system MUST detect unavailable Coordinator and Shard processes using health checks or an equivalent mechanism.

The failure detection threshold MUST be configurable.

#### Scenario: Detect an unavailable Shard

- WHEN a Shard stops responding to health checks beyond the configured threshold
- THEN the monitoring system MUST mark the Shard as unavailable
- AND a node-unavailable alert MUST be generated.

#### Scenario: Detect an unavailable Coordinator

- WHEN the Coordinator stops responding to health checks beyond the configured threshold
- THEN the monitoring system MUST report the Coordinator as unavailable.

### Requirement: Follower Recovery

A Follower MUST resume synchronization from its last successfully applied replication offset after a temporary interruption.

#### Scenario: Leader becomes temporarily unavailable

- WHEN a Follower cannot reach its Leader
- THEN synchronization MUST pause
- AND the Follower MUST retain its local data and persisted applied offset.

#### Scenario: Leader becomes available again

- WHEN the Leader becomes reachable again
- THEN the Follower MUST request events after its persisted applied offset
- AND apply subsequent events in ascending offset order.

#### Scenario: Follower catches up

- WHEN the Follower has applied all events currently available from the Leader
- THEN its applied offset MUST match the latest available Leader offset.

### Requirement: Recovery Visibility

The monitoring system MUST expose enough information to determine whether a recovering Follower is still behind its Leader.

#### Scenario: Observe recovery progress

- WHEN a Follower resumes synchronization
- THEN its replication lag MUST be observable until it catches up.

### Requirement: No Implicit Leader Promotion

The system MUST NOT automatically promote a Follower to Leader as part of this milestone.

#### Scenario: Leader failure

- WHEN the Leader becomes unavailable
- THEN Followers MUST NOT independently accept client writes or promote themselves to Leader.
