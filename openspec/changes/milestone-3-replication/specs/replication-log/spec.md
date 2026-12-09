# Replication Log

## ADDED Requirements

### Requirement: Append-Only Log

Each Leader MUST maintain an append-only replication log in SQLite.

#### Scenario: Append a record event

- WHEN the Leader accepts a record creation or deletion
- THEN it MUST append a corresponding event to its log
- AND existing log entries MUST remain unchanged.

### Requirement: Atomic Record and Log Persistence

Record state changes and their corresponding log events MUST be committed atomically.

#### Scenario: Successful write

- WHEN a record operation succeeds
- THEN the record state and replication event MUST be committed in the same SQLite transaction.

#### Scenario: Failed transaction

- WHEN the transaction fails
- THEN neither the record state nor its corresponding event MUST be committed.

### Requirement: Ordered Event Offsets

Each logical shard log MUST assign monotonically increasing offsets to events.

#### Scenario: Append consecutive events

- WHEN multiple events are appended
- THEN each event MUST receive an offset greater than the preceding event's offset.

### Requirement: Versioned Events

Each event MUST contain sufficient information to reproduce the corresponding record state.

Events MUST include the logical shard ID, event ID, offset, table name, partition key, operation type, and record version.

CREATE events MUST include the record value.

DELETE events MUST represent deletion using a tombstone.

#### Scenario: Replicate a deletion

- WHEN the Leader deletes a record
- THEN it MUST append a DELETE event containing a tombstone version
- AND Followers MUST be able to reproduce the deleted state.
