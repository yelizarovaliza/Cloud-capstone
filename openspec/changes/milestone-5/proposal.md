# Milestone 5: Minimal Production-Readiness Scope

## Why

Milestones 2–4 established the distributed key-value store, consistent-hash sharding, replication, observability, and operational interfaces.

Milestone 5 builds on that existing functionality. Dynamic shard group management, local Docker provisioning, shard lifecycle management, and the core snapshot-and-catch-up migration implementation have already been developed.

The remaining work is to connect these capabilities into a minimal, testable autoscaling workflow, provide read-only operational recommendations, expose sufficient health and build information, and demonstrate the behavior through repeatable benchmarks.

This change intentionally avoids reimplementing existing functionality or introducing infrastructure that is not required by the assignment.

## What Changes

- Verify and finalize the existing shard migration workflow, including safe topology commit after migration verification.
- Implement an autoscaling controller driven by Prometheus p99 request latency.
- Support scale-up and scale-down decisions using configurable thresholds and observation windows.
- Add cooldown, minimum and maximum shard group limits, and protection against overlapping scaling operations.
- Reuse the existing provisioning, lifecycle, registry, and migration services when executing scaling operations.
- Implement a deterministic, read-only Operations Agent that analyzes relevant metrics and alerts and produces explainable recommendations.
- Extend Coordinator health information and provide a build version endpoint.
- Reuse the existing Prometheus and Grafana infrastructure, adding only the metrics and dashboard information required to observe autoscaling and migration.
- Run three YCSB scenarios: gradual load increase, sudden load spike, and sustained high load.
- Compare the results with the existing M2 baseline.
- Update the M5 documentation and root README.

## Existing Functionality to Reuse

The following capabilities are considered existing implementation and must not be rebuilt:

- Persistent logical shard group registry and lifecycle states.
- Committed and target topology management.
- Local Docker provisioning of a Leader and two Followers.
- Replica registration and readiness checks.
- Snapshot-based data migration.
- Replication-log catch-up.
- Version and tombstone preservation.
- Migration verification and safe topology commit.
- Existing Prometheus metrics, Grafana dashboards, and alerting.
- Existing YCSB binding and M2 benchmark results.

Any remaining work in these areas is limited to integration verification, missing tests, or small corrections discovered during verification.

## Scope

### In Scope

- p99-based autoscaling.
- Configurable scale-up and scale-down thresholds.
- Observation windows and cooldown.
- Minimum and maximum logical shard group limits.
- Prevention of concurrent scaling and migration operations.
- Reuse of existing provisioning and migration services.
- Safe scale-down through the existing evacuation workflow.
- Deterministic read-only Operations Agent.
- Explainable operational recommendations.
- Coordinator and Shard health information.
- Application build version endpoint.
- Minimal additional Prometheus metrics.
- Extension of the existing Grafana dashboard.
- Three reproducible YCSB workload scenarios.
- Comparison with the existing M2 baseline.
- Automated tests and final documentation.

### Out of Scope

- AWS autoscaling deployment.
- Kubernetes or another orchestration platform.
- A new monitoring stack.
- CPU-based scaling.
- Automatic Leader election or Follower promotion.
- Changes to the replication factor.
- Replacement of SQLite or the replication log.
- Multi-Leader replication.
- External AI API integration.
- Autonomous execution of Operations Agent recommendations.
- A new migration algorithm or replacement of the existing migration implementation.
- Production-grade cloud deployment and infrastructure.

## Expected Outcome

The Coordinator will be able to react to sustained p99 latency conditions by requesting the provisioning or safe removal of a logical shard group.

Scaling decisions will respect configured thresholds, observation windows, cooldown, and group count limits. Scaling operations will reuse the existing provisioning and migration services.

The Operations Agent will provide read-only, explainable recommendations based on monitoring data and cluster state.

The system will expose sufficient health, version, scaling, and migration information to support local operation and demonstration.

Three YCSB scenarios will demonstrate the autoscaling behavior and provide measurable results for comparison with the existing M2 baseline.

All required functionality must be reproducible in the existing local Docker environment.

Existing M2, M3, and M4 behavior must remain compatible.
