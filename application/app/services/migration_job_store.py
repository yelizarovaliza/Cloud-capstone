import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from threading import RLock
from uuid import uuid4


class MigrationStatus(StrEnum):
    PENDING = "PENDING"
    COPYING = "COPYING"
    CATCHING_UP = "CATCHING_UP"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


_ALLOWED_TRANSITIONS = {
    MigrationStatus.PENDING: {
        MigrationStatus.COPYING,
        MigrationStatus.FAILED,
    },
    MigrationStatus.COPYING: {
        MigrationStatus.CATCHING_UP,
        MigrationStatus.FAILED,
    },
    MigrationStatus.CATCHING_UP: {
        MigrationStatus.VERIFYING,
        MigrationStatus.FAILED,
    },
    MigrationStatus.VERIFYING: {
        MigrationStatus.COMPLETED,
        MigrationStatus.FAILED,
    },
    MigrationStatus.FAILED: {
        MigrationStatus.PENDING,
    },
    MigrationStatus.COMPLETED: set(),
}


class MigrationNotFoundError(Exception):
    """Raised when a migration job does not exist."""


class InvalidMigrationTransitionError(Exception):
    """Raised when a migration state transition is not allowed."""


class MigrationProgressError(Exception):
    """Raised when migration progress would become inconsistent."""


@dataclass(frozen=True)
class MigrationJob:
    migration_id: str
    source_shard_id: str
    destination_shard_id: str
    status: MigrationStatus
    snapshot_offset: int | None
    last_processed_offset: int
    processed_records: int
    failed_records: int
    started_at: str
    completed_at: str | None
    verification_result: bool | None
    error_message: str | None


