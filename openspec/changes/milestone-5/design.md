# Design: Milestone 5

## 1. Existing Architecture

The current system consists of:

- A FastAPI Coordinator exposing the public key-value API.
- A consistent hash ring used for logical shard selection.
- A SQLite-backed persistent Shard Registry.
- Logical shard groups with one Leader and two Followers.
- SQLite storage on each physical replica.
- An append-only replication log maintained by each Leader.
- Pull-based asynchronous Follower synchronization.
- Prometheus metrics collection.
- Grafana dashboards and alert rules.
- An MCP server with explicit authorization.

Milestone 5 extends this architecture without replacing the existing public API, replication model, record versioning, or monitoring stack.

The main architectural change is the introduction of dynamic logical shard group membership and a controlled data migration mechanism.

## 2. Logical Shard Group Management

A logical shard group remains the unit of partitioning and routing.

Each group MUST contain:

- One Leader.
- Two Followers.
- Three unique replica registrations.
- Independent persistent storage for each physical replica.

The replication factor remains three.

The Coordinator will maintain logical shard group membership and lifecycle information.

Proposed lifecycle states:

- PROVISIONING: physical replicas are being created.
- INITIALIZING: replicas are registering and becoming healthy.
- ACTIVE: the group is available for normal routing.
- REBALANCING: data migration involving the group is in progress.
- DRAINING: the group is being removed after data evacuation.
- UNAVAILABLE: the group cannot satisfy its required availability conditions.

Membership and lifecycle state are stored in SQLite and restored when the
Coordinator starts. `SHARD_REGISTRY_DB_PATH` selects the database file; the
Docker Compose Coordinator mounts it on the persistent `coordinator_data`
volume. A group can transition to ACTIVE only after one Leader and two
Followers are registered. Health-based readiness and committed-topology
filtering remain separate follow-up work.

## 3. Dynamic Provisioning

A new logical shard group must be provisioned as a complete group.

The provisioning sequence is:

1. Request creation of a new logical shard group.
2. Allocate a unique shard ID.
3. Start one Leader and two Followers.
4. Register all three replicas with the Coordinator.
5. Verify the expected replica roles and registrations.
6. Verify health of all replicas.
7. Mark the group ready for rebalancing.
8. Include it in the target routing topology.

A partially initialized group MUST NOT receive ordinary client traffic.

The local implementation will use Docker-based provisioning.

The provisioning mechanism must be isolated behind an interface so that the scaling policy does not depend directly on Docker-specific commands.

Docker provisioning is a local demonstration mechanism, not a claim of production cloud autoscaling.

## 4. Consistent Hash Ring and Routing

The existing SHA-256 consistent hash implementation and 128 virtual nodes per logical shard are retained.

The routing system must distinguish:

- Current committed ring: used for normal client requests.
- Target ring: represents the desired topology after a membership change.

The target ring is calculated when a shard group is added or removed.

A ring change MUST NOT immediately redirect requests to a destination that does not yet contain the required data.

The committed ring is updated only after the corresponding migration has been successfully completed and verified.

The router must use the committed topology while migration is in progress.

## 5. Shard Rebalancing

### 5.1. Migration Job

Each topology change creates a migration job.

The job must record:

- Unique migration ID.
- Source shard group.
- Destination shard group.
- Migration status.
- Snapshot replication offset.
- Last processed offset.
- Number of processed records.
- Number of failed records.
- Start and completion timestamps.
- Verification result.

Proposed migration states:

- PENDING
- COPYING
- CATCHING_UP
- VERIFYING
- COMPLETED
- FAILED

Migration state must be persisted so that its status can be inspected after a Coordinator restart.

### 5.2. Migration Protocol

Migration will use a snapshot-and-catch-up approach based on the existing Leader replication log.

The sequence is:

