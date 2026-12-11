# Design: Milestone 5 Minimal Implementation

## 1. Design Principles

Milestone 5 extends the existing implementation instead of replacing it.

The implementation must:

- Reuse existing services and interfaces.
- Keep scaling policy independent of Docker-specific provisioning.
- Use p99 request latency as the primary scaling signal.
- Preserve the existing replication and migration semantics.
- Prevent unsafe topology changes.
- Keep the Operations Agent read-only.
- Reuse the existing Prometheus and Grafana stack.
- Remain reproducible in the local Docker environment.

The replication factor remains three: one Leader and two Followers per logical shard group.

## 2. Existing Architecture

The system already contains:

- FastAPI Coordinator.
- Consistent-hash routing.
- Persistent Shard Registry.
- Committed and target topology.
- Logical shard group lifecycle management.
- Local Docker provisioning adapter.
- Leader and Follower processes.
- SQLite storage and replication log.
- Snapshot-and-catch-up migration services.
- Migration state tracking.
- Prometheus metrics and alerts.
- Grafana dashboards.
- Existing YCSB binding and M2 baseline.

These components remain the foundation of M5.

The autoscaling controller must call existing provisioning and migration services instead of implementing another provisioning or migration mechanism.

## 3. Autoscaling Controller

### 3.1. Input Data

The controller periodically evaluates:

- Coordinator request p99 latency from Prometheus.
- Number of active logical shard groups.
- Configured minimum and maximum group counts.
- Current scaling cooldown.
- Current provisioning or migration activity.

Prometheus query failures or missing latency data must not trigger destructive scaling decisions.

### 3.2. Configuration

The following values must be configurable through application settings:

- Scale-up p99 threshold.
- Scale-down p99 threshold.
- Scale-up observation window.
- Scale-down observation window.
- Scaling evaluation interval.
- Cooldown duration.
- Minimum logical shard group count.
- Maximum logical shard group count.

The scale-up threshold must be greater than the scale-down threshold to provide hysteresis and reduce unnecessary topology changes.

Configuration must be validated. Invalid thresholds, observation windows, cooldown values, or group limits must not silently produce scaling actions.

### 3.3. Scale-Up Policy

Scale-up is eligible when:

1. p99 latency remains above the configured upper threshold for the complete scale-up observation window.
2. The current active group count is below the configured maximum.
3. No conflicting provisioning, migration, or scaling operation is active.
4. The cooldown has expired.
5. Required monitoring data is available.

When eligible, the controller must:

1. Request provisioning through the existing provisioning service.
2. Wait for the new logical group to register and become ready.
3. Use the existing migration workflow to transfer the affected records.
4. Commit the new topology only after migration verification succeeds.
5. Record the scaling outcome.

A newly provisioned group must not receive normal client traffic before it is ready and the corresponding topology change is committed.

### 3.4. Scale-Down Policy

Scale-down is eligible when:

1. p99 latency remains below the configured lower threshold for the complete scale-down observation window.
2. Removing a group does not violate the configured minimum group count.
3. No conflicting operation is active.
4. The cooldown has expired.
5. The selected group can be safely evacuated.

Scale-down must reuse the existing shard evacuation and migration workflow.

The source group must not be stopped or removed before migration verification and topology commit succeed.

If evacuation fails, the committed topology must remain valid and the source group must remain available.

### 3.5. Stability and Concurrency

The controller must implement:

- Separate scale-up and scale-down thresholds.
- Independent observation windows.
- Cooldown after a scaling operation.
- Minimum and maximum active group limits.
- A single active scaling operation at a time.
- Protection against starting scaling during an incompatible migration.
- Safe behavior when Prometheus data is unavailable.

A failed operation must not be reported as successful. The controller must preserve the current committed topology.

## 4. Existing Migration Workflow

The existing snapshot-and-catch-up migration implementation is reused.

The required workflow is:

1. Calculate the target topology.
2. Identify records whose ownership changes.
3. Capture the source snapshot and replication watermark.
4. Transfer record states while preserving versions and tombstones.
5. Catch up relevant replication events.
6. Apply the final write barrier.
7. Verify destination state.
8. Commit the target topology only after successful verification.
9. Release the write barrier.
10. Complete the migration job.

The migration implementation must remain retryable and must not expose an incomplete destination as the committed owner.

M5 work in this area is limited to verifying the complete workflow and correcting any missing integration or recovery behavior. A second migration implementation must not be introduced.

## 5. Operations Agent

The Operations Agent is a deterministic, policy-based component.

It must be read-only and must not directly provision, stop, migrate, or modify shard groups.