class MigrationJobStore:
    """Persistent SQLite repository for shard migration jobs."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self._lock = RLock()

        if str(database_path) != ":memory:":
            self.database_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            str(self.database_path),
            timeout=5.0,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _initialize(self) -> None:
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS migration_jobs (
                    migration_id TEXT PRIMARY KEY,
                    source_shard_id TEXT NOT NULL,
                    destination_shard_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (
                        status IN (
                            'PENDING',
                            'COPYING',
                            'CATCHING_UP',
                            'VERIFYING',
                            'COMPLETED',
                            'FAILED'
                        )
                    ),
                    snapshot_offset INTEGER,
                    last_processed_offset INTEGER NOT NULL DEFAULT 0,
                    processed_records INTEGER NOT NULL DEFAULT 0,
                    failed_records INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    verification_result INTEGER,
                    error_message TEXT,
                    CHECK (source_shard_id != destination_shard_id),
                    CHECK (
                        snapshot_offset IS NULL OR snapshot_offset >= 0
                    ),
                    CHECK (last_processed_offset >= 0),
                    CHECK (processed_records >= 0),
                    CHECK (failed_records >= 0),
                    CHECK (
                        verification_result IS NULL
                        OR verification_result IN (0, 1)
                    )
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                    idx_migration_jobs_status_started
                ON migration_jobs(status, started_at)
                """
            )

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    @staticmethod
    def _from_row(row: sqlite3.Row) -> MigrationJob:
        return MigrationJob(
            migration_id=row["migration_id"],
            source_shard_id=row["source_shard_id"],
            destination_shard_id=row["destination_shard_id"],
            status=MigrationStatus(row["status"]),
            snapshot_offset=row["snapshot_offset"],
            last_processed_offset=row["last_processed_offset"],
            processed_records=row["processed_records"],
            failed_records=row["failed_records"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
            verification_result=(
                bool(row["verification_result"])
                if row["verification_result"] is not None
                else None
            ),
            error_message=row["error_message"],
        )

    def create_job(
        self,
        source_shard_id: str,
        destination_shard_id: str,
    ) -> MigrationJob:
        """Create a new migration job in PENDING state."""

        if not source_shard_id or not source_shard_id.strip():
            raise ValueError("source_shard_id must not be empty.")

        if not destination_shard_id or not destination_shard_id.strip():
            raise ValueError("destination_shard_id must not be empty.")

        if source_shard_id == destination_shard_id:
            raise ValueError("Source and destination shard IDs must differ.")

        migration_id = uuid4().hex
        started_at = self._now()

        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO migration_jobs (
                    migration_id,
                    source_shard_id,
                    destination_shard_id,
                    status,
                    started_at
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    migration_id,
                    source_shard_id,
                    destination_shard_id,
                    MigrationStatus.PENDING.value,
                    started_at,
                ),
            )

        return self.get_job(migration_id)

    def get_job(self, migration_id: str) -> MigrationJob:
        """Return one migration job by ID."""

        with self._lock, self._connect() as connection:
            row = connection.execute(
                """
                SELECT *
                FROM migration_jobs
                WHERE migration_id = ?
                """,
                (migration_id,),
            ).fetchone()

        if row is None:
            raise MigrationNotFoundError(f"Migration '{migration_id}' does not exist.")

        return self._from_row(row)

    def list_jobs(
        self,
        status: MigrationStatus | None = None,
    ) -> list[MigrationJob]:
        """Return migration jobs, optionally filtered by state."""

        with self._lock, self._connect() as connection:
            if status is None:
                rows = connection.execute(
                    """
                    SELECT *
                    FROM migration_jobs
                    ORDER BY started_at DESC, migration_id
                    """
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT *
                    FROM migration_jobs
                    WHERE status = ?
                    ORDER BY started_at DESC, migration_id
                    """,
                    (MigrationStatus(status).value,),
                ).fetchall()

        return [self._from_row(row) for row in rows]

    def transition(
        self,
        migration_id: str,
        target_status: MigrationStatus,
        *,
        verification_result: bool | None = None,
        error_message: str | None = None,
    ) -> MigrationJob:
        """Apply an allowed migration lifecycle transition."""

        target_status = MigrationStatus(target_status)

        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            try:
                row = connection.execute(
                    """
                    SELECT *
                    FROM migration_jobs
                    WHERE migration_id = ?
                    """,
                    (migration_id,),
                ).fetchone()

                if row is None:
                    raise MigrationNotFoundError(
                        f"Migration '{migration_id}' does not exist."
                    )

                current_status = MigrationStatus(row["status"])

                if target_status not in _ALLOWED_TRANSITIONS[current_status]:
                    raise InvalidMigrationTransitionError(
                        f"Cannot transition migration '{migration_id}' "
                        f"from {current_status.value} "
                        f"to {target_status.value}."
                    )

                if (
                    target_status == MigrationStatus.COMPLETED
                    and verification_result is not True
                ):
                    raise InvalidMigrationTransitionError(
                        "A migration can only complete after successful verification."
                    )

                if (
                    target_status == MigrationStatus.FAILED
                    and verification_result is not None
                    and verification_result
                ):
                    raise InvalidMigrationTransitionError(
                        "A failed migration cannot have successful verification."
                    )

                now = self._now()

                if target_status == MigrationStatus.PENDING:
                    connection.execute(
                        """
                        UPDATE migration_jobs
                        SET status = ?,
                            snapshot_offset = NULL,
                            last_processed_offset = 0,
                            processed_records = 0,
                            failed_records = 0,
                            started_at = ?,
                            completed_at = NULL,
                            verification_result = NULL,
                            error_message = NULL
                        WHERE migration_id = ?
                        """,
                        (
                            target_status.value,
                            now,
                            migration_id,
                        ),
                    )
                else:
                    completed_at = (
                        now
                        if target_status
                        in {
                            MigrationStatus.COMPLETED,
                            MigrationStatus.FAILED,
                        }
                        else None
                    )

                    connection.execute(
                        """
                        UPDATE migration_jobs
                        SET status = ?,
                            completed_at = ?,
                            verification_result = ?,
                            error_message = ?
                        WHERE migration_id = ?
                        """,
                        (
                            target_status.value,
                            completed_at,
                            (
                                int(verification_result)
                                if verification_result is not None
                                else None
                            ),
                            error_message,
                            migration_id,
                        ),
                    )

                connection.commit()

            except Exception:
                connection.rollback()
                raise

        return self.get_job(migration_id)

    def update_progress(
        self,
        migration_id: str,
        *,
        snapshot_offset: int | None = None,
        last_processed_offset: int | None = None,
        processed_records: int | None = None,
        failed_records: int | None = None,
    ) -> MigrationJob:
        """Persist monotonic snapshot and migration progress."""

        values = (
            snapshot_offset,
            last_processed_offset,
            processed_records,
            failed_records,
        )

        if any(value is not None and value < 0 for value in values):
            raise MigrationProgressError(
                "Migration offsets and counters cannot be negative."
            )

        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")

            try:
                row = connection.execute(
                    """
                    SELECT *
                    FROM migration_jobs
                    WHERE migration_id = ?
                    """,
                    (migration_id,),
                ).fetchone()

                if row is None:
                    raise MigrationNotFoundError(
                        f"Migration '{migration_id}' does not exist."
                    )

                current_status = MigrationStatus(row["status"])

                if current_status not in {
                    MigrationStatus.COPYING,
                    MigrationStatus.CATCHING_UP,
                }:
                    raise MigrationProgressError(
                        "Progress can only be updated while COPYING or CATCHING_UP."
                    )

                current_snapshot = row["snapshot_offset"]
                current_offset = row["last_processed_offset"]
                current_processed = row["processed_records"]
                current_failed = row["failed_records"]

                if (
                    current_snapshot is not None
                    and snapshot_offset is not None
                    and snapshot_offset != current_snapshot
                ):
                    raise MigrationProgressError(
                        "The snapshot watermark cannot be changed."
                    )

                new_snapshot = (
                    snapshot_offset if snapshot_offset is not None else current_snapshot
                )
                new_offset = (
                    last_processed_offset
                    if last_processed_offset is not None
                    else current_offset
                )
                new_processed = (
                    processed_records
                    if processed_records is not None
                    else current_processed
                )
                new_failed = (
                    failed_records if failed_records is not None else current_failed
                )

                if new_offset < current_offset:
                    raise MigrationProgressError(
                        "Last processed offset cannot move backwards."
                    )

                if new_snapshot is not None and new_offset < new_snapshot:
                    raise MigrationProgressError(
                        "Last processed offset cannot be below the snapshot watermark."
                    )

                if new_processed < current_processed:
                    raise MigrationProgressError(
                        "Processed record count cannot decrease."
                    )

                if new_failed < current_failed:
                    raise MigrationProgressError("Failed record count cannot decrease.")

                connection.execute(
                    """
                    UPDATE migration_jobs
                    SET snapshot_offset = ?,
                        last_processed_offset = ?,
                        processed_records = ?,
                        failed_records = ?
                    WHERE migration_id = ?
                    """,
                    (
                        new_snapshot,
                        new_offset,
                        new_processed,
                        new_failed,
                        migration_id,
                    ),
                )

                connection.commit()

            except Exception:
                connection.rollback()
                raise

        return self.get_job(migration_id)