1. Calculate which keys change owners between the current and target rings.
2. Create a migration job for the affected source and destination groups.
3. Record a consistent source snapshot and its replication log high-watermark.
4. Copy the affected record states to the destination.
5. Preserve record versions and deletion tombstones.
6. Continue processing source replication events after the snapshot watermark.
7. Enter a short write barrier for the keys being transferred.
8. Catch up all remaining relevant events.
9. Verify the destination state against the source state at the migration boundary.
10. Commit the new routing topology.
11. Release the write barrier.
12. Mark the migration job COMPLETED.

The write barrier must be limited to affected keys or migration partitions rather than unnecessarily stopping the entire cluster.

The implementation must define how requests encountering the barrier are handled. They must not silently lose writes or report success before the operation is safely accepted.

### 5.3. Version and Tombstone Preservation

Migration MUST preserve:

- Record values.
- Record versions.
- Deletion tombstones.
- Version comparison semantics.
- Relevant replication ordering information.

A stale record MUST NOT overwrite a newer destination state.

A deleted record MUST NOT be resurrected by an older snapshot or replication event.

The migration implementation must reuse the existing LWW version comparison behavior.

### 5.4. Failure and Recovery

If migration fails:

- The migration job must remain inspectable.
- The current committed routing topology must remain valid.
- The source data must not be deleted.
- An incomplete destination must not become the committed owner.
- The migration must be retryable or explicitly marked for operator intervention.

The system must not automatically remove the source group after an unsuccessful migration.

### 5.5. Scale-Down

Scale-down requires a complete evacuation of the selected shard group.

The sequence is:

1. Select an eligible group.
2. Mark it DRAINING.
3. Exclude it from the target topology.
4. Migrate its data to remaining groups.
5. Verify the destination state.
6. Commit the new ring.
7. Confirm that the group no longer owns records.
8. Stop its physical replicas.
9. Retain enough migration metadata for operational inspection.

A group must never be removed while it remains the only available owner of records.

## 6. Autoscaling Architecture

A scaling controller will periodically evaluate cluster performance using Prometheus.

The primary scaling indicator is p99 request latency.

The controller will evaluate:

- Current p99 latency.
- Configured scale-up threshold.
- Configured scale-down threshold.
- Observation duration.
- Current number of active logical shard groups.
- Minimum and maximum group limits.
- Current migration activity.
- Cooldown state.

The controller must distinguish a scaling recommendation from an executed scaling operation.

### 6.1. Scale-Up

Scale-up is considered when p99 latency remains above the configured upper threshold for the required observation window.

The controller must:

1. Verify that the maximum group limit has not been reached.
2. Verify that no conflicting scaling operation is active.
3. Request provisioning of a new group.
4. Wait for all three replicas to become healthy.
5. Initiate rebalancing.
6. Record the scaling result.

### 6.2. Scale-Down

Scale-down is considered when p99 latency remains below the configured lower threshold for the required observation window.

The controller must additionally verify:

- The minimum group count will be preserved.
- No migration is already active.
- The selected group can be evacuated safely.
- The cluster has sufficient remaining capacity.

Scale-down must use the migration and evacuation protocol.

### 6.3. Stability Controls

The controller must implement:

- Separate upper and lower thresholds.
- Configurable observation windows.
- Configurable cooldown.
- Minimum and maximum shard group counts.
- Protection against overlapping scaling operations.
- Protection against scale-down during an incomplete migration.

Scaling thresholds must be configurable through application settings.

### 6.4. Local Provisioning Boundary

The scaling policy must be independent of the local Docker provisioning implementation.

The local provisioning adapter will run in the development environment and interact with the Docker Engine to manage the predefined shard group services.

The implementation must document the local provisioning prerequisites and security implications of Docker Engine access.

## 7. Operations Agent

The operations agent will provide operational analysis using existing Prometheus metrics and alerts.

It will be implemented as a deterministic, policy-based component.

The agent will analyze:

