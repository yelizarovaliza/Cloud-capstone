# ADR-014: Latency-Based Autoscaling Policy

- **Status:** Proposed
- **Date:** 2026-12-11
- **Milestone:** 5

## Context

Milestone 4 introduced Prometheus metrics for request latency, throughput, errors, replica availability, and replication lag.

The system currently uses a static logical shard group topology.

Milestone 5 requires automatic scaling based on p99 request latency rather than CPU utilization.

The scaling policy must avoid unstable decisions, unnecessary provisioning, and unsafe removal of stateful shard groups.

## Decision Drivers

- Use p99 request latency as the primary scaling indicator.
- Reuse existing Prometheus metrics.
- Support configurable thresholds.
- Prevent repeated scaling decisions during short-lived traffic changes.
- Preserve a minimum number of logical shard groups.
- Limit local resource consumption.
- Ensure scale-down cannot remove data before successful evacuation.
- Keep scaling policy independent of Docker-specific provisioning.

## Decision

We will implement a configurable, latency-based scaling controller.

### Scale-Up Policy

The initial proposed defaults are:

- Upper p99 threshold: 1000 ms.
- Observation window: 5 minutes.
- Maximum logical shard groups: 3.
- Cooldown: 5 minutes.

A scale-up operation may begin when p99 latency remains above the configured threshold throughout the observation window.

The controller must verify that the maximum group count has not been reached and no conflicting operation is active.

### Scale-Down Policy

The initial proposed defaults are:

- Lower p99 threshold: 500 ms.
- Observation window: 10 minutes.
- Minimum logical shard groups: 1.
- Cooldown: 5 minutes.

Scale-down is permitted only when the lower threshold remains satisfied throughout the observation window.

The controller must also verify that the selected group can be evacuated safely.

### Stability Controls

The controller will use:

- Separate upper and lower thresholds.
- Observation windows.
- Cooldown periods.
- Minimum and maximum group limits.
- A single active scaling operation at a time.

Thresholds and timing values must be configurable.

The controller must defer scaling when a conflicting migration is in progress.

### Provisioning Boundary

Scaling decisions will be separated from the provisioning implementation.

A local Docker provisioning adapter will manage physical replica processes.

The scaling controller will request provisioning through an abstraction rather than embedding Docker commands in the scaling policy.

### Scale-Down Safety

A shard group may only be stopped after all of its records have been migrated and verified.

Failed evacuation MUST leave the source group and its data intact.

## Alternatives Considered

### CPU-Based Autoscaling

Not selected because the assignment requires latency-based scaling.

### Immediate Threshold-Based Scaling

Not selected because short-lived traffic spikes can cause repeated provisioning and removal.

### Single Threshold for Both Directions

Not selected because it can cause oscillation near the threshold.

### Unrestricted Scaling

Not selected because local development has limited resources and the system requires explicit topology limits.

## Consequences

### Positive

- Scaling decisions use an observable application-level performance indicator.
- Existing Prometheus infrastructure is reused.
- The policy is configurable and testable.
- Hysteresis and cooldown reduce scaling instability.
- Scale-down preserves data through evacuation.

### Negative

- The controller must maintain observation and cooldown state.
- p99 latency measurements depend on sufficient request volume.
- Local Docker provisioning introduces environment-specific requirements.
- Scaling and rebalancing may take longer than the initial latency observation.

## Scope

This decision applies to local Milestone 5 implementation.

The initial values are configurable defaults and must be evaluated during benchmark testing.
