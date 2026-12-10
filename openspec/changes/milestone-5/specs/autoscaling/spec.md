# Autoscaling

## Purpose

The system must automatically evaluate cluster performance and determine when additional logical shard groups should be provisioned or existing groups should be evacuated.

Autoscaling decisions MUST use p99 request latency as the primary scaling indicator.

## ADDED Requirements

### Requirement: Prometheus-Based Scaling Metrics

The scaling controller MUST retrieve p99 request latency from Prometheus.

The controller MUST also consider current logical shard group count, replica availability, and migration activity.

#### Scenario: Evaluate cluster latency

- WHEN the scaling controller evaluates cluster performance
- THEN it MUST retrieve the configured p99 latency measurement
- AND it MUST evaluate the current cluster topology.

### Requirement: Configurable Scale-Up Policy

The system MUST support a configurable upper latency threshold and observation duration.

#### Scenario: Sustained high latency

- WHEN p99 latency exceeds the configured upper threshold for the required observation duration
- AND the maximum shard group limit has not been reached
- AND no conflicting scaling operation is active
- THEN the controller MUST initiate a scale-up operation.

#### Scenario: Maximum shard group count reached

- WHEN p99 latency exceeds the upper threshold
- AND the maximum shard group count has been reached
- THEN the controller MUST NOT provision another group
- AND it MUST record the scaling limitation.

### Requirement: Configurable Scale-Down Policy

The system MUST support a configurable lower latency threshold and observation duration.

Scale-down MUST use a threshold lower than the scale-up threshold.

#### Scenario: Sustained low latency

- WHEN p99 latency remains below the configured lower threshold for the required observation duration
- AND the minimum shard group count will be preserved
- AND no conflicting migration or scaling operation is active
- THEN the controller MAY initiate a scale-down operation.

#### Scenario: Minimum shard group count reached

- WHEN the active group count is at its configured minimum
- THEN the controller MUST NOT remove another group.

### Requirement: Scaling Stability

The controller MUST implement a configurable cooldown period.

The controller MUST prevent overlapping scaling operations.

#### Scenario: Scaling cooldown

- WHEN a scaling operation has recently completed
- AND the cooldown period has not expired
- THEN the controller MUST NOT initiate another scaling operation.

#### Scenario: Migration already active

- WHEN a conflicting migration is in progress
- THEN the controller MUST defer the new scaling operation.

### Requirement: Scale-Up Provisioning

A scale-up operation MUST provision a complete logical shard group.

The new group MUST contain one Leader and two Followers.

The group MUST pass registration and health checks before participating in rebalancing.

#### Scenario: New group becomes ready

- WHEN all required replicas are registered and healthy
- THEN the group MUST become eligible for the target routing topology.

#### Scenario: Incomplete provisioning

- WHEN one or more required replicas fail to register or become healthy
- THEN the group MUST NOT become an active routing destination
- AND the provisioning failure MUST be recorded.

### Requirement: Safe Scale-Down

Scale-down MUST evacuate all records owned by the selected group before stopping its replicas.

#### Scenario: Successful evacuation

- WHEN all records have been migrated and verified
- THEN the system MAY remove the group from the committed topology
- AND stop its physical replicas.

#### Scenario: Failed evacuation

- WHEN data evacuation fails
- THEN the source group MUST remain available
- AND the system MUST NOT delete its data.

### Requirement: Scaling Observability

The system MUST expose scaling decisions and operation outcomes through application metrics or structured logs.

#### Scenario: Inspect scaling operation

- WHEN an operator inspects scaling activity
- THEN the operator MUST be able to determine the decision, reason, and outcome.