- p99 request latency.
- Request throughput.
- Request error rate.
- Active logical shard group count.
- Replica availability.
- Replication lag.
- Migration status.
- Active monitoring alerts.

The agent must recognize at least the following situations:

1. Sustained high latency.
2. Sustained low latency.
3. Uneven shard distribution or a relevant imbalance condition.
4. Unavailable replicas or logical shard groups.
5. Excessive replication lag.
6. Incomplete or failed migrations.

Each recommendation must contain:

- Recommended action.
- Explanation.
- Supporting metrics.
- Relevant alerts.
- Current cluster state.
- Expected operational benefit.
- Potential risks.

The agent must not directly execute scaling, migration, or destructive operations.

It must not treat untrusted stored record content as operational instructions.

The existing MCP authorization model must remain intact.

## 8. Health Checks and Build Version

The Coordinator and Shards already expose basic health endpoints.

Milestone 5 will extend health information to include relevant cluster readiness information.

The implementation will expose:

- GET /health
- GET /version

The version endpoint must provide:

- Application name.
- Application version.
- Build identifier.

Health and readiness information must distinguish a running process from a fully initialized logical shard group.

A group with incomplete replica registration must not be reported as fully ready.

## 9. Observability

The existing Prometheus and Grafana stack will be extended.

Additional metrics should cover:

- Active logical shard group count.
- Shard lifecycle states.
- Scaling decisions.
- Scaling operation outcomes.
- Current migration jobs.
- Migration duration.
- Records migrated.
- Migration failures.
- Migration progress.
- Autoscaling cooldown state.

Metrics must use bounded labels and avoid record keys, migration-specific unbounded identifiers, or other high-cardinality values as metric labels.

Migration-specific details belong in structured logs and operational APIs.

The Grafana dashboard will be extended to display scaling and migration activity.

## 10. Benchmarking

The existing YCSB binding and M2 baseline will be reused.

The benchmark must include:

1. Gradual load increase.
2. Sudden load spike.
3. Sustained high load.

For each scenario, record:

- Throughput.
- p50 latency.
- p95 latency.
- p99 latency.
- Error rate.
- Active shard group count.
- Scaling decisions.
- Provisioning duration.
- Migration duration.
- Final record distribution.

The final report must compare M5 results with the existing M2 baseline.

Benchmark configuration and workload parameters must be documented so that the measurements are reproducible.

## 11. Compatibility

The implementation must preserve:

- Existing public Coordinator API behavior.
- Existing M2 consistent hash key format.
- Existing virtual node configuration unless explicitly changed through an approved decision.
- Three replicas per logical shard group.
- Leader-only write behavior.
- Existing replication log semantics.
- Persisted Follower synchronization offsets.
- Record version and LWW comparison behavior.
- Deletion tombstones.
- M4 metrics, logs, alerts, and MCP authorization.

Any required storage schema changes must be backward-compatible or have an explicitly documented migration.

## 12. Verification

Verification must include:

- Dynamic shard group registration tests.
- Persistent membership recovery tests.
- Provisioning failure tests.
- Replica readiness tests.
- Consistent hash topology change tests.
- Snapshot migration tests.
- Concurrent write and delete migration tests.
- Replication event catch-up tests.
- Record version and tombstone preservation tests.
- Migration failure and retry tests.
- Routing cutover tests.
- Safe shard evacuation tests.
- Scale-up policy tests.
- Scale-down policy tests.
- Cooldown and threshold boundary tests.
- Maximum and minimum group limit tests.
- Operations agent recommendation tests.
- Health and version endpoint tests.
- Prometheus metric tests.
- YCSB benchmark scenarios.
- Regression tests for M2, M3, and M4.

## 13. Operational Limitations

The local implementation is intended to demonstrate the required distributed system behavior.

It does not claim production-grade cloud autoscaling, fault-tolerant orchestration, or unrestricted autonomous operations.

Automatic Leader election, multi-Leader replication, and automatic destructive agent actions remain outside scope.