### 5.1. Inputs

The agent may use:

- p99 request latency.
- Request throughput and error rate when available.
- Active logical shard group count.
- Replica health information.
- Existing Prometheus alerts.
- Current migration and scaling operation state.

The implementation should reuse existing monitoring and cluster-state interfaces.

### 5.2. Recommendations

The agent must identify at least:

- Sustained high latency.
- Sustained low latency.
- Unavailable replicas or logical shard groups.
- Active or failed migration requiring attention.

Each recommendation must include:

- Recommended action.
- Short explanation.
- Supporting metrics or alerts.
- Relevant cluster state.
- Expected benefit.
- Potential risk.

Recommendations must distinguish between a suggested action and an operation that has actually been executed.

No external AI service is required.

## 6. Health and Version

The existing Shard health endpoint already exposes process and replica readiness information.

M5 must preserve this behavior and verify that the endpoint reports the relevant readiness state.

The Coordinator health endpoint must expose sufficient information to distinguish:

- Process availability.
- Storage readiness.
- Cluster or shard group readiness, where applicable.

The application must expose:

`GET /version`

The response must contain:

- Application name.
- Application version.
- Build identifier.

The version information must be obtained from application configuration or build metadata and must have a documented local fallback.

Health endpoints must not expose record values, credentials, or other sensitive information.

## 7. Observability

M5 must reuse the existing Prometheus and Grafana infrastructure.

Existing active-group and lifecycle metrics must be retained rather than duplicated.

Only the missing metrics required for M5 must be added, including:

- Scaling decisions by bounded outcome and direction labels.
- Scaling operation success or failure.
- Current scaling operation state, if needed.
- Migration progress or processed record count.
- Migration duration.
- Migration failure count.

Metric labels must remain bounded. Record keys, unique migration IDs, and other unbounded identifiers must not be used as metric labels.

Detailed migration identifiers and failure information belong in structured logs or existing operational interfaces.

The existing Grafana dashboard must be extended only where needed to display scaling and migration behavior.

## 8. YCSB Evaluation

The existing YCSB binding and M2 baseline must be reused.

No new YCSB client or duplicate baseline is required.

The following scenarios must be executed:

1. Gradual load increase.
2. Sudden load spike.
3. Sustained high load.

For each scenario, record:

- Throughput.
- p50 latency.
- p95 latency.
- p99 latency.
- Error rate.
- Active logical shard group count over time.
- Scaling decisions and outcomes.
- Provisioning and migration duration, where applicable.

The results must be compared with the existing M2 baseline.

Workload parameters, execution commands, and measurement limitations must be documented.

## 9. Testing

Required tests must cover:

- Scale-up threshold and observation window.
- Scale-down threshold and observation window.
- Hysteresis behavior.
- Cooldown.
- Minimum and maximum group limits.
- Prevention of overlapping scaling operations.
- Missing or failed Prometheus data.
- Provisioning failure.
- Migration failure and retry.
- Successful scale-up topology commit.
- Safe scale-down and evacuation.
- Operations Agent recommendations.
- Read-only Operations Agent behavior.
- Coordinator and Shard health responses.
- Version endpoint.
- New Prometheus metrics.
- Existing M2, M3, and M4 regression behavior.

Tests must use deterministic metric values and controlled service dependencies. They must not require a live AWS environment.

## 10. Compatibility and Operational Boundaries

The implementation must preserve:

- Existing public Coordinator API behavior.
- Existing consistent-hash key format and virtual-node configuration.
- Three replicas per logical shard group.
- Leader-only writes.
- Existing replication log ordering and synchronization behavior.
- Record version comparison and tombstones.
- Existing monitoring, alerting, and MCP authorization.

The local Docker provisioner is a demonstration adapter, not a production cloud autoscaler.

The Operations Agent is advisory only.

Automatic Leader election, Kubernetes orchestration, AWS deployment, and destructive autonomous operations remain out of scope.

## 11. Completion Criteria

Milestone 5 is complete when:

- The existing migration workflow is verified end to end.
- Autoscaling reacts to sustained p99 conditions and respects all safety limits.
- Scale-up provisions and safely integrates a new logical shard group.
- Scale-down evacuates a group before removing it from the committed topology.
- The Operations Agent returns explainable read-only recommendations.
- Health and version endpoints expose the required information.
- Scaling and migration behavior can be observed using the existing monitoring stack.
- All three YCSB scenarios have recorded results.
- Existing regression tests pass.
- Documentation describes configuration, operation, limitations, and local demonstration steps.
