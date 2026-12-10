# Milestone 4 Tasks

## 1. Specification and Architecture

- [x] 1.1 Review the existing M2 and M3 implementation before changing code.
- [x] 1.2 Approve the M4 proposal and design.
- [x] 1.3 Create ADR-011 for observability metrics, SLOs, and alert thresholds.
- [x] 1.4 Create ADR-012 for record versioning and LWW conflict resolution.
- [x] 1.5 Create ADR-013 for MCP tools, authorization, and agent autonomy boundaries.
- [x] 1.6 Validate the OpenSpec change.

## 2. Observability

- [x] 2.1 Select and configure the local metrics collection stack.
- [x] 2.2 Instrument Coordinator request latency, throughput, and error rate.
- [x] 2.3 Instrument Shard request latency, throughput, and error rate.
- [x] 2.4 Expose node health and replication lag metrics.
- [x] 2.5 Add a shard distribution metric.
- [x] 2.6 Add structured logging.
- [x] 2.7 Generate and propagate trace IDs across Coordinator-to-Shard requests.
- [x] 2.8 Configure the monitoring dashboard.
- [x] 2.9 Configure node-down, p99-latency, and replication-lag alerts.
- [x] 2.10 Add tests for metrics, logging, trace propagation, and alert conditions.

## 3. Failure Detection and Recovery

- [x] 3.1 Implement or expose health checks required for node monitoring.
- [x] 3.2 Detect unavailable Coordinator and Shard processes.
- [x] 3.3 Verify that node failure produces the expected alert.
- [x] 3.4 Verify that a Follower resumes synchronization after temporary Leader unavailability.
- [x] 3.5 Verify that the Follower resumes from its persisted replication offset.
- [x] 3.6 Document recovery behavior and limitations.
- [x] 3.7 Add failure detection and recovery integration tests.

## 4. Record Versioning and Conflict Resolution

- [x] 4.1 Define the record version representation.
- [x] 4.2 Implement deterministic version comparison.
- [x] 4.3 Keep record versions separate from replication log offsets.
- [x] 4.4 Apply LWW when competing record states are compared.
- [x] 4.5 Ensure DELETE tombstones participate in version comparison.
- [x] 4.6 Prevent stale record states from resurrecting deleted records.
- [x] 4.7 Preserve version information through replication.
- [x] 4.8 Add tests for newer and older versions, equal timestamps, tie-breaking, and tombstones.
- [x] 4.9 Add regression tests for existing M3 replication behavior.

## 5. MCP Server

- [ ] 5.1 Add an MCP server that communicates with the existing Coordinator API.
- [ ] 5.2 Implement the EXISTS tool with an input schema.
- [ ] 5.3 Implement the CREATE tool with an input schema.
- [ ] 5.4 Implement the READ tool with an input schema.
- [ ] 5.5 Implement the DELETE tool with an input schema.
- [ ] 5.6 Validate tool inputs and return predictable errors.
- [ ] 5.7 Implement authorization for read, write, and delete operations.
- [ ] 5.8 Ensure destructive operations are not implicitly authorized.
- [ ] 5.9 Treat stored record content as untrusted data.
- [ ] 5.10 Add MCP tool and authorization tests.
- [ ] 5.11 Verify the server using an MCP-compatible client.

## 6. Documentation and Final Verification

- [ ] 6.1 Update the M4 architecture documentation.
- [ ] 6.2 Document metrics, dashboards, alerts, and SLOs.
- [ ] 6.3 Document LWW versioning and conflict behavior.
- [ ] 6.4 Document MCP tools, schemas, authorization, and restrictions.
- [ ] 6.5 Document how to start and verify the M4 stack.
- [ ] 6.6 Update the repository README with M4 setup and demonstration steps.
- [ ] 6.7 Run the complete automated test suite.
- [ ] 6.8 Run the local end-to-end demonstration.
- [ ] 6.9 Record the AI architecture critique and responses to 2-3 recommendations.
- [ ] 6.10 Review the final implementation against all M4 requirements.
