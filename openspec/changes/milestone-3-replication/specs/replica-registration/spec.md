# Replica Registration

## ADDED Requirements

### Requirement: Replica Identity

Each physical replica MUST have a unique replica ID, a logical shard ID, a role, and a base URL.

#### Scenario: Register a replica

- WHEN a replica registers with valid identity and connection information
- THEN the registry MUST store its replica ID, logical shard ID, role, and base URL.

### Requirement: One Leader Per Group

Each logical shard group MUST have exactly one registered Leader.

#### Scenario: Register a Leader

- WHEN a valid Leader registers for a logical shard group
- THEN the registry MUST identify it as the group's write destination.

#### Scenario: Reject a second Leader

- WHEN another Leader attempts to register for a group that already has a Leader
- THEN the registry MUST reject the registration.

### Requirement: Unique Replica Identity

Replica IDs and replica addresses MUST NOT conflict within a logical shard group.

#### Scenario: Duplicate replica registration

- WHEN a replica registers using an identity or address already assigned to another replica
- THEN the registry MUST reject the conflicting registration.

### Requirement: Logical Shard Routing

Consistent hashing MUST map partition keys to logical shard groups rather than individual physical replicas.

#### Scenario: Resolve a partition key

- WHEN the Coordinator routes a partition key
- THEN the hash ring MUST identify its logical shard group
- AND the registry MUST provide that group's replica information.

### Requirement: Replica Group Size

Each logical shard group MUST contain exactly three registered physical replicas: one Leader and two Followers.

#### Scenario: Complete replica group

- WHEN three replicas are registered for a logical shard group
- THEN the group MUST contain exactly one Leader and two Followers
- AND the registry MUST mark the group as ready.

#### Scenario: Incomplete replica group

- WHEN fewer than three replicas are registered for a logical shard group
- THEN the registry MUST NOT mark the group as ready.
