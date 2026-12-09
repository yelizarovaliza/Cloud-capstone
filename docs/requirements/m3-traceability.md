# Milestone 3 Requirements Traceability

## 1. Purpose

This document maps Milestone 3 requirements to their implementation
components and automated tests.

The requirements are derived from the approved Milestone 3 OpenSpec
specifications and architecture decisions.

## 2. Requirements Traceability Matrix

| ID    | Requirement                                                                                   | Implementation                                                                       | Verification                                                                                                                                                                     |
| ----- | --------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| M3-01 | Register physical replicas with unique IDs, addresses, and roles.                             | `app/schemas/shard.py`; `app/services/shard_registry.py`; `app/api/routes/shards.py` | `test_shard_registry.py`; `test_shard_registry_api.py`; `test_shard_registration.py`                                                                                             |
| M3-02 | Maintain one Leader and up to two Followers per logical shard group.                          | `app/services/shard_registry.py`                                                     | `test_register_three_replicas_in_one_group`; `test_second_leader_is_rejected`; `test_replica_group_rejects_more_than_replication_factor`                                         |
| M3-03 | Preserve consistent hashing across logical shard groups, not physical replicas.               | `app/services/consistent_hash.py`; `app/services/record_service.py`                  | `test_consistent_hash.py`; `test_follower_replicas_do_not_change_hash_ring_membership`                                                                                           |
| M3-04 | Route client writes to the group's Leader.                                                    | `app/services/record_service.py`; `app/services/shard_client.py`                     | `test_record_writes_are_routed_to_group_leader`; `test_all_operations_use_the_same_shard`                                                                                        |
| M3-05 | Prevent Followers from accepting client writes or serving replication events.                 | `app/shard/routes/records.py`; `app/shard/routes/replication.py`                     | `test_follower_rejects_record_writes_and_deletes`; `test_follower_does_not_serve_replication_events`                                                                             |
| M3-06 | Persist record changes and replication events atomically.                                     | `app/storage/sqlite_record_store.py`                                                 | `test_create_rolls_back_record_when_event_append_fails`; `test_delete_rolls_back_record_when_event_append_fails`; `test_create_response_follows_durable_record_and_event_commit` |
| M3-07 | Maintain monotonically increasing replication offsets per logical shard.                      | `app/storage/sqlite_record_store.py`                                                 | `test_offsets_start_at_one`; `test_offsets_increase_monotonically`; `test_offsets_are_independent_between_shards`                                                                |
| M3-08 | Represent CREATE and DELETE operations as versioned replication events, including tombstones. | `app/schemas/replication_event.py`; `app/storage/sqlite_record_store.py`             | `test_replication_event.py`; `test_create_and_delete_append_replication_events`; `test_record_version_increases_after_delete_and_recreate`                                       |
| M3-09 | Allow Followers to retrieve ordered events from the Leader.                                   | `app/shard/routes/replication.py`; `app/services/follower_synchronizer.py`           | `test_leader_serves_events_after_requested_offset`; `test_synchronize_once_applies_events_in_order`                                                                              |
| M3-10 | Apply replication events idempotently and persist the applied offset atomically.              | `app/storage/sqlite_record_store.py`                                                 | `test_apply_event_updates_record_and_checkpoint_atomically`; `test_duplicate_event_is_not_applied_twice`; `test_failed_event_application_does_not_advance_offset`                |
| M3-11 | Resume Follower synchronization after restart and retry temporary failures.                   | `app/services/follower_synchronizer.py`; `app/storage/sqlite_record_store.py`        | `test_synchronizer_resumes_from_persisted_offset`; `test_synchronizer_retries_after_leader_unavailability`; `test_applied_record_and_offset_survive_database_reopen`             |
| M3-12 | Read from all three replicas and select the newest record version.                            | `app/services/record_service.py`; `app/shard/routes/records.py`                      | `test_quorum_reads_all_three_replicas_in_parallel_and_selects_newest`                                                                                                            |
| M3-13 | Treat the newest tombstone as a deleted record.                                               | `app/services/record_service.py`; `app/storage/sqlite_record_store.py`               | `test_newest_tombstone_wins_over_stale_replica_records`; `test_public_read_returns_not_found_for_newest_tombstone`                                                               |
| M3-14 | Fail closed when a required replica response is unavailable.                                  | `app/services/record_service.py`; `app/services/shard_client.py`                     | `test_quorum_read_fails_when_any_replica_is_unavailable`; `test_quorum_read_fails_when_leader_is_unavailable`; `test_unavailable_follower_fails_public_quorum_read`              |
| M3-15 | Preserve the existing public record API behavior.                                             | `app/api/routes/records.py`; `docs/api/openapi.yaml`                                 | `test_openapi_contract.py`; `test_records.py`; `test_runtime_public_paths_match_approved_yaml`                                                                                   |

## 3. Architecture Decision Records

| ADR     | Decision                                                     |
| ------- | ------------------------------------------------------------ |
| ADR-008 | Leader-based replication model and N/W/R configuration.      |
| ADR-009 | Pull-based Follower synchronization and offset recovery.     |
| ADR-010 | Append-only replication log, event ordering, and versioning. |

## 4. OpenSpec References

The requirements are specified in:

- `openspec/changes/milestone-3-replication/specs/replica-registration/spec.md`
- `openspec/changes/milestone-3-replication/specs/replication-log/spec.md`
- `openspec/changes/milestone-3-replication/specs/follower-synchronization/spec.md`
- `openspec/changes/milestone-3-replication/specs/quorum-reads/spec.md`

## 5. Verification Scope and Limitations

Automated tests cover unit-level behavior, API contracts, persistence,
replication synchronization, and distributed integration scenarios.

The integration tests verify behavior using a local test environment.
They do not constitute an AWS deployment or production-scale
availability test.

The benchmark comparison is documented separately in
`benchmark/results/comparison/m2-vs-m3.md`.
