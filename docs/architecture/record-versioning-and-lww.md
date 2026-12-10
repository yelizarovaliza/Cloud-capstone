# Record Versioning and LWW Conflict Resolution

## 1. Purpose

Milestone 4 introduces record versions so competing record states can be
compared deterministically. Record versions are separate from replication
log offsets.

A replication offset describes how far a replica has progressed through
the Leader log. A record version describes the relative order of record
states for conflict resolution.

## 2. Version representation

A record version contains:

- A UTC timestamp.
- A writer identifier.

The Leader generates versions for new record mutations. Version information
is stored with record state and propagated through replication events.

## 3. Deterministic comparison

The LWW comparison uses the following order:

1. Compare timestamps.
2. If timestamps are equal, compare writer identifiers.

The writer identifier provides a deterministic tie-breaker when timestamps
are equal. All replicas use the same comparison rule.

## 4. DELETE tombstones

A DELETE operation is represented by a versioned tombstone.

Tombstones participate in LWW comparison like other record states. An older
record state must not replace a newer tombstone. This prevents stale
replication data from resurrecting a deleted record.

## 5. Replication compatibility

Record versions are propagated with new replication events.

Legacy replication events without an explicit record version remain
supported. Legacy stored records are assigned deterministic version
information during migration, using their existing numeric version value
and the legacy writer identifier.

The record version is not derived from or substituted for the replication
offset.

## 6. Verification

Automated tests cover:

- Newer and older version comparison.
- Equal timestamps.
- Writer-identifier tie-breaking.
- Tombstone comparison.
- Prevention of stale record resurrection.
- Version propagation through replication.
- Compatibility with existing M3 replication behavior.

Run the application test suite from the `application` directory:

```powershell
python -m pytest tests/ -q
```

## 7. Limitations

LWW provides deterministic conflict selection; it does not provide
multi-value conflict preservation or application-level conflict merging.
The timestamp and writer identifier comparison is the defined ordering
policy for this milestone.
