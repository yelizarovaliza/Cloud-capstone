# Tasks: Milestone 3 — Adding Durability with Replication

## 1. Specification and Architecture

- [x] 1.1 Review the Milestone 3 proposal and design.
- [x] 1.2 Define functional requirements for replica registration and replica groups.
- [x] 1.3 Define requirements for Leader-based write handling.
- [x] 1.4 Define requirements for the append-only replication log.
- [x] 1.5 Define requirements for follower synchronization and recovery.
- [x] 1.6 Define requirements for quorum reads and version selection.
- [x] 1.7 Define requirements for replica failure handling.

## 2. Architecture Decision Records

- [x] 2.1 Create ADR-008 documenting the replication model and N/W/R values.
- [x] 2.2 Create ADR-009 documenting follower synchronization and recovery.
- [x] 2.3 Create ADR-010 documenting the replication log, ordering, and versioning.

## 3. Replica Registration and Routing

- [x] 3.1 Extend shard registration with replica ID and replica role.
- [x] 3.2 Update ShardRegistry to manage replica groups.
- [x] 3.3 Enforce unique replica IDs and addresses.
- [x] 3.4 Enforce exactly one Leader per replica group.
- [x] 3.5 Preserve consistent hashing across logical shard groups.
- [x] 3.6 Add replica discovery for read and write routing.

## 4. Replication Log

- [x] 4.1 Define replication event schemas.
- [x] 4.2 Implement an append-only SQLite replication log.
- [x] 4.3 Assign monotonically increasing offsets per logical shard.
- [x] 4.4 Persist record changes and corresponding log events atomically.
- [x] 4.5 Support versioned CREATE and DELETE events.
- [x] 4.6 Represent deletions using tombstones.

## 5. Leader-Based Write Replication

- [ ] 5.1 Route client writes to the Leader.
- [ ] 5.2 Commit record changes and log events in one transaction.
- [ ] 5.3 Acknowledge writes after the Leader's durable commit (W=1).
- [ ] 5.4 Implement internal endpoints for retrieving replication events.
- [ ] 5.5 Ensure Followers do not accept client writes.

## 6. Follower Synchronization and Recovery

- [ ] 6.1 Implement follower pull-based synchronization over HTTP.
- [ ] 6.2 Retrieve events in ascending offset order.
- [ ] 6.3 Apply events idempotently.
- [ ] 6.4 Persist the applied offset with the corresponding record update.
- [ ] 6.5 Resume synchronization from the last applied offset after restart.
- [ ] 6.6 Handle temporary Leader unavailability and retry synchronization.

## 7. Quorum Reads

- [ ] 7.1 Query all three replicas in parallel (R=3).
- [ ] 7.2 Return versioned record states from replicas.
- [ ] 7.3 Select the newest version at the Coordinator.
- [ ] 7.4 Handle tombstones and deleted records correctly.
- [ ] 7.5 Return an availability error if the required read quorum is unavailable.

## 8. Automated Testing

- [ ] 8.1 Test replica registration and validation.
- [ ] 8.2 Test Leader and Follower role enforcement.
- [ ] 8.3 Test log ordering and offset assignment.
- [ ] 8.4 Test atomic record and log persistence.
- [ ] 8.5 Test follower synchronization.
- [ ] 8.6 Test duplicate event delivery.
- [ ] 8.7 Test follower restart and offset recovery.
- [ ] 8.8 Test quorum version selection.
- [ ] 8.9 Test tombstone propagation.
- [ ] 8.10 Test Leader and Follower failures.
- [ ] 8.11 Run the complete existing and new test suites.

## 9. Benchmarking

- [ ] 9.1 Create a Milestone 3 YCSB workload using the existing binding.
- [ ] 9.2 Run the Milestone 2 baseline under documented conditions.
- [ ] 9.3 Run the Milestone 3 benchmark under equivalent conditions.
- [ ] 9.4 Record throughput, average latency, p95, and p99.
- [ ] 9.5 Compare the results and document replication overhead.

## 10. Documentation and Final Verification

- [ ] 10.1 Update the Milestone 3 architecture documentation.
- [ ] 10.2 Update requirements traceability.
- [ ] 10.3 Document replication behavior and failure limitations.
- [ ] 10.4 Document benchmark results.
- [ ] 10.5 Verify OpenAPI documentation.
- [ ] 10.6 Verify CI checks.
- [ ] 10.7 Review the final Milestone 3 implementation against the assignment.
