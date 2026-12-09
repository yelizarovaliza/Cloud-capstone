# Observability

## Purpose

The system must provide operational visibility into the Coordinator, Shards, replication progress, and request behavior.

## ADDED Requirements

### Requirement: Request Metrics

The system MUST collect request latency, throughput, and error rate for the Coordinator and Shards.

The system MUST make latency percentiles p50, p95, and p99 available.

#### Scenario: Observe Coordinator requests

- WHEN the Coordinator handles API requests
- THEN request latency, throughput, and error information MUST be recorded.

#### Scenario: Observe Shard requests

- WHEN a Shard handles internal or forwarded requests
- THEN request latency, throughput, and error information MUST be recorded.

### Requirement: Cluster Metrics

The monitoring system MUST expose information about node health, replication lag, and shard distribution.

#### Scenario: Observe node health

- WHEN a Coordinator or Shard is monitored
- THEN its health status MUST be available to the monitoring system.

#### Scenario: Observe replication lag

- WHEN a Follower has not applied all Leader events
- THEN the monitoring system MUST expose the difference between the Leader's latest offset and the Follower's applied offset.

#### Scenario: Observe shard distribution

- WHEN records are stored across logical shards
- THEN the monitoring system MUST expose a measurable distribution of records per shard.

### Requirement: Structured Logs

The Coordinator and Shards MUST produce structured logs for request processing.

Logs MUST include a trace ID that allows related operations to be correlated across services.

#### Scenario: Trace a distributed request

- WHEN a request passes from the Coordinator to a Shard
- THEN the same trace ID MUST be present in the related log entries.

### Requirement: Monitoring Dashboard

The project MUST provide a dashboard displaying cluster health, replication lag, shard distribution, and key request metrics.

#### Scenario: Inspect cluster status

- WHEN an operator opens the dashboard
- THEN the operator MUST be able to inspect node health and the required system metrics.

### Requirement: Alerting

The monitoring setup MUST define alerts for node unavailability, excessive p99 latency, and excessive replication lag.

Alert thresholds MUST be configurable.

#### Scenario: Detect unavailable node

- WHEN a monitored node fails the configured health-check threshold
- THEN a node-unavailable alert MUST be generated.

#### Scenario: Detect high latency

- WHEN p99 latency exceeds the configured threshold for the configured duration
- THEN a high-latency alert MUST be generated.

#### Scenario: Detect replication lag

- WHEN replication lag exceeds the configured threshold for the configured duration
- THEN a replication-lag alert MUST be generated.

### Requirement: Service-Level Objectives

The project MUST document measurable SLOs for the key-value store.

The SLO document MUST identify the measured indicator, target, measurement window, and exclusions.

#### Scenario: Review service objectives

- WHEN an operator reviews the service objectives
- THEN the target values and the method used to calculate them MUST be documented.
