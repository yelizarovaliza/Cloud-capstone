import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app.schemas.record_response import Record, ReplicaRecordState
from app.schemas.record_version import (
    RecordVersion,
    compare_versions,
    legacy_record_version,
)
from app.schemas.replication_event import ReplicationEvent
from app.services.record_errors import RecordAlreadyExistsError


@dataclass(frozen=True)
class RecordStoreSnapshot:
    """Consistent point-in-time snapshot of a shard's record states."""

    shard_id: str
    snapshot_offset: int
    states: tuple[ReplicaRecordState, ...]


class ReplicationSequenceError(Exception):
    """Raised when a follower receives an event with a missing offset."""


class SQLiteRecordStore:
    """Local persistent key-value storage for one Shard."""

    def __init__(
        self,
        database_path: str | Path,
        shard_id: str,
    ) -> None:
        self.database_path = Path(database_path)
        self.shard_id = shard_id

    def initialize(self) -> None:
        """Create the database tables and replication log protections."""
        self.database_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with closing(self._connect()) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS records (
                    table_name TEXT NOT NULL,
                    partition_key TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    PRIMARY KEY (table_name, partition_key)
                )
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS record_states (
                    table_name TEXT NOT NULL,
                    partition_key TEXT NOT NULL,
                    version INTEGER NOT NULL CHECK (version >= 1),
                    record_version_json TEXT,
                    deleted INTEGER NOT NULL CHECK (deleted IN (0, 1)),
                    value_json TEXT,
                    PRIMARY KEY (table_name, partition_key),
                    CHECK (
                        (deleted = 1 AND value_json IS NULL)
                        OR (deleted = 0 AND value_json IS NOT NULL)
                    )
                )
                """
            )

            record_state_columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(record_states)"
                ).fetchall()
            }
            if "record_version_json" not in record_state_columns:
                connection.execute(
                    "ALTER TABLE record_states ADD COLUMN record_version_json TEXT"
                )

            legacy_states = connection.execute(
                """
                SELECT table_name, partition_key, version
                FROM record_states
                WHERE record_version_json IS NULL
                """
            ).fetchall()
            for table_name, partition_key, version in legacy_states:
                connection.execute(
                    """
                    UPDATE record_states
                    SET record_version_json = ?
                    WHERE table_name = ? AND partition_key = ?
                    """,
                    (
                        legacy_record_version(version).model_dump_json(by_alias=True),
                        table_name,
                        partition_key,
                    ),
                )

            unversioned_records = connection.execute(
                """
                SELECT records.table_name, records.partition_key, records.value_json
                FROM records
                LEFT JOIN record_states
                    ON record_states.table_name = records.table_name
                    AND record_states.partition_key = records.partition_key
                WHERE record_states.table_name IS NULL
                """
            ).fetchall()
            for table_name, partition_key, value_json in unversioned_records:
                connection.execute(
                    """
                    INSERT INTO record_states (
                        table_name,
                        partition_key,
                        version,
                        record_version_json,
                        deleted,
                        value_json
                    )
                    VALUES (?, ?, 1, ?, 0, ?)
                    """,
                    (
                        table_name,
                        partition_key,
                        legacy_record_version(1).model_dump_json(by_alias=True),
                        value_json,
                    ),
                )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS replication_log (
                    shard_id TEXT NOT NULL,
                    event_id TEXT NOT NULL UNIQUE,
                    offset INTEGER NOT NULL,
                    event_json TEXT NOT NULL,
                    PRIMARY KEY (shard_id, offset)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS replication_offsets (
                    shard_id TEXT PRIMARY KEY,
                    last_offset INTEGER NOT NULL CHECK (last_offset >= 0)
                )
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS applied_replication_offsets (
                    shard_id TEXT PRIMARY KEY,
                    last_applied_offset INTEGER NOT NULL
                        CHECK (last_applied_offset >= 0)
                )
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS applied_replication_events (
                    shard_id TEXT NOT NULL,
                    offset INTEGER NOT NULL,
                    event_id TEXT NOT NULL,
                    PRIMARY KEY (shard_id, offset),
                    UNIQUE (shard_id, event_id)
                )
                """
            )

            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_replication_log_update
                BEFORE UPDATE ON replication_log
                BEGIN
                    SELECT RAISE(ABORT, 'Replication log is append-only.');
                END
                """
            )

            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS prevent_replication_log_delete
                BEFORE DELETE ON replication_log
                BEGIN
                    SELECT RAISE(ABORT, 'Replication log is append-only.');
                END
                """
            )

            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database_path,
            timeout=5.0,
        )
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _allocate_next_offset(
        self,
        connection: sqlite3.Connection,
    ) -> int:
        """Allocate the next offset inside the current transaction."""

        counter_row = connection.execute(
            """
            SELECT last_offset
            FROM replication_offsets
            WHERE shard_id = ?
            """,
            (self.shard_id,),
        ).fetchone()

        log_row = connection.execute(
            """
            SELECT MAX(offset)
            FROM replication_log
            WHERE shard_id = ?
            """,
            (self.shard_id,),
        ).fetchone()

        last_counter = counter_row[0] if counter_row else 0
        last_event = log_row[0] if log_row and log_row[0] is not None else 0

        next_offset = max(last_counter, last_event) + 1

        connection.execute(
            """
            INSERT INTO replication_offsets (shard_id, last_offset)
            VALUES (?, ?)
            ON CONFLICT(shard_id)
            DO UPDATE SET last_offset = excluded.last_offset
            """,
            (self.shard_id, next_offset),
        )

        return next_offset

    def _next_numeric_version(
        self,
        connection: sqlite3.Connection,
        table_name: str,
        partition_key: str,
    ) -> int:
        """Return the next M3-compatible numeric record counter."""

        rows = connection.execute(
            """
            SELECT event_json
            FROM replication_log
            WHERE shard_id = ?
            """,
            (self.shard_id,),
        ).fetchall()

        last_version = 0
        for (event_json,) in rows:
            event = ReplicationEvent.model_validate_json(event_json)
            if event.table_name == table_name and event.partition_key == partition_key:
                last_version = max(last_version, event.version)

        state_row = connection.execute(
            """
            SELECT version
            FROM record_states
            WHERE table_name = ? AND partition_key = ?
            """,
            (table_name, partition_key),
        ).fetchone()
        if state_row is not None:
            last_version = max(last_version, state_row[0])

        return last_version + 1

    def _new_record_version(
        self,
        connection: sqlite3.Connection,
        table_name: str,
        partition_key: str,
    ) -> RecordVersion:
        """Create a version newer than the current state on this Leader."""

        row = connection.execute(
            """
            SELECT record_version_json
            FROM record_states
            WHERE table_name = ? AND partition_key = ?
            """,
            (table_name, partition_key),
        ).fetchone()
        timestamp = datetime.now(UTC)

        if row is not None and row[0] is not None:
            current_version = RecordVersion.model_validate_json(row[0])
            if timestamp <= current_version.timestamp:
                timestamp = current_version.timestamp + timedelta(microseconds=1)

        return RecordVersion(
            timestamp=timestamp,
            writerId=self.shard_id,
        )

    def _insert_event(
        self,
        connection: sqlite3.Connection,
        event: ReplicationEvent,
    ) -> None:
        """Insert an event using the current transaction."""

        connection.execute(
            """
            INSERT INTO replication_log (
                shard_id,
                event_id,
                offset,
                event_json
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                event.shard_id,
                str(event.event_id),
                event.offset,
                event.model_dump_json(by_alias=True),
            ),
        )

    @staticmethod
    def _store_record_state(
        connection: sqlite3.Connection,
        event: ReplicationEvent,
    ) -> None:
        connection.execute(
            """
            INSERT INTO record_states (
                table_name,
                partition_key,
                version,
                record_version_json,
                deleted,
                value_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(table_name, partition_key)
            DO UPDATE SET
                version = excluded.version,
                record_version_json = excluded.record_version_json,
                deleted = excluded.deleted,
                value_json = excluded.value_json
            """,
            (
                event.table_name,
                event.partition_key,
                event.version,
                event.record_version.model_dump_json(by_alias=True),
                int(event.operation == "DELETE"),
                json.dumps(event.value) if event.value is not None else None,
            ),
        )

    def append_event(self, event: ReplicationEvent) -> None:
        """Append one replication event without modifying existing entries."""
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                    INSERT INTO replication_log (
                        shard_id,
                        event_id,
                        offset,
                        event_json
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                (
                    event.shard_id,
                    str(event.event_id),
                    event.offset,
                    event.model_dump_json(by_alias=True),
                ),
            )

    def get_events(
        self,
        shard_id: str,
        after_offset: int = 0,
    ) -> list[ReplicationEvent]:
        """Return events after an offset in ascending order."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT event_json
                FROM replication_log
                WHERE shard_id = ?
                AND offset > ?
                ORDER BY offset ASC
                """,
                (shard_id, after_offset),
            ).fetchall()

        return [ReplicationEvent.model_validate_json(row[0]) for row in rows]

    def get_last_applied_offset(self) -> int:
        """Return this replica's persisted synchronization checkpoint."""

        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT last_applied_offset
                FROM applied_replication_offsets
                WHERE shard_id = ?
                """,
                (self.shard_id,),
            ).fetchone()

        return row[0] if row is not None else 0

    def apply_replication_event(self, event: ReplicationEvent) -> bool:
        """Apply the next event and checkpoint it atomically.

        Returns False when the event offset has already been applied.
        """

        if event.shard_id != self.shard_id:
            raise ValueError(
                f"Event shard '{event.shard_id}' does not match "
                f"this replica's shard '{self.shard_id}'."
            )

        with closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")

                row = connection.execute(
                    """
                    SELECT last_applied_offset
                    FROM applied_replication_offsets
                    WHERE shard_id = ?
                    """,
                    (self.shard_id,),
                ).fetchone()
                last_applied_offset = row[0] if row is not None else 0

                if event.offset <= last_applied_offset:
                    applied_event = connection.execute(
                        """
                        SELECT event_id
                        FROM applied_replication_events
                        WHERE shard_id = ? AND offset = ?
                        """,
                        (self.shard_id, event.offset),
                    ).fetchone()

                    if applied_event is None:
                        raise ReplicationSequenceError(
                            f"Offset {event.offset} is already checkpointed, "
                            "but its event identity is unavailable."
                        )

                    if applied_event[0] != str(event.event_id):
                        raise ReplicationSequenceError(
                            f"Conflicting event received for offset {event.offset}."
                        )

                    connection.rollback()
                    return False

                expected_offset = last_applied_offset + 1
                if event.offset != expected_offset:
                    raise ReplicationSequenceError(
                        f"Expected replication offset {expected_offset}, "
                        f"received {event.offset}."
                    )

                existing_event = connection.execute(
                    """
                    SELECT offset
                    FROM applied_replication_events
                    WHERE shard_id = ? AND event_id = ?
                    """,
                    (self.shard_id, str(event.event_id)),
                ).fetchone()
                if existing_event is not None:
                    raise ReplicationSequenceError(
                        f"Event ID '{event.event_id}' was already applied "
                        f"at offset {existing_event[0]}."
                    )

                state_row = connection.execute(
                    """
                    SELECT record_version_json
                    FROM record_states
                    WHERE table_name = ? AND partition_key = ?
                    """,
                    (event.table_name, event.partition_key),
                ).fetchone()

                current_record_version = (
                    RecordVersion.model_validate_json(state_row[0])
                    if state_row is not None and state_row[0] is not None
                    else None
                )
                if (
                    current_record_version is None
                    or compare_versions(
                        event.record_version,
                        current_record_version,
                    )
                    > 0
                ):
                    if event.operation == "CREATE":
                        connection.execute(
                            """
                            INSERT INTO records (
                                table_name,
                                partition_key,
                                value_json
                            )
                            VALUES (?, ?, ?)
                            ON CONFLICT(table_name, partition_key)
                            DO UPDATE SET value_json = excluded.value_json
                            """,
                            (
                                event.table_name,
                                event.partition_key,
                                json.dumps(event.value),
                            ),
                        )
                    else:
                        connection.execute(
                            """
                            DELETE FROM records
                            WHERE table_name = ? AND partition_key = ?
                            """,
                            (event.table_name, event.partition_key),
                        )

                    self._store_record_state(connection, event)
                connection.execute(
                    """
                    INSERT INTO applied_replication_events (
                        shard_id,
                        offset,
                        event_id
                    )
                    VALUES (?, ?, ?)
                    """,
                    (self.shard_id, event.offset, str(event.event_id)),
                )
                connection.execute(
                    """
                    INSERT INTO applied_replication_offsets (
                        shard_id,
                        last_applied_offset
                    )
                    VALUES (?, ?)
                    ON CONFLICT(shard_id)
                    DO UPDATE SET
                        last_applied_offset = excluded.last_applied_offset
                    """,
                    (self.shard_id, event.offset),
                )
                connection.commit()

            except Exception:
                connection.rollback()
                raise

        return True

    def create(
        self,
        table_name: str,
        partition_key: str,
        value: dict,
    ) -> Record:
        """Create a record and its replication event atomically."""

        serialized_value = json.dumps(value)

        with closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")

                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO records (
                        table_name,
                        partition_key,
                        value_json
                    )
                    VALUES (?, ?, ?)
                    """,
                    (
                        table_name,
                        partition_key,
                        serialized_value,
                    ),
                )

                if cursor.rowcount == 0:
                    raise RecordAlreadyExistsError("The record already exists.")

                offset = self._allocate_next_offset(connection)
                version = self._next_numeric_version(
                    connection,
                    table_name,
                    partition_key,
                )
                record_version = self._new_record_version(
                    connection,
                    table_name,
                    partition_key,
                )

                event = ReplicationEvent(
                    shardId=self.shard_id,
                    eventId=uuid4(),
                    offset=offset,
                    tableName=table_name,
                    partitionKey=partition_key,
                    operation="CREATE",
                    version=version,
                    recordVersion=record_version,
                    value=value,
                )

                self._insert_event(connection, event)
                self._store_record_state(connection, event)
                connection.commit()

            except Exception:
                connection.rollback()
                raise

        return Record(
            tableName=table_name,
            partitionKey=partition_key,
            value=value,
        )

    def read(
        self,
        table_name: str,
        partition_key: str,
    ) -> Record | None:
        """Retrieve a record by its table and partition key."""
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT value_json
                FROM records
                WHERE table_name = ? AND partition_key = ?
                """,
                (table_name, partition_key),
            ).fetchone()

        if row is None:
            return None

        return Record(
            tableName=table_name,
            partitionKey=partition_key,
            value=json.loads(row[0]),
        )

    def read_versioned(
        self,
        table_name: str,
        partition_key: str,
    ) -> ReplicaRecordState:
        """Return the latest version, including a deletion tombstone."""
        with closing(self._connect()) as connection:
            state_row = connection.execute(
                """
                SELECT version, record_version_json, deleted, value_json
                FROM record_states
                WHERE table_name = ? AND partition_key = ?
                """,
                (table_name, partition_key),
            ).fetchone()

            if state_row is not None:
                version, record_version_json, deleted, value_json = state_row
                return ReplicaRecordState(
                    tableName=table_name,
                    partitionKey=partition_key,
                    version=version,
                    recordVersion=(
                        RecordVersion.model_validate_json(record_version_json)
                        if record_version_json is not None
                        else legacy_record_version(version)
                    ),
                    deleted=bool(deleted),
                    value=json.loads(value_json) if value_json is not None else None,
                )

            legacy_row = connection.execute(
                """
                SELECT value_json
                FROM records
                WHERE table_name = ? AND partition_key = ?
                """,
                (table_name, partition_key),
            ).fetchone()

        return ReplicaRecordState(
            tableName=table_name,
            partitionKey=partition_key,
            version=0,
            deleted=False,
            value=json.loads(legacy_row[0]) if legacy_row is not None else None,
        )

    def import_migration_state(
        self,
        state: ReplicaRecordState,
    ) -> bool:
        """Import one versioned state from another shard during migration.

        Newer destination states are never overwritten. Accepted states are
        appended to the destination replication log so its followers can
        receive the migrated data through the normal synchronization flow.
        """

        if state.version < 1:
            raise ValueError("Migration state version must be positive.")

        with closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")

                existing_row = connection.execute(
                    """
                    SELECT record_version_json
                    FROM record_states
                    WHERE table_name = ? AND partition_key = ?
                    """,
                    (state.table_name, state.partition_key),
                ).fetchone()

                existing_version = (
                    RecordVersion.model_validate_json(existing_row[0])
                    if existing_row is not None and existing_row[0] is not None
                    else None
                )

                if (
                    existing_version is not None
                    and compare_versions(
                        state.record_version,
                        existing_version,
                    )
                    <= 0
                ):
                    connection.rollback()
                    return False

                operation = "DELETE" if state.deleted else "CREATE"

                if state.deleted:
                    connection.execute(
                        """
                        DELETE FROM records
                        WHERE table_name = ? AND partition_key = ?
                        """,
                        (state.table_name, state.partition_key),
                    )
                else:
                    connection.execute(
                        """
                        INSERT INTO records (
                            table_name,
                            partition_key,
                            value_json
                        )
                        VALUES (?, ?, ?)
                        ON CONFLICT(table_name, partition_key)
                        DO UPDATE SET value_json = excluded.value_json
                        """,
                        (
                            state.table_name,
                            state.partition_key,
                            json.dumps(state.value),
                        ),
                    )

                offset = self._allocate_next_offset(connection)

                event = ReplicationEvent(
                    shardId=self.shard_id,
                    eventId=uuid4(),
                    offset=offset,
                    tableName=state.table_name,
                    partitionKey=state.partition_key,
                    operation=operation,
                    version=state.version,
                    recordVersion=state.record_version,
                    value=state.value,
                )

                self._insert_event(connection, event)
                self._store_record_state(connection, event)

                connection.commit()
                return True

            except Exception:
                connection.rollback()
                raise

    def create_snapshot(self) -> RecordStoreSnapshot:
        """Read all record states and their replication watermark atomically.

        The watermark and states are read inside one SQLite read transaction.
        Tombstones are included to prevent deleted records from being
        resurrected during migration.
        """

        with closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            try:
                connection.execute("BEGIN")

                offset_row = connection.execute(
                    """
                    SELECT COALESCE(MAX(offset), 0)
                    FROM replication_log
                    WHERE shard_id = ?
                    """,
                    (self.shard_id,),
                ).fetchone()

                state_rows = connection.execute(
                    """
                    SELECT
                        table_name,
                        partition_key,
                        version,
                        record_version_json,
                        deleted,
                        value_json
                    FROM record_states
                    ORDER BY table_name, partition_key
                    """
                ).fetchall()

                states = tuple(
                    ReplicaRecordState(
                        tableName=row["table_name"],
                        partitionKey=row["partition_key"],
                        version=row["version"],
                        recordVersion=(
                            RecordVersion.model_validate_json(
                                row["record_version_json"]
                            )
                            if row["record_version_json"] is not None
                            else legacy_record_version(row["version"])
                        ),
                        deleted=bool(row["deleted"]),
                        value=(
                            json.loads(row["value_json"])
                            if row["value_json"] is not None
                            else None
                        ),
                    )
                    for row in state_rows
                )

                snapshot = RecordStoreSnapshot(
                    shard_id=self.shard_id,
                    snapshot_offset=offset_row[0],
                    states=states,
                )

                connection.commit()
                return snapshot

            except Exception:
                connection.rollback()
                raise

    def exists(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        """Check whether a record exists."""
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT 1
                FROM records
                WHERE table_name = ? AND partition_key = ?
                """,
                (table_name, partition_key),
            ).fetchone()

        return row is not None

    def delete(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        """Delete a record and append its tombstone event atomically."""

        with closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")

                cursor = connection.execute(
                    """
                    DELETE FROM records
                    WHERE table_name = ? AND partition_key = ?
                    """,
                    (table_name, partition_key),
                )

                if cursor.rowcount == 0:
                    connection.rollback()
                    return False

                offset = self._allocate_next_offset(connection)
                version = self._next_numeric_version(
                    connection,
                    table_name,
                    partition_key,
                )
                record_version = self._new_record_version(
                    connection,
                    table_name,
                    partition_key,
                )

                event = ReplicationEvent(
                    shardId=self.shard_id,
                    eventId=uuid4(),
                    offset=offset,
                    tableName=table_name,
                    partitionKey=partition_key,
                    operation="DELETE",
                    version=version,
                    recordVersion=record_version,
                    value=None,
                )

                self._insert_event(connection, event)
                self._store_record_state(connection, event)
                connection.commit()

            except Exception:
                connection.rollback()
                raise

        return True

    def get_last_offset(self, shard_id: str) -> int:
        """Return the latest persisted replication offset without modifying it."""

        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT MAX(offset)
                FROM replication_log
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()

        return row[0] if row is not None and row[0] is not None else 0

    def get_next_offset(self, shard_id: str) -> int:
        """Atomically allocate the next offset for a logical shard."""

        with closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")

                counter_row = connection.execute(
                    """
                    SELECT last_offset
                    FROM replication_offsets
                    WHERE shard_id = ?
                    """,
                    (shard_id,),
                ).fetchone()

                log_row = connection.execute(
                    """
                    SELECT MAX(offset)
                    FROM replication_log
                    WHERE shard_id = ?
                    """,
                    (shard_id,),
                ).fetchone()

                last_counter = counter_row[0] if counter_row else 0
                last_event = log_row[0] if log_row and log_row[0] is not None else 0

                next_offset = max(last_counter, last_event) + 1

                connection.execute(
                    """
                    INSERT INTO replication_offsets (shard_id, last_offset)
                    VALUES (?, ?)
                    ON CONFLICT(shard_id)
                    DO UPDATE SET last_offset = excluded.last_offset
                    """,
                    (shard_id, next_offset),
                )

                connection.commit()

            except Exception:
                connection.rollback()
                raise

        return next_offset
