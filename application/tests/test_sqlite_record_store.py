import sqlite3
from contextlib import closing
from uuid import uuid4

import pytest

from app.schemas.record_response import Record, ReplicaRecordState
from app.schemas.replication_event import ReplicationEvent
from app.services.record_errors import RecordAlreadyExistsError
from app.storage.sqlite_record_store import (
    ReplicationSequenceError,
    SQLiteRecordStore,
)


@pytest.fixture
def store(tmp_path):
    database_path = tmp_path / "shard.sqlite3"
    record_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    record_store.initialize()
    return record_store


def test_create_and_read_record(store):
    value = {"name": "Alice", "age": 25}

    created = store.create("Users", "user-1", value)
    retrieved = store.read("Users", "user-1")

    assert created == retrieved
    assert retrieved == Record(
        tableName="Users",
        partitionKey="user-1",
        value=value,
    )


def test_create_duplicate_record_does_not_overwrite(store):
    store.create("Users", "user-1", {"name": "Alice"})

    with pytest.raises(RecordAlreadyExistsError):
        store.create("Users", "user-1", {"name": "Bob"})

    record = store.read("Users", "user-1")
    assert record.value == {"name": "Alice"}


def test_same_partition_key_can_exist_in_different_tables(store):
    store.create("Users", "item-1", {"type": "user"})
    store.create("Orders", "item-1", {"type": "order"})

    assert store.read("Users", "item-1").value == {"type": "user"}
    assert store.read("Orders", "item-1").value == {"type": "order"}


def test_read_missing_record_returns_none(store):
    assert store.read("Users", "missing") is None


def test_exists_returns_correct_result(store):
    store.create("Users", "user-1", {"name": "Alice"})

    assert store.exists("Users", "user-1") is True
    assert store.exists("Users", "missing") is False


def test_delete_record(store):
    store.create("Users", "user-1", {"name": "Alice"})

    assert store.delete("Users", "user-1") is True
    assert store.read("Users", "user-1") is None
    assert store.delete("Users", "user-1") is False


def test_create_rolls_back_record_when_event_append_fails(store, monkeypatch):
    def fail_append(connection, event):
        raise RuntimeError("Simulated event append failure")

    monkeypatch.setattr(store, "_insert_event", fail_append)

    with pytest.raises(RuntimeError, match="Simulated event append failure"):
        store.create("Users", "user-atomic", {"name": "Alice"})

    assert store.read("Users", "user-atomic") is None
    assert store.get_events("shard-1") == []
    assert store.read_versioned("Users", "user-atomic") == ReplicaRecordState(
        tableName="Users",
        partitionKey="user-atomic",
        version=0,
        deleted=False,
        value=None,
    )


def test_delete_rolls_back_record_when_event_append_fails(store, monkeypatch):
    store.create("Users", "user-atomic", {"name": "Alice"})
    original_events = store.get_events("shard-1")

    def fail_append(connection, event):
        raise RuntimeError("Simulated event append failure")

    monkeypatch.setattr(store, "_insert_event", fail_append)

    with pytest.raises(RuntimeError, match="Simulated event append failure"):
        store.delete("Users", "user-atomic")

    assert store.read("Users", "user-atomic") == Record(
        tableName="Users",
        partitionKey="user-atomic",
        value={"name": "Alice"},
    )
    assert store.get_events("shard-1") == original_events
    assert store.read_versioned("Users", "user-atomic") == ReplicaRecordState(
        tableName="Users",
        partitionKey="user-atomic",
        version=1,
        deleted=False,
        value={"name": "Alice"},
    )


def test_create_and_delete_append_replication_events(store):
    store.create("Users", "user-1", {"name": "Alice"})

    assert store.delete("Users", "user-1") is True

    events = store.get_events("shard-1")
    assert len(events) == 2
    assert [event.operation for event in events] == ["CREATE", "DELETE"]
    assert [event.offset for event in events] == [1, 2]
    assert [event.version for event in events] == [1, 2]
    assert events[1].value is None
    assert store.read_versioned("Users", "user-1") == ReplicaRecordState(
        tableName="Users",
        partitionKey="user-1",
        version=2,
        deleted=True,
        value=None,
    )


def test_data_survives_database_reopen(tmp_path):
    database_path = tmp_path / "persistent.sqlite3"

    first_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    first_store.initialize()
    first_store.create("Users", "user-1", {"name": "Alice"})

    second_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    second_store.initialize()

    record = second_store.read("Users", "user-1")

    assert record is not None
    assert record.value == {"name": "Alice"}


def make_event(
    shard_id: str,
    offset: int,
) -> ReplicationEvent:
    return ReplicationEvent(
        shardId=shard_id,
        eventId=uuid4(),
        offset=offset,
        tableName="Users",
        partitionKey=f"user-{offset}",
        operation="CREATE",
        version=1,
        value={"name": f"User {offset}"},
    )


def test_append_and_read_replication_events(store):
    first_event = make_event("shard-1", 1)
    second_event = make_event("shard-1", 2)

    store.append_event(first_event)
    store.append_event(second_event)

    assert store.get_events("shard-1") == [
        first_event,
        second_event,
    ]


def test_replication_events_are_isolated_by_shard(store):
    event_one = make_event("shard-1", 1)
    event_two = make_event("shard-2", 1)

    store.append_event(event_one)
    store.append_event(event_two)

    assert store.get_events("shard-1") == [event_one]
    assert store.get_events("shard-2") == [event_two]


