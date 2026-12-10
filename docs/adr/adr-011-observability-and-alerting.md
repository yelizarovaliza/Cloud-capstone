# ADR-011: Observability, SLOs, and Alerting

- **Status:** Accepted
- **Date:** 2026-12-10
- **Milestone:** 4

## Context

Milestone 3 introduced a replicated key-value store with a Coordinator, logical shard groups, one Leader, and two Followers per group.

The system currently lacks centralized operational visibility into request performance, node health, replication progress, and shard distribution.

Milestone 4 requires measurable application metrics, structured logs with trace IDs, monitoring dashboards, and alerts for important failure conditions.

The monitoring solution should remain lightweight and suitable for local development and demonstration without introducing unnecessary cloud dependencies.

## Decision Drivers

- Measure request latency, throughput, and error rate.
- Distinguish Coordinator and Shard activity.
- Observe node health and replication lag.
- Visualize shard distribution and cluster health.
- Correlate requests across Coordinator and Shards using trace IDs.
- Detect important operational conditions through configurable alerts.
- Keep the monitoring stack reproducible in a local environment.

## Decision

We will use Prometheus for metrics collection and Grafana for dashboards and visualization.

### Application Metrics

The Coordinator and Shards will expose Prometheus-compatible metrics.

The required measurements are:

- Request latency, including p50, p95, and p99.
- Request throughput.
- Request error rate.
- Node health and availability.
- Replication lag.
- Shard distribution.

Metrics must distinguish Coordinator and Shard activity where applicable.

### Structured Logging and Tracing

Application logs will use structured fields.

Each incoming request will have a trace ID. The Coordinator will propagate the same trace ID to downstream Shard requests.

The trace ID will be included in relevant log entries to support request correlation.

### Dashboard

Grafana will provide a local monitoring dashboard containing:

- Coordinator and Shard health.
- Request latency percentiles.
- Request throughput and error rate.
- Replication lag.
- Shard distribution.

Prometheus will collect the application metrics used by the dashboard.

### Alerting

The initial alert conditions are:

- A Coordinator or Shard is unavailable for 15 seconds, corresponding to three consecutive failed health checks at a 5-second scrape interval.
- p99 request latency exceeds 1000 ms for five consecutive minutes.
- Replication lag exceeds five unapplied events for two consecutive minutes.

Replication lag is measured as the number of Leader replication events not yet applied by a Follower, rather than elapsed time.

Alert thresholds and evaluation durations must be configurable.

### Service-Level Objectives

The initial project targets are:

- Successful-request availability of at least 99% over the documented measurement window.
- p99 request latency below 1000 ms under the documented benchmark workload.

These values are provisional engineering targets, not guaranteed service levels.

They must be evaluated against benchmark results and documented with their measurement window, workload, and exclusions.

## Alternatives Considered

### AWS Cloud Monitoring Services

Managed cloud monitoring services could collect metrics and provide dashboards and alerts.

Not selected because the required M4 demonstration should remain reproducible locally and should not depend on AWS deployment.

### Grafana Without Prometheus

Grafana can visualize metrics from different data sources.

Not selected as a standalone collection solution because a separate metrics collection system is required.

### Logs-Only Monitoring

Operational conditions could be detected by analyzing application logs.

Not selected because structured metrics provide more reliable aggregation and percentile calculations for latency, throughput, and error rate.

## Consequences

### Positive

- Operational behavior becomes measurable.
- Coordinator and Shard activity can be analyzed separately.
- Replication lag and node failures become visible.
- Trace IDs simplify debugging distributed requests.
- Dashboards and alerts can be reproduced locally.

### Negative

- Monitoring introduces additional local services.
- Metrics collection and dashboard configuration require maintenance.
- High-cardinality labels may increase storage and memory usage.
- SLO measurements depend on the documented workload and measurement window.

## Scope

This decision applies to local Milestone 4 implementation and testing.

Cloud monitoring deployment, automated incident ticket creation, and external notification integrations are outside the required scope.
