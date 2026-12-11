import json
from pathlib import Path

from prometheus_client import generate_latest

from app.observability.metrics import (
    AUTOSCALING_DECISIONS,
    AUTOSCALING_OPERATION_OUTCOMES,
    REGISTRY,
)
from app.services.shard_migration_registry import (
    MigrationStatus,
    ShardMigrationRegistry,
)


def test_autoscaling_metrics_use_bounded_labels():
    AUTOSCALING_DECISIONS.labels(
        direction="scale_up",
        decision="triggered",
    ).inc()

    AUTOSCALING_OPERATION_OUTCOMES.labels(
        direction="scale_up",
        outcome="success",
    ).inc()

    metrics = generate_latest(REGISTRY).decode()

    assert "autoscaling_decisions_total" in metrics
    assert 'direction="scale_up"' in metrics
    assert 'decision="triggered"' in metrics

    assert "autoscaling_operation_outcomes_total" in metrics
    assert 'outcome="success"' in metrics


def test_migration_progress_and_status_metrics(tmp_path):
    registry = ShardMigrationRegistry(tmp_path / "migration-metrics.sqlite3")

    try:
        job = registry.create_job("source", "destination")
        registry.transition(job.migration_id, MigrationStatus.COPYING)

        registry.update_progress(
            migration_id=job.migration_id,
            last_processed_offset=25,
            records_processed=20,
            records_failed=0,
        )

        metrics = generate_latest(REGISTRY).decode()

        assert "shard_migration_jobs" in metrics
        assert 'status="COPYING"' in metrics
        assert "shard_migration_records_processed" in metrics
        assert "20.0" in metrics
    finally:
        registry.close()


def test_completed_migration_records_duration(tmp_path):
    registry = ShardMigrationRegistry(tmp_path / "completed-migration.sqlite3")

    try:
        job = registry.create_job("source", "destination")
        registry.transition(job.migration_id, MigrationStatus.COPYING)
        registry.transition(job.migration_id, MigrationStatus.CATCHING_UP)
        registry.transition(job.migration_id, MigrationStatus.VERIFYING)
        registry.set_verification_result(job.migration_id, True)
        registry.transition(job.migration_id, MigrationStatus.COMPLETED)

        metrics = generate_latest(REGISTRY).decode()

        assert "shard_migration_duration_seconds_count" in metrics
        assert 'outcome="completed"' in metrics
        assert 'status="COMPLETED"' in metrics
    finally:
        registry.close()


def test_failed_migration_increments_failure_metric(tmp_path):
    registry = ShardMigrationRegistry(tmp_path / "failed-migration.sqlite3")

    try:
        job = registry.create_job("source", "destination")
        registry.transition(
            job.migration_id,
            MigrationStatus.FAILED,
            error_message="Test failure",
        )

        metrics = generate_latest(REGISTRY).decode()

        assert "shard_migration_failures_total" in metrics
        assert "shard_migration_duration_seconds_count" in metrics
        assert 'outcome="failed"' in metrics
        assert 'status="FAILED"' in metrics
    finally:
        registry.close()


def test_migration_metric_labels_do_not_contain_migration_ids(tmp_path):
    registry = ShardMigrationRegistry(tmp_path / "bounded-labels.sqlite3")

    try:
        job = registry.create_job("source", "destination")
        registry.transition(job.migration_id, MigrationStatus.FAILED)

        metrics = generate_latest(REGISTRY).decode()

        assert job.migration_id not in metrics
    finally:
        registry.close()


def test_grafana_dashboard_contains_scaling_and_migration_panels():
    dashboard_path = (
        Path(__file__).resolve().parents[2]
        / "monitoring"
        / "grafana"
        / "dashboards"
        / "cloud-capstone-overview.json"
    )

    dashboard = json.loads(dashboard_path.read_text(encoding="utf-8"))
    panels = dashboard["panels"]

    panel_ids = {panel["id"] for panel in panels}
    panel_titles = {panel["title"] for panel in panels}

    assert {8, 9, 10, 11, 12, 13}.issubset(panel_ids)
    assert "Autoscaling Decisions" in panel_titles
    assert "Autoscaling Operation Outcomes" in panel_titles
    assert "Migration Jobs by Status" in panel_titles
    assert "Migration Records Processed" in panel_titles
    assert "Migration Duration (p95)" in panel_titles
    assert "Migration Failures (Last Hour)" in panel_titles
