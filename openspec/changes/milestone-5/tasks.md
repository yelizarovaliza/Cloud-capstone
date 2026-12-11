# Milestone 5 Tasks — Minimal Required Scope

## 1. Specification and Existing Architecture

- [x] 1.1 Review the M2, M3, and M4 implementation.
- [x] 1.2 Review the M5 assignment requirements.
- [x] 1.3 Define the M5 architecture and implementation boundaries.
- [ ] 1.4 Review and align the existing ADR-014, ADR-015, and ADR-016 with the minimal approved scope.
- [ ] 1.5 Validate the updated OpenSpec change.

## 2. Dynamic Shard Group Management

- [x] 2.1 Support persistent logical shard group membership.
- [x] 2.2 Restore shard membership after Coordinator restart.
- [x] 2.3 Support logical shard group lifecycle states.
- [x] 2.4 Support registration of additional logical shard groups.
- [x] 2.5 Validate Leader and Follower registration.
- [x] 2.6 Verify replica readiness before activating a group.
- [x] 2.7 Maintain committed and target routing topologies.
- [x] 2.8 Expose active logical shard group metrics.
- [x] 2.9 Cover dynamic membership with automated tests.

## 3. Local Shard Group Provisioning

- [x] 3.1 Define a provisioning interface independent of Docker.
- [x] 3.2 Implement the local Docker provisioning adapter.
- [x] 3.3 Provision one Leader and two Followers per group.
- [x] 3.4 Generate unique shard and replica identifiers.
- [x] 3.5 Verify replica registration and health.
- [x] 3.6 Handle partial provisioning failures.
- [x] 3.7 Document local provisioning prerequisites.
- [x] 3.8 Cover provisioning with automated tests.

## 4. Shard Rebalancing and Migration

- [x] 4.1 Persist migration job metadata and lifecycle state.
- [x] 4.2 Calculate records whose owners change between topologies.
- [x] 4.3 Capture a consistent source snapshot and replication watermark.
- [x] 4.4 Transfer record states while preserving versions.
- [x] 4.5 Preserve deletion tombstones.
- [x] 4.6 Catch up relevant replication events after the snapshot watermark.
- [x] 4.7 Apply the final migration write barrier.
- [x] 4.8 Verify destination state before routing cutover.
- [x] 4.9 Commit the target topology only after successful verification.
- [x] 4.10 Support migration interruption and retry.
- [x] 4.11 Support safe shard group evacuation.
- [x] 4.12 Run or maintain an end-to-end integration test covering migration, verification, topology commit, and failure safety.

## 5. p99-Based Autoscaling

- [x] 5.1 Add validated configuration for scale-up and scale-down p99 thresholds.
- [x] 5.2 Add configurable scale-up and scale-down observation windows.
- [ ] 5.3 Implement Prometheus p99 latency retrieval using the existing monitoring stack.
- [ ] 5.4 Implement scale-up evaluation and invoke the existing provisioning workflow.
- [ ] 5.5 Implement scale-down evaluation and invoke the existing evacuation workflow.
- [ ] 5.6 Enforce cooldown after scaling operations.
- [ ] 5.7 Enforce minimum and maximum active logical shard group limits.
- [ ] 5.8 Prevent overlapping scaling operations and unsafe concurrent migrations.
- [ ] 5.9 Handle missing or failed monitoring data without unsafe scaling decisions.
- [ ] 5.10 Add deterministic unit and integration tests for scaling policies and outcomes.

## 6. Read-Only Operations Agent

- [ ] 6.1 Define a minimal recommendation input and output schema.
- [ ] 6.2 Retrieve relevant Prometheus metrics and active alerts.
- [ ] 6.3 Read current shard group, replica, and migration state.
- [ ] 6.4 Detect sustained high and low p99 latency.
- [ ] 6.5 Detect unavailable replicas/groups and failed or incomplete migrations.
- [ ] 6.6 Return recommendations with action, reason, supporting evidence, expected benefit, and risks.
- [ ] 6.7 Verify that the agent cannot directly execute scaling or migration operations.
- [ ] 6.8 Add automated tests for recommendations and read-only boundaries.

## 7. Health and Build Version

- [ ] 7.1 Extend Coordinator health information with relevant readiness details.
- [x] 7.2 Expose Shard health information, including replica identity and readiness.
- [ ] 7.3 Verify process health and logical group readiness are represented distinctly.
- [ ] 7.4 Implement `GET /version` with application name, version, and build identifier.
- [ ] 7.5 Add endpoint tests.

## 8. Monitoring and Dashboard

- [x] 8.1 Reuse existing active logical shard group metrics.
- [x] 8.2 Reuse existing shard lifecycle metrics.
- [ ] 8.3 Add bounded-label scaling decision and operation outcome metrics.
- [ ] 8.4 Add the minimum required migration progress, duration, and failure metrics.
- [ ] 8.5 Extend the existing Grafana dashboard with scaling and migration information.
- [ ] 8.6 Add tests or verification for the new metrics.

## 9. YCSB Benchmark and Evaluation

- [x] 9.1 Reuse the existing YCSB binding and M2 baseline.
- [ ] 9.2 Execute the gradual load increase scenario.
- [ ] 9.3 Execute the sudden load spike scenario.
- [ ] 9.4 Execute the sustained high load scenario.
- [ ] 9.5 Record throughput, error rate, p50, p95, and p99 latency for each scenario.
- [ ] 9.6 Record active shard group count and scaling outcomes over time.
- [ ] 9.7 Record provisioning and migration duration where applicable.
- [ ] 9.8 Compare M5 results with the existing M2 baseline.

## 10. Documentation and Final Verification

- [ ] 10.1 Document the final M5 architecture and component responsibilities.
- [ ] 10.2 Document autoscaling configuration and p99-based policies.
- [ ] 10.3 Document migration integration, verification, and recovery behavior.
- [ ] 10.4 Document the Operations Agent inputs, recommendations, and read-only limitations.
- [ ] 10.5 Document health and version endpoints.
- [ ] 10.6 Document the additional metrics and Grafana dashboard.
- [ ] 10.7 Document YCSB scenarios, commands, and results.
- [ ] 10.8 Document local Docker prerequisites and demonstration steps.
- [ ] 10.9 Update the root README.
- [ ] 10.10 Run Ruff checks and the complete automated test suite.
- [ ] 10.11 Validate the OpenSpec change.
- [ ] 10.12 Verify that no M2, M3, or M4 regression was introduced.
