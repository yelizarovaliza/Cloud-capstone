# Quorum Reads

## ADDED Requirements

### Requirement: Leader-Based Writes

All client writes MUST be routed to the Leader of the corresponding logical shard group.

#### Scenario: Write a record

- WHEN the Coordinator receives a valid write request
- THEN it MUST route the operation to the group's Leader.

### Requirement: Durable Leader Acknowledgement

The Leader MUST acknowledge a successful write only after its local durable transaction commits.

#### Scenario: Commit a write

- WHEN the Leader successfully commits the record state and replication event
- THEN it MAY acknowledge the write without waiting for Followers.

### Requirement: Replicated Reads

The Coordinator MUST query all three replicas for a quorum read.

#### Scenario: Read a record

- WHEN the Coordinator receives a read request
- THEN it MUST query all three replicas
- AND select the response with the newest record version.

### Requirement: Quorum Availability

The Coordinator MUST NOT return a successful quorum read if fewer than three replicas provide valid responses.

#### Scenario: Replica unavailable

- WHEN one or more replicas cannot provide a valid response
- THEN the Coordinator MUST return an availability error.

### Requirement: Tombstone Awareness

The Coordinator MUST treat the newest tombstone as the current deleted state.

#### Scenario: Read a deleted record

- WHEN the Coordinator receives responses containing a newer tombstone
- THEN it MUST return the existing public API's not-found response
- AND MUST NOT return an older record version.

### Requirement: Replica Read Distribution

Read requests MUST be distributed across all replicas as part of the quorum-read process.

#### Scenario: Repeated reads

- WHEN multiple read requests are processed
- THEN the Coordinator MUST query all three replicas for each read
- AND each replica MUST participate in the quorum-read process.

### Requirement: Replication Quorum Configuration

The replication system MUST use N=3 replicas, W=1 durable write acknowledgement, and R=3 read responses.

#### Scenario: Configure replication parameters

- WHEN a logical shard group is initialized
- THEN the replication factor N MUST be 3
- AND the write acknowledgement count W MUST be 1
- AND the read response count R MUST be 3
- AND the system MUST satisfy R + W > N.
