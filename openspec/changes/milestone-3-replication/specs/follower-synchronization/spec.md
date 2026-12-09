# Follower Synchronization

## ADDED Requirements

### Requirement: Pull-Based Synchronization

Followers MUST retrieve replication events from their Leader using internal HTTP endpoints.

#### Scenario: Retrieve new events

- WHEN a Follower requests events after its last applied offset
- THEN the Leader MUST return subsequent events in ascending offset order.

### Requirement: Ordered Application

Followers MUST apply replication events in ascending offset order.

#### Scenario: Apply an event

- WHEN a Follower receives the next expected event
- THEN it MUST apply the event to its local storage
- AND persist the corresponding applied offset.

### Requirement: Idempotent Event Application

Applying the same event more than once MUST NOT produce duplicate state changes.

#### Scenario: Duplicate delivery

- WHEN a Follower receives an event whose offset has already been applied
- THEN it MUST NOT apply that event again.

### Requirement: Persistent Synchronization Offset

Each Follower MUST persist its last successfully applied offset.

#### Scenario: Restart a Follower

- WHEN a Follower restarts
- THEN it MUST resume synchronization from its persisted offset
- AND retrieve only subsequent events.

### Requirement: Temporary Leader Unavailability

A Follower MUST tolerate temporary Leader unavailability without losing its previously applied state.

#### Scenario: Leader becomes unavailable

- WHEN the Leader cannot be reached
- THEN the Follower MUST retain its local data and offset
- AND retry synchronization when the Leader becomes available.
