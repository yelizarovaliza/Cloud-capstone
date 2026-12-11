import threading
from datetime import UTC, datetime

import pytest

from app.schemas.record_response import ReplicaRecordState
from app.schemas.record_version import RecordVersion
from app.schemas.shard import ShardRegistration
from app.services.record_service import RecordService
from app.services.shard_migration_catch_up import (
    MigrationCatchUpError,
    ShardMigrationCatchUp,
)
from app.services.shard_migration_registry import (
    MigrationStatus,
    ShardMigrationRegistry,
)
from app.services.shard_registry import ShardRegistry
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


def register_active_group(
    registry: ShardRegistry,
    shard_id: str,
    port_start: int,
) -> None:
    replicas = [
        ("leader", f"{shard_id}-leader"),
        ("follower", f"{shard_id}-follower-1"),
        ("follower", f"{shard_id}-follower-2"),
    ]

    for offset, (role, replica_id) in enumerate(replicas):
        registry.register(
            ShardRegistration(
                shardId=shard_id,
                replicaId=replica_id,
                role=role,
                baseUrl=f"http://127.0.0.1:{port_start + offset}",
            )
        )

    registry.activate_group(shard_id, registry.get_replicas(shard_id))


def prepare_verified_migration(
    migration_registry,
    migration_id_source="source",
    migration_id_destination="destination",
):
    job = migration_registry.create_job(
        migration_id_source,
        migration_id_destination,
    )

    migration_registry.transition(job.migration_id, MigrationStatus.COPYING)
    migration_registry.transition(job.migration_id, MigrationStatus.CATCHING_UP)
    migration_registry.transition(job.migration_id, MigrationStatus.VERIFYING)
    migration_registry.set_verification_result(job.migration_id, True)

    return job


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


def test_commit_verified_migration_updates_committed_topology():
    shard_registry = ShardRegistry()

    register_active_group(shard_registry, "source", 8101)
    register_active_group(shard_registry, "destination", 8111)

    shard_registry.bootstrap_committed_topology("source")
    shard_registry.set_target_topology(("source", "destination"))

    migration_registry = ShardMigrationRegistry()
    job = prepare_verified_migration(migration_registry)

    service = ShardMigrationCatchUp(migration_registry)

    committed = service._commit_verified_migration(
        job.migration_id,
        shard_registry,
    )

    assert committed == ("source", "destination")
    assert shard_registry.get_topology("committed") == committed
    assert shard_registry.get_topology("target") == ()
    assert migration_registry.get_job(job.migration_id).status == (
        MigrationStatus.COMPLETED
    )


def test_commit_verified_migration_rejects_wrong_status():
    shard_registry = ShardRegistry()

    register_active_group(shard_registry, "source", 8201)
    register_active_group(shard_registry, "destination", 8211)

    shard_registry.bootstrap_committed_topology("source")
    shard_registry.set_target_topology(("source", "destination"))

    migration_registry = ShardMigrationRegistry()
    job = migration_registry.create_job("source", "destination")

    service = ShardMigrationCatchUp(migration_registry)

    with pytest.raises(MigrationCatchUpError, match="VERIFYING"):
        service._commit_verified_migration(job.migration_id, shard_registry)

    assert shard_registry.get_topology("committed") == ("source",)


def test_commit_verified_migration_rejects_failed_verification():
    shard_registry = ShardRegistry()

    register_active_group(shard_registry, "source", 8301)
    register_active_group(shard_registry, "destination", 8311)

    shard_registry.bootstrap_committed_topology("source")
    shard_registry.set_target_topology(("source", "destination"))

    migration_registry = ShardMigrationRegistry()
    job = migration_registry.create_job("source", "destination")

    migration_registry.transition(job.migration_id, MigrationStatus.COPYING)
    migration_registry.transition(job.migration_id, MigrationStatus.CATCHING_UP)
    migration_registry.transition(job.migration_id, MigrationStatus.VERIFYING)
    migration_registry.set_verification_result(job.migration_id, False)

    service = ShardMigrationCatchUp(migration_registry)

    with pytest.raises(MigrationCatchUpError, match="verification"):
        service._commit_verified_migration(job.migration_id, shard_registry)

    assert shard_registry.get_topology("committed") == ("source",)
    assert migration_registry.get_job(job.migration_id).status == (
        MigrationStatus.VERIFYING
    )


def test_commit_verified_migration_rejects_missing_destination():
    shard_registry = ShardRegistry()

    register_active_group(shard_registry, "source", 8401)
    register_active_group(shard_registry, "destination", 8411)

    shard_registry.bootstrap_committed_topology("source")
    shard_registry.set_target_topology(("source",))

    migration_registry = ShardMigrationRegistry()
    job = prepare_verified_migration(migration_registry)

    service = ShardMigrationCatchUp(migration_registry)

    with pytest.raises(MigrationCatchUpError, match="Destination shard"):
        service._commit_verified_migration(job.migration_id, shard_registry)

    assert shard_registry.get_topology("committed") == ("source",)


