import pytest

from app.services.migration_job_store import (
    InvalidMigrationTransitionError,
    MigrationJobStore,
    MigrationNotFoundError,
    MigrationProgressError,
    MigrationStatus,
)


@pytest.fixture
def store(tmp_path):
    return MigrationJobStore(tmp_path / "migrations.sqlite3")


def move_to_copying(store, migration_id):
    store.transition(
        migration_id,
        MigrationStatus.COPYING,
    )


def test_create_job_starts_in_pending_state(store):
    job = store.create_job("shard-source", "shard-destination")

    assert job.status == MigrationStatus.PENDING
    assert job.source_shard_id == "shard-source"
    assert job.destination_shard_id == "shard-destination"
    assert job.snapshot_offset is None
    assert job.last_processed_offset == 0
    assert job.processed_records == 0
    assert job.failed_records == 0
    assert job.completed_at is None
    assert job.verification_result is None


def test_create_job_rejects_empty_shard_ids(store):
    with pytest.raises(ValueError):
        store.create_job("", "shard-destination")

    with pytest.raises(ValueError):
        store.create_job("shard-source", "")


def test_create_job_rejects_same_source_and_destination(store):
    with pytest.raises(ValueError):
        store.create_job("shard-1", "shard-1")


def test_migration_job_survives_store_restart(tmp_path):
    database_path = tmp_path / "migrations.sqlite3"

    first_store = MigrationJobStore(database_path)
    created = first_store.create_job("shard-source", "shard-destination")

    second_store = MigrationJobStore(database_path)
    restored = second_store.get_job(created.migration_id)

    assert restored == created


def test_migration_state_transitions_follow_lifecycle(store):
    job = store.create_job("shard-source", "shard-destination")

    assert (
        store.transition(
            job.migration_id,
            MigrationStatus.COPYING,
        ).status
        == MigrationStatus.COPYING
    )

    assert (
        store.transition(
            job.migration_id,
            MigrationStatus.CATCHING_UP,
        ).status
        == MigrationStatus.CATCHING_UP
    )

    assert (
        store.transition(
            job.migration_id,
            MigrationStatus.VERIFYING,
        ).status
        == MigrationStatus.VERIFYING
    )

    completed = store.transition(
        job.migration_id,
        MigrationStatus.COMPLETED,
        verification_result=True,
    )

    assert completed.status == MigrationStatus.COMPLETED
    assert completed.verification_result is True
    assert completed.completed_at is not None


def test_migration_cannot_skip_lifecycle_states(store):
    job = store.create_job("shard-source", "shard-destination")

    with pytest.raises(InvalidMigrationTransitionError):
        store.transition(
            job.migration_id,
            MigrationStatus.COMPLETED,
            verification_result=True,
        )


def test_migration_cannot_complete_without_successful_verification(store):
    job = store.create_job("shard-source", "shard-destination")

    move_to_copying(store, job.migration_id)
    store.transition(job.migration_id, MigrationStatus.CATCHING_UP)
    store.transition(job.migration_id, MigrationStatus.VERIFYING)

    with pytest.raises(InvalidMigrationTransitionError):
        store.transition(
            job.migration_id,
            MigrationStatus.COMPLETED,
        )


def test_failed_migration_can_be_retried(store):
    job = store.create_job("shard-source", "shard-destination")

    failed = store.transition(
        job.migration_id,
        MigrationStatus.FAILED,
        error_message="Destination became unavailable.",
    )

    assert failed.status == MigrationStatus.FAILED
    assert failed.error_message == "Destination became unavailable."
    assert failed.completed_at is not None

    retried = store.transition(
        job.migration_id,
        MigrationStatus.PENDING,
    )

    assert retried.status == MigrationStatus.PENDING
    assert retried.completed_at is None
    assert retried.error_message is None
    assert retried.snapshot_offset is None
    assert retried.last_processed_offset == 0


def test_completed_migration_is_terminal(store):
    job = store.create_job("shard-source", "shard-destination")

    store.transition(job.migration_id, MigrationStatus.COPYING)
    store.transition(job.migration_id, MigrationStatus.CATCHING_UP)
    store.transition(job.migration_id, MigrationStatus.VERIFYING)
    store.transition(
        job.migration_id,
        MigrationStatus.COMPLETED,
        verification_result=True,
    )

    with pytest.raises(InvalidMigrationTransitionError):
        store.transition(
            job.migration_id,
            MigrationStatus.PENDING,
        )


def test_progress_can_be_updated_during_copying(store):
    job = store.create_job("shard-source", "shard-destination")
    move_to_copying(store, job.migration_id)

    updated = store.update_progress(
        job.migration_id,
        snapshot_offset=15,
        last_processed_offset=20,
        processed_records=100,
        failed_records=2,
    )

    assert updated.snapshot_offset == 15
    assert updated.last_processed_offset == 20
    assert updated.processed_records == 100
    assert updated.failed_records == 2


def test_progress_cannot_move_backwards(store):
    job = store.create_job("shard-source", "shard-destination")
    move_to_copying(store, job.migration_id)

    store.update_progress(
        job.migration_id,
        snapshot_offset=10,
        last_processed_offset=15,
        processed_records=20,
        failed_records=1,
    )

    with pytest.raises(MigrationProgressError):
        store.update_progress(
            job.migration_id,
            last_processed_offset=14,
        )

    with pytest.raises(MigrationProgressError):
        store.update_progress(
            job.migration_id,
            processed_records=19,
        )


def test_snapshot_watermark_cannot_change(store):
    job = store.create_job("shard-source", "shard-destination")
    move_to_copying(store, job.migration_id)

    store.update_progress(
        job.migration_id,
        snapshot_offset=10,
        last_processed_offset=10,
    )

    with pytest.raises(MigrationProgressError):
        store.update_progress(
            job.migration_id,
            snapshot_offset=11,
        )


def test_progress_cannot_be_updated_after_copying(store):
    job = store.create_job("shard-source", "shard-destination")

    with pytest.raises(MigrationProgressError):
        store.update_progress(
            job.migration_id,
            processed_records=1,
        )


def test_progress_cannot_exceed_snapshot_watermark_constraints(store):
    job = store.create_job("shard-source", "shard-destination")
    move_to_copying(store, job.migration_id)

    with pytest.raises(MigrationProgressError):
        store.update_progress(
            job.migration_id,
            snapshot_offset=20,
            last_processed_offset=19,
        )


def test_list_jobs_supports_status_filter(store):
    first = store.create_job("shard-1", "shard-2")
    second = store.create_job("shard-3", "shard-4")

    store.transition(first.migration_id, MigrationStatus.COPYING)

    pending = store.list_jobs(MigrationStatus.PENDING)
    copying = store.list_jobs(MigrationStatus.COPYING)
    all_jobs = store.list_jobs()

    assert [job.migration_id for job in pending] == [second.migration_id]
    assert [job.migration_id for job in copying] == [first.migration_id]
    assert len(all_jobs) == 2


def test_unknown_migration_raises_error(store):
    with pytest.raises(MigrationNotFoundError):
        store.get_job("unknown-migration")

    with pytest.raises(MigrationNotFoundError):
        store.transition(
            "unknown-migration",
            MigrationStatus.COPYING,
        )
