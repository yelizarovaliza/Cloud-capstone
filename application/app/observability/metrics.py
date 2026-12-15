
import time

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    make_asgi_app,
)
from starlette.requests import Request

REGISTRY = CollectorRegistry()

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "Total HTTP requests.",
    ["service", "method", "route", "status_code"],
    registry=REGISTRY,
)

HTTP_ERRORS = Counter(
    "http_request_errors_total",
    "Total HTTP requests resulting in 4xx or 5xx responses.",
    ["service", "method", "route", "status_code"],
    registry=REGISTRY,
)

HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ["service", "method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=REGISTRY,
)

CACHE_HITS = Counter(
    "record_cache_hits_total",
    "Total record cache hits.",
    registry=REGISTRY,
)

CACHE_MISSES = Counter(
    "record_cache_misses_total",
    "Total record cache misses.",
    registry=REGISTRY,
)

CACHE_ERRORS = Counter(
    "record_cache_errors_total",
    "Total record cache errors.",
    registry=REGISTRY,
)

CACHE_OPERATIONS = Counter(
    "record_cache_operations_total",
    "Total record cache operations by operation type.",
    ["operation"],
    registry=REGISTRY,
)

REPLICATION_LAG = Gauge(
    "replication_lag_events",
    "Number of Leader replication events not yet applied by a Follower.",
    ["shard_id", "replica_id"],
    registry=REGISTRY,
)

SHARD_REPLICA_COUNT = Gauge(
    "shard_replica_count",
    "Number of registered replicas per logical shard and role.",
    ["shard_id", "role"],
    registry=REGISTRY,
)

ACTIVE_SHARD_GROUP_COUNT = Gauge(
    "active_shard_group_count",
    "Number of active logical shard groups.",
    registry=REGISTRY,
)

SHARD_GROUP_LIFECYCLE_COUNT = Gauge(
    "shard_group_lifecycle_count",
    "Number of logical shard groups per lifecycle state.",
    ["state"],
    registry=REGISTRY,
)

AUTOSCALING_DECISIONS = Counter(
    "autoscaling_decisions_total",
    "Autoscaling decisions made by direction and decision.",
    ["direction", "decision"],
    registry=REGISTRY,
)

AUTOSCALING_OPERATION_OUTCOMES = Counter(
    "autoscaling_operation_outcomes_total",
    "Autoscaling operation outcomes by direction.",
    ["direction", "outcome"],
    registry=REGISTRY,
)

MIGRATION_JOBS = Gauge(
    "shard_migration_jobs",
    "Number of migration jobs by lifecycle status.",
    ["status"],
    registry=REGISTRY,
)

MIGRATION_RECORDS_PROCESSED = Gauge(
    "shard_migration_records_processed",
    "Total processed records across migration jobs by status.",
    ["status"],
    registry=REGISTRY,
)

MIGRATION_DURATION = Histogram(
    "shard_migration_duration_seconds",
    "Duration of completed and failed migrations.",
    ["outcome"],
    buckets=(1, 5, 10, 30, 60, 120, 300, 600, 1800, 3600),
    registry=REGISTRY,
)

MIGRATION_FAILURES = Counter(
    "shard_migration_failures_total",
    "Total number of migrations that entered the FAILED state.",
    registry=REGISTRY,
)


def install_metrics(app, service: str) -> None:
    """Install HTTP metrics middleware and expose the Prometheus endpoint."""

    @app.middleware("http")
    async def collect_request_metrics(request: Request, call_next):
        if request.url.path.rstrip("/") == "/metrics":
            return await call_next(request)

        started_at = time.perf_counter()
        status_code = 500

        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            duration = time.perf_counter() - started_at
            route = request.scope.get("route")
            route_name = getattr(route, "path", "unmatched")

            labels = {
                "service": service,
                "method": request.method,
                "route": route_name,
                "status_code": str(status_code),
            }

            HTTP_REQUESTS.labels(**labels).inc()

            if status_code >= 400:
                HTTP_ERRORS.labels(**labels).inc()

            HTTP_REQUEST_DURATION.labels(
                service=service,
                method=request.method,
                route=route_name,
            ).observe(duration)

    app.mount("/metrics", make_asgi_app(registry=REGISTRY))
