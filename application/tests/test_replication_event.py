from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.record_version import legacy_record_version
from app.schemas.replication_event import ReplicationEvent


def test_create_event_accepts_record_value():
    event = ReplicationEvent(
        shardId="shard-1",
        eventId=uuid4(),
        offset=1,
        tableName="users",
        partitionKey="user-1",
        operation="CREATE",
        version=1,
        value={"name": "Alice"},
    )

    assert event.operation == "CREATE"
    assert event.value == {"name": "Alice"}


def test_delete_event_accepts_tombstone():
    event = ReplicationEvent(
        shardId="shard-1",
        eventId=uuid4(),
        offset=2,
        tableName="users",
        partitionKey="user-1",
        operation="DELETE",
        version=2,
    )

    assert event.operation == "DELETE"
    assert event.value is None
    assert event.version == 2


def test_create_event_requires_value():
    with pytest.raises(ValidationError):
        ReplicationEvent(
            shardId="shard-1",
            eventId=uuid4(),
            offset=1,
            tableName="users",
            partitionKey="user-1",
            operation="CREATE",
            version=1,
        )


def test_delete_event_rejects_value():
    with pytest.raises(ValidationError):
        ReplicationEvent(
            shardId="shard-1",
            eventId=uuid4(),
            offset=2,
            tableName="users",
            partitionKey="user-1",
            operation="DELETE",
            version=2,
            value={"name": "Alice"},
        )


def test_event_rejects_zero_offset():
    with pytest.raises(ValidationError):
        ReplicationEvent(
            shardId="shard-1",
            eventId=uuid4(),
            offset=0,
            tableName="users",
            partitionKey="user-1",
            operation="DELETE",
            version=1,
        )


def test_legacy_event_populates_record_version_from_numeric_version():
    event = ReplicationEvent(
        shardId="shard-1",
        eventId=uuid4(),
        offset=1,
        tableName="users",
        partitionKey="user-1",
        operation="CREATE",
        version=5,
        value={"name": "Alice"},
    )

    assert event.record_version == legacy_record_version(5)
