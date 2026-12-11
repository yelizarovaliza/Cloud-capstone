import pytest

from app.services.shard_migration_registry import (
    InvalidMigrationProgressError,
    InvalidMigrationTransitionError,
    MigrationNotFoundError,
    MigrationStatus,
    ShardMigrationRegistry,
)


@pytest.fixture
def registry(tmp_path):
    instance = ShardMigrationRegistry(
        tmp_path / "migrations.sqlite3",
    )
    yield instance
    instance.close()


def create_job(registry):
    return registry.create_job(
        source_shard_id="shard-source",
        destination_shard_id="shard-destination",
    )


def test_create_job_persists_pending_metadata(registry):
    job = create_job(registry)

    assert job.migration_id
    assert job.source_shard_id == "shard-source"
    assert job.destination_shard_id == "shard-destination"
    assert job.status == MigrationStatus.PENDING
    assert job.snapshot_offset is None
    assert job.last_processed_offset == 0
    assert job.records_processed == 0
    assert job.records_failed == 0
    assert job.verification_passed is False


def test_create_job_rejects_same_source_and_destination(registry):
    with pytest.raises(ValueError):
        registry.create_job("shard-a", "shard-a")


def test_create_job_rejects_empty_shard_ids(registry):
    with pytest.raises(ValueError):
        registry.create_job("", "shard-b")


def test_job_survives_registry_restart(tmp_path):
    database_path = tmp_path / "migrations.sqlite3"

    first_registry = ShardMigrationRegistry(database_path)
    job = first_registry.create_job("shard-a", "shard-b")
    first_registry.close()

    second_registry = ShardMigrationRegistry(database_path)
    restored = second_registry.get_job(job.migration_id)

    assert restored is not None
    assert restored.migration_id == job.migration_id
    assert restored.status == MigrationStatus.PENDING

    second_registry.close()


def test_list_jobs_can_filter_by_status(registry):
    pending = create_job(registry)
    copying = create_job(registry)

    registry.transition(copying.migration_id, MigrationStatus.COPYING)

    assert len(registry.list_jobs()) == 2
    assert [
        job.migration_id for job in registry.list_jobs(MigrationStatus.PENDING)
    ] == [pending.migration_id]


def test_migration_lifecycle_transitions(registry):
    job = create_job(registry)

    assert (
        registry.transition(
            job.migration_id,
            MigrationStatus.COPYING,
        ).status
        == MigrationStatus.COPYING
    )

    assert (
        registry.transition(
            job.migration_id,
            MigrationStatus.CATCHING_UP,
        ).status
        == MigrationStatus.CATCHING_UP
    )

    assert (
        registry.transition(
            job.migration_id,
            MigrationStatus.VERIFYING,
        ).status
        == MigrationStatus.VERIFYING
    )


def test_invalid_migration_transition_is_rejected(registry):
    job = create_job(registry)

    with pytest.raises(InvalidMigrationTransitionError):
        registry.transition(
            job.migration_id,
            MigrationStatus.COMPLETED,
        )


def test_unknown_migration_is_rejected(registry):
    with pytest.raises(MigrationNotFoundError):
        registry.transition("unknown", MigrationStatus.COPYING)


def test_snapshot_watermark_is_persisted(registry):
    job = create_job(registry)
    registry.transition(job.migration_id, MigrationStatus.COPYING)

    updated = registry.set_snapshot_offset(job.migration_id, 25)

    assert updated.snapshot_offset == 25


def test_snapshot_watermark_cannot_change(registry):
    job = create_job(registry)
    registry.transition(job.migration_id, MigrationStatus.COPYING)
    registry.set_snapshot_offset(job.migration_id, 25)

    with pytest.raises(InvalidMigrationProgressError):
        registry.set_snapshot_offset(job.migration_id, 30)


def test_snapshot_watermark_cannot_be_set_outside_copying(registry):
    job = create_job(registry)

    with pytest.raises(InvalidMigrationTransitionError):
        registry.set_snapshot_offset(job.migration_id, 10)


def test_progress_is_persisted(registry):
    job = create_job(registry)
    registry.transition(job.migration_id, MigrationStatus.COPYING)

    updated = registry.update_progress(
        job.migration_id,
        last_processed_offset=12,
        records_processed=8,
        records_failed=1,
    )

    assert updated.last_processed_offset == 12
    assert updated.records_processed == 8
    assert updated.records_failed == 1


