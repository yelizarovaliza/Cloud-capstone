# Failure Detection and Recovery

## 1. Overview

Milestone 4 adds failure monitoring and verifies Follower recovery after temporary Leader unavailability.

The implementation uses:

- FastAPI health endpoints exposed by the Coordinator and each Shard.
- Prometheus for metrics collection and service availability monitoring.
- Prometheus alert rules for unavailable monitoring targets.
- Persistent replication offsets for Follower synchronization recovery.

Automatic Leader election is not implemented.

## 2. Health Checks and Failure Detection

The Coordinator and each Shard expose:

- `GET /health` - returns HTTP 200 and `{"status": "ok"}` when the process responds.
- `GET /metrics` - exposes Prometheus metrics.

Prometheus scrapes the Coordinator and all three Shard replicas every 5 seconds.

The Prometheus `up` metric indicates whether a target can be scraped:

- `up == 1` - the target is reachable.
- `up == 0` - the scrape failed.

The `NodeUnavailable` alert fires when a target remains unavailable for 15 seconds. Its rule is configured in `monitoring/prometheus-alerts.yml`.

## 3. Follower Recovery

Followers use pull-based asynchronous replication.

When the Leader becomes temporarily unavailable:

1. The Follower cannot retrieve new replication events.
2. Synchronization pauses and retries later.
3. The Follower retains its local SQLite data.
4. Its last successfully applied replication offset remains persisted.

When the Leader becomes available again:

1. The Follower reads its persisted applied offset.
2. It requests events after that offset.
3. It applies events in ascending offset order.
4. It continues synchronization until it catches up.

The `replication_lag_events` metric exposes the number of unapplied replication events for each Follower. A value of zero indicates that the Follower has caught up.

## 4. Recovery Limitations

The following limitations are intentional:

- There is no automatic Leader election or Follower promotion.

- There is no automatic Leader election or Follower promotion.
- Followers do not accept client writes.
- Writes depend on Leader availability.
- The system does not redirect writes to a Follower when the Leader is unavailable.
- An unavailable Shard can cause a client operation to fail with HTTP 503.
- Public quorum reads can fail with HTTP 503 when a required replica is unavailable.
- Prometheus alerts identify unavailable targets, but external notification delivery through Alertmanager is not configured.

These limitations preserve the existing M3 consistency and replication model.

## 5. Verification

### Health checks

The health endpoints were checked for the Coordinator, Leader, Follower 1, and Follower 2. All returned HTTP 200 with `{"status": "ok"}`.

### Node failure detection

A Follower was stopped using `docker compose stop shard-follower-2`.

Prometheus reported the corresponding Shard target as unavailable. The `NodeUnavailable` alert transitioned from `pending` to `firing`.

The Follower was restored using `docker compose start shard-follower-2`. Prometheus then reported the target as available again.

### Leader unavailability

The Leader was temporarily stopped and then restarted.

After recovery:

- The registered replica roles remained unchanged.
- No Follower was promoted to Leader.
- Followers resumed synchronization.
- The observed replication lag returned to zero.

### Automated tests

The following test modules cover health checks, distributed failure behavior, and Follower recovery:

- `application/tests/test_health.py`
- `application/tests/test_distributed_integration.py`
- `application/tests/test_follower_synchronization.py`

The tests verify health responses, unavailable Shard behavior, replication event ordering, recovery from a persisted offset, and retries after temporary Leader unavailability.

