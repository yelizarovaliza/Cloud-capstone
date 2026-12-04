
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from app.schemas.record_response import Record
from app.schemas.replication_event import ReplicationEvent
from app.services.record_errors import RecordAlreadyExistsError


class SQLiteRecordStore:
    """Local persistent key-value storage for one Shard."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)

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

    def get_events(self, shard_id: str) -> list[ReplicationEvent]:
        """Return replication events for a shard in offset order."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT event_json
                FROM replication_log
                WHERE shard_id = ?
                ORDER BY offset ASC
                """,
                (shard_id,),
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
        """Insert a new record without overwriting an existing one."""
        serialized_value = json.dumps(value)

        try:
            with closing(self._connect()) as connection:
                with connection:
                    connection.execute(
                        """
                        INSERT INTO records (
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
        except sqlite3.IntegrityError as exc:
            raise RecordAlreadyExistsError("The record already exists.") from exc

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
        """Delete a record and report whether it existed."""
        with closing(self._connect()) as connection:
            with connection:
                cursor = connection.execute(
                    """
                    DELETE FROM records
                    WHERE table_name = ? AND partition_key = ?
                    """,
                    (table_name, partition_key),
                )

        return cursor.rowcount > 0

    def get_next_offset(self, shard_id: str) -> int:
        """Atomically allocate the next offset for a logical shard."""

        with closing(self._connect()) as connection:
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

        return next_offset