def test_failed_catch_up_can_be_retried(tmp_path, monkeypatch):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")
    registry = ShardMigrationRegistry()
    job = create_migration(registry, "source", "destination")

    source.create("users", "user-1", {"name": "Alice"})

    original_import = destination.import_migration_state
    attempts = 0

    def fail_once(state):
        nonlocal attempts
        attempts += 1

        if attempts == 1:
            raise RuntimeError("Temporary destination failure.")

        original_import(state)

    monkeypatch.setattr(
        destination,
        "import_migration_state",
        fail_once,
    )

    service = ShardMigrationCatchUp(registry)

    with pytest.raises(RuntimeError, match="Temporary destination failure"):
        service.catch_up(
            job.migration_id,
            source,
            destination,
            {("users", "user-1")},
        )

    failed = registry.get_job(job.migration_id)

    assert failed.status == MigrationStatus.FAILED
    assert failed.error_message == "Temporary destination failure."

    registry.transition(
        job.migration_id,
        MigrationStatus.COPYING,
    )
    registry.set_snapshot_offset(job.migration_id, 0)

    result = service.catch_up(
        job.migration_id,
        source,
        destination,
        {("users", "user-1")},
    )

    assert result.records_processed == 1
    assert destination.read("users", "user-1").value == {"name": "Alice"}
    assert registry.get_job(job.migration_id).status == MigrationStatus.CATCHING_UP


def test_finalize_migration_catches_up_verifies_and_commits(tmp_path):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")

    source.create("users", "user-1", {"name": "Before migration"})
    snapshot = source.create_snapshot()

    for state in snapshot.states:
        destination.import_migration_state(state)

    migration_registry = ShardMigrationRegistry()
    job = create_migration(
        migration_registry,
        "source",
        "destination",
        snapshot.snapshot_offset,
    )

    source.create("users", "user-2", {"name": "After snapshot"})

    shard_registry = ShardRegistry()
    register_active_group(shard_registry, "source", 8501)
    register_active_group(shard_registry, "destination", 8511)
    shard_registry.bootstrap_committed_topology("source")
    shard_registry.set_target_topology(("source", "destination"))

    class FakeBackend:
        def create(self, table_name, partition_key, value):
            return True

        def delete(self, table_name, partition_key):
            return True

    record_service = RecordService(FakeBackend())
    migration_service = ShardMigrationCatchUp(migration_registry)

    result, committed = migration_service.finalize_migration(
        migration_id=job.migration_id,
        source_store=source,
        destination_store=destination,
        moved_keys={
            ("users", "user-1"),
            ("users", "user-2"),
        },
        record_service=record_service,
        shard_registry=shard_registry,
    )

    assert result.records_processed == 1
    assert destination.read("users", "user-1").value == {"name": "Before migration"}
    assert destination.read("users", "user-2").value == {"name": "After snapshot"}
    assert committed == ("source", "destination")
    assert shard_registry.get_topology("committed") == committed
    assert shard_registry.get_topology("target") == ()
    assert migration_registry.get_job(job.migration_id).status == (
        MigrationStatus.COMPLETED
    )


def test_finalize_migration_keeps_old_topology_when_verification_fails(
    tmp_path,
    monkeypatch,
):
    source = create_store(tmp_path, "source")
    destination = create_store(tmp_path, "destination")

    source.create("users", "user-1", {"name": "Before migration"})
    snapshot = source.create_snapshot()

    for state in snapshot.states:
        destination.import_migration_state(state)

    migration_registry = ShardMigrationRegistry()
    job = create_migration(
        migration_registry,
        "source",
        "destination",
        snapshot.snapshot_offset,
    )

    source.create("users", "user-2", {"name": "After snapshot"})

    shard_registry = ShardRegistry()
    register_active_group(shard_registry, "source", 8601)
    register_active_group(shard_registry, "destination", 8611)
    shard_registry.bootstrap_committed_topology("source")
    shard_registry.set_target_topology(("source", "destination"))

    class FakeBackend:
        def create(self, table_name, partition_key, value):
            return True

        def delete(self, table_name, partition_key):
            return True

    record_service = RecordService(FakeBackend())
    migration_service = ShardMigrationCatchUp(migration_registry)

    monkeypatch.setattr(
        migration_service,
        "verify_destination",
        lambda *args, **kwargs: False,
    )

    with pytest.raises(
        MigrationCatchUpError,
        match="Destination verification failed",
    ):
        migration_service.finalize_migration(
            migration_id=job.migration_id,
            source_store=source,
            destination_store=destination,
            moved_keys={
                ("users", "user-1"),
                ("users", "user-2"),
            },
            record_service=record_service,
            shard_registry=shard_registry,
        )

    failed_job = migration_registry.get_job(job.migration_id)

    assert failed_job.status == MigrationStatus.FAILED
    assert failed_job.verification_passed is False
    assert shard_registry.get_topology("committed") == ("source",)
    assert shard_registry.get_topology("target") == ("source", "destination")
