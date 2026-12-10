# Milestone 5: Autoscaling, Shard Rebalancing, and Operations Agent

## Why

Milestones 2 and 3 introduced consistent-hash sharding and replicated logical shard groups. Milestone 4 added observability, failure detection, Prometheus metrics, Grafana dashboards, and an MCP interface.

However, the system still has a static shard topology. It cannot automatically react to sustained request latency, provision additional logical shard groups, or redistribute existing records when the topology changes.

Milestone 5 addresses these limitations by introducing latency-based autoscaling, safe shard rebalancing, and an operations agent that analyzes monitoring data and recommends operational actions.

The implementation must extend the existing Coordinator, Shard Registry, consistent hash ring, replication model, and monitoring stack without replacing their established responsibilities.

## What Changes

- Introduce dynamic logical shard group membership.
- Support provisioning and registration of additional shard groups.
- Implement persistent shard membership and lifecycle states.
- Implement data migration when consistent hash ring membership changes.
- Preserve record versions, deletion tombstones, and replication semantics during migration.
- Introduce a scaling controller driven by Prometheus p99 request latency.
- Define configurable scale-up and scale-down policies.
- Add cooldown and observation windows to prevent unstable scaling decisions.
- Implement safe shard group removal after data evacuation.
- Introduce an operations agent that analyzes metrics and alerts.
- Generate explainable operational recommendations.
- Extend cluster health information and expose application build version.
- Add YCSB benchmark scenarios for gradual load increase, sudden load spike, and sustained high load.
- Compare M5 performance with the existing M2 baseline.
- Add automated tests, architecture documentation, operational runbooks, and a reproducible local demonstration.

## Scope

### In Scope

- Dynamic logical shard group membership.
- Persistent cluster membership and shard lifecycle management.
- Local shard group provisioning through Docker.
- Latency-based autoscaling using Prometheus.
- Configurable scaling thresholds and observation windows.
- Safe data migration between logical shard groups.
- Migration state tracking and recovery behavior.
- Consistent hash ring updates.
- Record version and tombstone preservation.
- Replication-aware migration.
- Safe scale-down and shard evacuation.
- Read-only operations agent.
- Explainable scaling and rebalancing recommendations.
- Health checks and build version endpoint.
- YCSB performance evaluation.
- Regression tests for M2, M3, and M4 functionality.
- Documentation and local demonstration.

### Out of Scope

- Production AWS autoscaling deployment.
- Kubernetes or an external orchestration platform.
- Multi-Leader replication.
- Automatic Leader election or Follower promotion.
- Changes to the existing replication factor of three.
- Replacing SQLite with a distributed database.
- Replacing the existing replication log.
- Unrestricted autonomous operations by an AI agent.
- Automatic destructive actions without explicit authorization.
- External AI API dependency for basic operational decisions.
- Automatic deletion of persistent data without successful evacuation.

## Expected Outcome

The system will support multiple logical shard groups, automatically identify sustained high-latency conditions, provision additional shard groups, and redistribute records while preserving record versions and deletion semantics.

The operations agent will analyze cluster metrics and alerts and produce explainable recommendations without directly modifying cluster state.

The final implementation will demonstrate autoscaling and rebalancing under multiple YCSB workload scenarios and compare the results with the existing M2 baseline.

All required functionality must be reproducible in a local Docker-based environment.

The implementation must preserve existing M2, M3, and M4 behavior unless an explicitly approved M5 requirement changes it.
