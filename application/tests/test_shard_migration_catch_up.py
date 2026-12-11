import threading
from datetime import UTC, datetime

import pytest

from app.schemas.record_response import ReplicaRecordState
from app.schemas.record_version import RecordVersion
from app.services.record_service import RecordService
from app.services.shard_migration_catch_up import (
    MigrationCatchUpError,
    ShardMigrationCatchUp,
)
from app.services.shard_migration_registry import (
    MigrationStatus,
    ShardMigrationRegistry,
)
from app.storage.sqlite_record_store import SQLiteRecordStore


def create_store(tmp_path, shard_id):
    store = SQLiteRecordStore(
        database_path=tmp_path / f"{shard_id}.sqlite3",
        shard_id=shard_id,
    )
    store.initialize()
    return store


def create_migration(registry, source_id, destination_id, snapshot_offset=0):
    job = registry.create_job(source_id, destination_id)
    registry.transition(job.migration_id, MigrationStatus.COPYING)
    registry.set_snapshot_offset(job.migration_id, snapshot_offset)
    return job


def test_catch_up_imports_events_after_snapshot(tmp_path):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")
    registry = ShardMigrationRegistry()
    job = create_migration(registry, "source", "destination")

    source.create("users", "user-1", {"name": "Alice"})
    source.create("users", "user-2", {"name": "Bob"})

    service = ShardMigrationCatchUp(registry)

    result = service.catch_up(
        job.migration_id,
        source,
        destination,
        {("users", "user-1"), ("users", "user-2")},
    )

    assert result.records_processed == 2
    assert result.last_processed_offset == 2
    assert destination.read("users", "user-1").value == {"name": "Alice"}
    assert destination.read("users", "user-2").value == {"name": "Bob"}
    assert registry.get_job(job.migration_id).status == MigrationStatus.CATCHING_UP


def test_catch_up_ignores_keys_that_do_not_move(tmp_path):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")
    registry = ShardMigrationRegistry()
    job = create_migration(registry, "source", "destination")

    source.create("users", "user-1", {"name": "Alice"})

    service = ShardMigrationCatchUp(registry)

    result = service.catch_up(
        job.migration_id,
        source,
        destination,
        set(),
    )

    assert result.records_processed == 0
    assert result.last_processed_offset == 1
    assert destination.read("users", "user-1") is None


def test_catch_up_preserves_deletion_tombstone(tmp_path):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")
    registry = ShardMigrationRegistry()
    job = create_migration(registry, "source", "destination")

    source.create("users", "user-1", {"name": "Alice"})
    source.delete("users", "user-1")

    service = ShardMigrationCatchUp(registry)

    service.catch_up(
        job.migration_id,
        source,
        destination,
        {("users", "user-1")},
    )

    state = destination.read_versioned("users", "user-1")

    assert state.deleted is True
    assert state.value is None
    assert state.version == 2
    assert destination.read("users", "user-1") is None


def test_catch_up_does_not_overwrite_newer_destination_state(tmp_path):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")
    registry = ShardMigrationRegistry()
    job = create_migration(registry, "source", "destination")

    source.create("users", "user-1", {"name": "Old"})
    destination.import_migration_state(
        ReplicaRecordState(
            tableName="users",
            partitionKey="user-1",
            version=10,
            recordVersion=RecordVersion(
                timestamp=datetime(2099, 1, 1, tzinfo=UTC),
                writerId="destination",
            ),
            deleted=False,
            value={"name": "New"},
        )
    )

    service = ShardMigrationCatchUp(registry)

    service.catch_up(
        job.migration_id,
        source,
        destination,
        {("users", "user-1")},
    )

    assert destination.read("users", "user-1").value == {"name": "New"}


def test_catch_up_rejects_missing_snapshot_offset(tmp_path):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")
    registry = ShardMigrationRegistry()
    job = registry.create_job("source", "destination")
    registry.transition(job.migration_id, MigrationStatus.COPYING)

    service = ShardMigrationCatchUp(registry)

    try:
        service.catch_up(
            job.migration_id,
            source,
            destination,
            set(),
        )
    except MigrationCatchUpError as error:
        assert "snapshot offset" in str(error).lower()
    else:
        raise AssertionError("Expected MigrationCatchUpError.")


def test_pause_writes_blocks_create_until_released():
    write_started = threading.Event()
    write_finished = threading.Event()

    class FakeBackend:
        def create(self, table_name, partition_key, value):
            write_started.set()
            return True

        def delete(self, table_name, partition_key):
            return True

    service = RecordService(FakeBackend())

    def write_record():
        service.create("users", "user-1", {"name": "Test"})
        write_finished.set()

    with service.pause_writes():
        thread = threading.Thread(target=write_record)
        thread.start()

        assert not write_started.wait(timeout=0.1)
        assert not write_finished.is_set()

    thread.join(timeout=2)

    assert write_finished.is_set()


def test_pause_writes_releases_lock_after_exception():
    class FakeBackend:
        def create(self, table_name, partition_key, value):
            return True

        def delete(self, table_name, partition_key):
            return True

    service = RecordService(FakeBackend())

    with pytest.raises(RuntimeError), service.pause_writes():
        raise RuntimeError("Migration failed")

    assert service.create("users", "user-1", {"name": "Test"})


def test_verify_destination_passes_when_states_match(tmp_path):
    source_store = create_store(tmp_path, "source")
    destination_store = create_store(tmp_path, "destination")

    source_store.create(
        "users",
        "user-1",
        {"name": "Test"},
    )

    source_state = source_store.read_versioned("users", "user-1")
    destination_store.import_migration_state(source_state)

    service = ShardMigrationCatchUp(ShardMigrationRegistry())

    assert service.verify_destination(
        source_store,
        destination_store,
        {("users", "user-1")},
    )


def test_verify_destination_fails_when_states_differ(tmp_path):
    source_store = create_store(tmp_path, "source")
    destination_store = create_store(tmp_path, "destination")

    source_store.create(
        "users",
        "user-1",
        {"name": "Source"},
    )

    destination_store.create(
        "users",
        "user-1",
        {"name": "Different"},
    )

    service = ShardMigrationCatchUp(ShardMigrationRegistry())

    assert not service.verify_destination(
        source_store,
        destination_store,
        {("users", "user-1")},
    )
