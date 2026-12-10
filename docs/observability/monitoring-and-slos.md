# Observability, Metrics, Alerts, and SLOs

## 1. Monitoring stack

The local monitoring stack consists of:

- Prometheus `prom/prometheus:v3.1.0`.
- Grafana `grafana/grafana:11.4.0`.
- Coordinator and three Shard metrics endpoints.

Prometheus scrapes targets every five seconds and evaluates alert rules
every five seconds.

## 2. Scrape targets

| Target | Metrics endpoint |
|---|---|
| Coordinator | `coordinator:8000/metrics` |
| Shard Leader | `shard-leader:8000/metrics` |
| Shard Follower 1 | `shard-follower-1:8000/metrics` |
| Shard Follower 2 | `shard-follower-2:8000/metrics` |

## 3. Dashboard

Grafana provisions the Prometheus datasource and the
`Cloud Capstone Overview` dashboard.

The dashboard contains these panels:

1. HTTP Requests per Second.
2. HTTP Errors per Second.
3. HTTP Request Latency p95.
4. HTTP Request Latency p99.
5. Replication Lag (Events).
6. Registered Replicas by Role.
7. Prometheus Target Health.

The dashboard refresh interval is five seconds.

## 4. Metrics used by the dashboard

| Metric | Purpose |
|---|---|
| `http_requests_total` | HTTP request count |
| `http_request_errors_total` | HTTP error count |
| `http_request_duration_seconds_bucket` | Request latency histogram |
| `replication_lag_events` | Number of unapplied replication events |
| `shard_replica_count` | Registered replicas grouped by shard and role |
| `up` | Prometheus scrape target health |

The dashboard derives request rates and latency percentiles from the
corresponding counters and histogram buckets.

## 5. Alert rules

| Alert | Condition | Duration |
|---|---|---|
| `NodeUnavailable` | `up == 0` | 15 seconds |
| `HighP99Latency` | p99 HTTP latency exceeds 1 second | 5 minutes |
| `HighReplicationLag` | `replication_lag_events > 5` | 2 minutes |

The node availability threshold corresponds to three missed scrape intervals
at a five-second scrape interval.

Replication lag is measured as a count of unapplied events, not elapsed time.

The alert rules are tested using `monitoring/prometheus-alert-tests.yml`.

## 6. SLO targets

The M4 design uses the following provisional targets:

- At least 99% successful-request availability over the measurement window.
- p99 request latency below 1000 ms under the documented benchmark workload.

These are target objectives, not claims of a production SLO measurement.
A valid SLO report requires a defined measurement window and representative
workload.

## 7. Structured logs and tracing

Application logging includes structured fields and trace identifiers.
Trace identifiers are propagated across Coordinator-to-Shard requests to
support request correlation.

## 8. Local verification

Start the monitoring stack from the repository root:

```powershell
docker compose up -d --build
```

Check Prometheus targets at:

`http://localhost:9090/targets`

Check the Grafana dashboard at:

`http://localhost:3000`

The Compose configuration sets the local Grafana admin credentials to
`admin` / `admin`. These credentials are for the local demonstration only
and must not be reused in a production deployment.

Run alert rule tests from the repository root:

```powershell
docker compose exec prometheus promtool test rules /etc/prometheus/alert-tests.yml
```

## 9. Limitations

The monitoring stack is local. The Compose configuration does not include
Alertmanager notification delivery. Alert rule evaluation and visibility
in Prometheus do not imply email, chat, or paging notifications.
