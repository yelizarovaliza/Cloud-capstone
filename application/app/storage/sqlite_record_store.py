
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from app.schemas.record_response import Record
from app.schemas.replication_event import ReplicationEvent
from app.services.record_errors import RecordAlreadyExistsError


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


    def _next_record_version(
        self,
        connection: sqlite3.Connection,
        table_name: str,
        partition_key: str,
    ) -> int:
        """Return the next version for a record."""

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
            if (
                event.table_name == table_name
                and event.partition_key == partition_key
            ):
                last_version = max(last_version, event.version)

        return last_version + 1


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

    def append_event(self, event: ReplicationEvent) -> None:
        """Append one replication event without modifying existing entries."""
        with closing(self._connect()) as connection:
            with connection:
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

        return [
            ReplicationEvent.model_validate_json(row[0])
            for row in rows
        ]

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
                    raise RecordAlreadyExistsError(
                        "The record already exists."
                    )

                offset = self._allocate_next_offset(connection)
                version = self._next_record_version(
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
                    value=value,
                )

                self._insert_event(connection, event)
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
                version = self._next_record_version(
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
                    value=None,
                )

                self._insert_event(connection, event)
                connection.commit()

            except Exception:
                connection.rollback()
                raise

        return True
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