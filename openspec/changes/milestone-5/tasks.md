# Milestone 5 Tasks

## 1. Specification and Architecture

- [x] 1.1 Review the existing M2, M3, and M4 implementation.
- [x] 1.2 Review the M5 assignment requirements.
- [x] 1.3 Approve the M5 proposal and design.
- [x] 1.4 Create ADR-014 for latency-based autoscaling policy.
- [x] 1.5 Create ADR-015 for shard rebalancing and data migration.
- [x] 1.6 Create ADR-016 for operations agent autonomy boundaries.
- [x] 1.7 Define migration states and failure recovery behavior.
- [x] 1.8 Define local shard group provisioning architecture.
- [x] 1.9 Validate the OpenSpec change.

## 2. Dynamic Shard Group Management

- [x] 2.1 Extend the Shard Registry to support logical shard group lifecycle states.
- [x] 2.2 Introduce persistent shard membership metadata.
- [x] 2.3 Restore shard membership after Coordinator restart.
- [ ] 2.4 Support registration of additional logical shard groups.
- [x] 2.5 Validate complete Leader and Follower registration.
- [ ] 2.6 Implement shard group readiness checks.
- [ ] 2.7 Extend the Router to distinguish committed and target topology.
- [ ] 2.8 Add active logical shard group metrics.
- [ ] 2.9 Add unit and integration tests for dynamic membership.

## 3. Local Shard Group Provisioning

- [ ] 3.1 Define a provisioning interface independent of Docker.
- [ ] 3.2 Implement the local Docker provisioning adapter.
- [ ] 3.3 Support provisioning one Leader and two Followers.
- [ ] 3.4 Generate unique shard and replica identifiers.
- [ ] 3.5 Verify replica registration and health after provisioning.
- [ ] 3.6 Handle partial provisioning failures.
- [ ] 3.7 Document local provisioning prerequisites.
- [ ] 3.8 Add provisioning tests.

## 4. Shard Rebalancing and Data Migration

- [ ] 4.1 Define and persist migration job metadata.
- [ ] 4.2 Implement migration lifecycle state transitions.
- [ ] 4.3 Calculate keys whose owners change between ring topologies.
- [ ] 4.4 Implement a consistent source snapshot and replication watermark.
- [ ] 4.5 Implement version-preserving record state transfer.
- [ ] 4.6 Preserve deletion tombstones during migration.
- [ ] 4.7 Implement replication log catch-up after the snapshot watermark.
- [ ] 4.8 Implement a write barrier for the final migration phase.
- [ ] 4.9 Verify destination record states before routing cutover.
- [ ] 4.10 Commit the target topology after successful verification.
- [ ] 4.11 Handle migration interruption and retry.
- [ ] 4.12 Implement safe shard group evacuation.
- [ ] 4.13 Add tests for concurrent writes and deletes during migration.
- [ ] 4.14 Add migration failure and recovery integration tests.

## 5. Autoscaling Controller

- [ ] 5.1 Define configurable scaling thresholds.
- [ ] 5.2 Implement Prometheus p99 latency queries.
- [ ] 5.3 Implement the scale-up evaluation policy.
- [ ] 5.4 Implement the scale-down evaluation policy.
- [ ] 5.5 Implement observation windows.
- [ ] 5.6 Implement scaling cooldown.
- [ ] 5.7 Enforce minimum and maximum shard group limits.
- [ ] 5.8 Prevent overlapping scaling operations.
- [ ] 5.9 Integrate scale-up with shard provisioning and rebalancing.
- [ ] 5.10 Integrate scale-down with safe shard evacuation.
- [ ] 5.11 Expose scaling decisions and operation metrics.
- [ ] 5.12 Add autoscaling policy and integration tests.

## 6. Operations Agent

- [ ] 6.1 Define the operations agent input and output schemas.
- [ ] 6.2 Implement Prometheus metrics retrieval.
- [ ] 6.3 Implement active alert retrieval.
- [ ] 6.4 Implement cluster state analysis.
- [ ] 6.5 Detect sustained high and low latency.
- [ ] 6.6 Detect shard imbalance and unavailable replicas.
- [ ] 6.7 Detect replication lag and incomplete migrations.
- [ ] 6.8 Generate explainable recommendations.
- [ ] 6.9 Include supporting metrics and operational risks.
- [ ] 6.10 Ensure the agent cannot execute operational actions.
- [ ] 6.11 Add agent recommendation and authorization-boundary tests.

## 7. Health Checks and Build Version

- [ ] 7.1 Extend Coordinator health information.
- [ ] 7.2 Extend Shard health information.
- [ ] 7.3 Distinguish process health from logical group readiness.
- [ ] 7.4 Implement the version endpoint.
- [ ] 7.5 Expose application version and build identifier.
- [ ] 7.6 Update OpenAPI.
- [ ] 7.7 Add health and version tests.

## 8. Monitoring and Dashboard

- [ ] 8.1 Add active logical shard group metrics.
- [ ] 8.2 Add shard lifecycle metrics.
- [ ] 8.3 Add scaling decision and outcome metrics.
- [ ] 8.4 Add migration progress and duration metrics.
- [ ] 8.5 Add migration failure metrics.
- [ ] 8.6 Extend the Grafana dashboard.
- [ ] 8.7 Add relevant Prometheus alert rules.
- [ ] 8.8 Add metric and alert tests.

## 9. YCSB Benchmark and Evaluation

- [ ] 9.1 Review and reuse the existing M2 YCSB baseline.
- [ ] 9.2 Define the gradual load increase scenario.
- [ ] 9.3 Define the sudden load spike scenario.
- [ ] 9.4 Define the sustained high load scenario.
- [ ] 9.5 Record p50, p95, and p99 latency.
- [ ] 9.6 Record throughput and error rate.
- [ ] 9.7 Record scaling and provisioning behavior.
- [ ] 9.8 Record migration duration and final shard distribution.
- [ ] 9.9 Compare M5 results with M2 baseline.
- [ ] 9.10 Document benchmark methodology and results.

## 10. Documentation and Final Verification

- [ ] 10.1 Document the M5 architecture.
- [ ] 10.2 Document dynamic shard group management.
- [ ] 10.3 Document the autoscaling policy.
- [ ] 10.4 Document the migration algorithm and recovery behavior.
- [ ] 10.5 Document the operations agent and its limitations.
- [ ] 10.6 Document health checks and build version.
- [ ] 10.7 Document local provisioning and demonstration steps.
- [ ] 10.8 Update the root README.
- [ ] 10.9 Update the application README.
- [ ] 10.10 Record the AI architecture review and responses.
- [ ] 10.11 Run the complete automated test suite.
- [ ] 10.12 Run linting and formatting checks.
- [ ] 10.13 Validate OpenSpec and OpenAPI.
- [ ] 10.14 Run the complete local Docker demonstration.
- [ ] 10.15 Review the final implementation against all M5 requirements.