def test_progress_cannot_move_backwards(registry):
    job = create_job(registry)
    registry.transition(job.migration_id, MigrationStatus.COPYING)
    registry.update_progress(job.migration_id, 12, 8, 1)

    with pytest.raises(InvalidMigrationProgressError):
        registry.update_progress(job.migration_id, 10, 7, 1)


def test_progress_cannot_be_updated_outside_copying_or_catching_up(registry):
    job = create_job(registry)

    with pytest.raises(InvalidMigrationTransitionError):
        registry.update_progress(job.migration_id, 1, 1)


def test_completed_requires_successful_verification(registry):
    job = create_job(registry)
    registry.transition(job.migration_id, MigrationStatus.COPYING)
    registry.transition(job.migration_id, MigrationStatus.CATCHING_UP)
    registry.transition(job.migration_id, MigrationStatus.VERIFYING)

    with pytest.raises(InvalidMigrationTransitionError):
        registry.transition(job.migration_id, MigrationStatus.COMPLETED)


def test_successful_verification_allows_completion(registry):
    job = create_job(registry)
    registry.transition(job.migration_id, MigrationStatus.COPYING)
    registry.transition(job.migration_id, MigrationStatus.CATCHING_UP)
    registry.transition(job.migration_id, MigrationStatus.VERIFYING)
    registry.set_verification_result(job.migration_id, True)

    completed = registry.transition(
        job.migration_id,
        MigrationStatus.COMPLETED,
    )

    assert completed.status == MigrationStatus.COMPLETED
    assert completed.verification_passed is True
    assert completed.completed_at is not None


def test_failed_migration_can_be_retried(registry):
    job = create_job(registry)
    registry.transition(
        job.migration_id,
        MigrationStatus.FAILED,
        error_message="Temporary source failure",
    )

    retried = registry.transition(
        job.migration_id,
        MigrationStatus.COPYING,
    )

    assert retried.status == MigrationStatus.COPYING


def test_failed_migration_retry_resets_previous_attempt_state(registry):
    job = create_job(registry)

    registry.transition(job.migration_id, MigrationStatus.COPYING)
    registry.set_snapshot_offset(job.migration_id, 25)
    registry.update_progress(
        job.migration_id,
        last_processed_offset=20,
        records_processed=15,
        records_failed=2,
    )
    registry.transition(
        job.migration_id,
        MigrationStatus.FAILED,
        error_message="Temporary failure",
    )

    retried = registry.transition(
        job.migration_id,
        MigrationStatus.COPYING,
    )

    assert retried.status == MigrationStatus.COPYING
    assert retried.snapshot_offset is None
    assert retried.last_processed_offset == 0
    assert retried.records_processed == 0
    assert retried.records_failed == 0
    assert retried.verification_passed is False
    assert retried.error_message is None
    assert retried.completed_at is None


def test_completed_migration_is_terminal(registry):
    job = create_job(registry)
    registry.transition(job.migration_id, MigrationStatus.COPYING)
    registry.transition(job.migration_id, MigrationStatus.CATCHING_UP)
    registry.transition(job.migration_id, MigrationStatus.VERIFYING)
    registry.set_verification_result(job.migration_id, True)
    registry.transition(job.migration_id, MigrationStatus.COMPLETED)

    with pytest.raises(InvalidMigrationTransitionError):
        registry.transition(job.migration_id, MigrationStatus.COPYING)


def test_interrupted_migration_can_be_retried_after_registry_restart(tmp_path):
    database_path = tmp_path / "migrations.sqlite3"

    first_registry = ShardMigrationRegistry(database_path)
    job = first_registry.create_job("shard-a", "shard-b")

    first_registry.transition(job.migration_id, MigrationStatus.COPYING)
    first_registry.set_snapshot_offset(job.migration_id, 10)
    first_registry.update_progress(
        job.migration_id,
        last_processed_offset=15,
        records_processed=4,
    )
    first_registry.close()

    second_registry = ShardMigrationRegistry(database_path)

    interrupted = second_registry.get_job(job.migration_id)

    assert interrupted.status == MigrationStatus.COPYING
    assert interrupted.snapshot_offset == 10
    assert interrupted.last_processed_offset == 15
    assert interrupted.records_processed == 4

    second_registry.transition(
        job.migration_id,
        MigrationStatus.FAILED,
        error_message="Coordinator restarted during migration.",
    )

    retried = second_registry.transition(
        job.migration_id,
        MigrationStatus.COPYING,
    )

    assert retried.status == MigrationStatus.COPYING
    assert retried.snapshot_offset is None
    assert retried.last_processed_offset == 0
    assert retried.records_processed == 0
    assert retried.verification_passed is False
    assert retried.error_message is None

    second_registry.close()