def test_replication_log_survives_database_reopen(tmp_path):
    database_path = tmp_path / "persistent.sqlite3"

    first_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    first_store.initialize()

    event = make_event("shard-1", 1)
    first_store.append_event(event)

    second_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    second_store.initialize()

    assert second_store.get_events("shard-1") == [event]


def test_replication_log_rejects_duplicate_offset(store):
    store.append_event(make_event("shard-1", 1))

    with pytest.raises(sqlite3.IntegrityError):
        store.append_event(make_event("shard-1", 1))


def test_replication_log_prevents_update_and_delete(store):
    event = make_event("shard-1", 1)
    store.append_event(event)

    with closing(store._connect()) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                UPDATE replication_log
                SET event_json = '{}'
                WHERE shard_id = ? AND offset = ?
                """,
                ("shard-1", 1),
            )

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                DELETE FROM replication_log
                WHERE shard_id = ? AND offset = ?
                """,
                ("shard-1", 1),
            )

    assert store.get_events("shard-1") == [event]


def test_offsets_start_at_one(store):
    assert store.get_next_offset("shard-1") == 1


def test_offsets_increase_monotonically(store):
    assert store.get_next_offset("shard-1") == 1
    assert store.get_next_offset("shard-1") == 2
    assert store.get_next_offset("shard-1") == 3


def test_offsets_are_independent_between_shards(store):
    assert store.get_next_offset("shard-1") == 1
    assert store.get_next_offset("shard-2") == 1
    assert store.get_next_offset("shard-1") == 2
    assert store.get_next_offset("shard-2") == 2


def test_offset_counter_survives_database_reopen(tmp_path):
    database_path = tmp_path / "persistent.sqlite3"

    first_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    first_store.initialize()

    assert first_store.get_next_offset("shard-1") == 1
    assert first_store.get_next_offset("shard-1") == 2

    second_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    second_store.initialize()

    assert second_store.get_next_offset("shard-1") == 3


def test_offset_continues_after_existing_log_event(store):
    event = make_event("shard-1", 5)
    store.append_event(event)

    assert store.get_next_offset("shard-1") == 6


def test_apply_event_updates_record_and_checkpoint_atomically(store):
    event = make_event("shard-1", 1)

    assert store.apply_replication_event(event) is True
    assert store.read("Users", "user-1").value == {"name": "User 1"}
    assert store.get_last_applied_offset() == 1
    assert store.read_versioned("Users", "user-1") == ReplicaRecordState(
        tableName="Users",
        partitionKey="user-1",
        version=1,
        deleted=False,
        value={"name": "User 1"},
    )


def test_duplicate_event_is_not_applied_twice(store):
    first_event = make_event("shard-1", 1)
    second_event = make_event("shard-1", 2)

    assert store.apply_replication_event(first_event) is True
    assert store.apply_replication_event(second_event) is True
    assert store.apply_replication_event(first_event) is False
    assert store.get_last_applied_offset() == 2
    assert store.read("Users", "user-1").value == {"name": "User 1"}
    assert store.read("Users", "user-2").value == {"name": "User 2"}


def test_conflicting_event_id_for_applied_offset_is_rejected(store):
    applied_event = make_event("shard-1", 1)
    store.apply_replication_event(applied_event)

    conflicting_event = make_event("shard-1", 1)

    with pytest.raises(ReplicationSequenceError, match="Conflicting event"):
        store.apply_replication_event(conflicting_event)

    assert store.get_last_applied_offset() == 1
    assert store.read("Users", "user-1").value == {"name": "User 1"}


def test_event_with_missing_offset_is_rejected(store):
    with pytest.raises(ReplicationSequenceError):
        store.apply_replication_event(make_event("shard-1", 2))

    assert store.get_last_applied_offset() == 0
    assert store.read("Users", "user-2") is None


def test_applied_record_and_offset_survive_database_reopen(tmp_path):
    database_path = tmp_path / "follower.sqlite3"

    first_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    first_store.initialize()
    first_store.apply_replication_event(make_event("shard-1", 1))

    second_store = SQLiteRecordStore(database_path, shard_id="shard-1")
    second_store.initialize()

    assert second_store.get_last_applied_offset() == 1
    assert second_store.read("Users", "user-1").value == {"name": "User 1"}


def test_failed_event_application_does_not_advance_offset(store):
    with closing(store._connect()) as connection:
        connection.execute(
            """
            CREATE TRIGGER reject_record_insert
            BEFORE INSERT ON records
            BEGIN
                SELECT RAISE(ABORT, 'Simulated record apply failure');
            END
            """
        )
        connection.commit()

    with pytest.raises(sqlite3.IntegrityError):
        store.apply_replication_event(make_event("shard-1", 1))

    assert store.get_last_applied_offset() == 0


def test_record_version_increases_after_delete_and_recreate(store):
    store.create("Users", "user-1", {"name": "Alice"})
    store.delete("Users", "user-1")
    store.create("Users", "user-1", {"name": "Bob"})

    events = store.get_events("shard-1")

    assert [event.operation for event in events] == [
        "CREATE",
        "DELETE",
        "CREATE",
    ]
    assert [event.version for event in events] == [1, 2, 3]
    assert [event.offset for event in events] == [1, 2, 3]
