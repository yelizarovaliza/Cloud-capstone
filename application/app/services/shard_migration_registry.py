import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from threading import RLock
from uuid import uuid4

from app.core.config import settings
from app.observability.metrics import (
    MIGRATION_DURATION,
    MIGRATION_FAILURES,
    MIGRATION_JOBS,
    MIGRATION_RECORDS_PROCESSED,
)


class MigrationStatus(StrEnum):
    PENDING = "PENDING"
    COPYING = "COPYING"
    CATCHING_UP = "CATCHING_UP"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


ALLOWED_MIGRATION_TRANSITIONS = {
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
    MigrationStatus.COMPLETED: set(),
    MigrationStatus.FAILED: {
        MigrationStatus.COPYING,
    },
}


class MigrationNotFoundError(Exception):
    """Raised when a migration job does not exist."""


class InvalidMigrationTransitionError(Exception):
    """Raised when a migration state transition is not allowed."""


class InvalidMigrationProgressError(Exception):
    """Raised when migration progress moves backwards."""


@dataclass(frozen=True)
class MigrationJob:
    migration_id: str
    source_shard_id: str
    destination_shard_id: str
    status: MigrationStatus
    snapshot_offset: int | None
    last_processed_offset: int
    records_processed: int
    records_failed: int
    verification_passed: bool
    error_message: str | None
    created_at: str
    updated_at: str
    completed_at: str | None


class ShardMigrationRegistry:
    """Persist migration jobs and their lifecycle in SQLite."""

    def __init__(
        self,
        database_path: str | Path = ":memory:",
    ) -> None:
        path = str(database_path)

        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = sqlite3.connect(
            path,
            timeout=5.0,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._lock = RLock()
        self._initialize()
        self._refresh_migration_metrics()

    def _initialize(self) -> None:
        with self._lock:
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS shard_migrations (
                    migration_id TEXT PRIMARY KEY,
                    source_shard_id TEXT NOT NULL,
                    destination_shard_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    snapshot_offset INTEGER,
                    last_processed_offset INTEGER NOT NULL DEFAULT 0,
                    records_processed INTEGER NOT NULL DEFAULT 0,
                    records_failed INTEGER NOT NULL DEFAULT 0,
                    verification_passed INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    completed_at TEXT,
                    CHECK (source_shard_id != destination_shard_id),
                    CHECK (last_processed_offset >= 0),
                    CHECK (records_processed >= 0),
                    CHECK (records_failed >= 0),
                    CHECK (verification_passed IN (0, 1))
                )
                """
            )
            self._connection.commit()

    def _refresh_migration_metrics(self) -> None:
        """Refresh bounded-cardinality migration gauges from SQLite."""

        with self._lock:
            rows = self._connection.execute(
                """
                SELECT
                    status,
                    COUNT(*) AS job_count,
                    COALESCE(SUM(records_processed), 0) AS records_processed
                FROM shard_migrations
                GROUP BY status
                """
            ).fetchall()

        totals = {
            row["status"]: (
                row["job_count"],
                row["records_processed"],
            )
            for row in rows
        }

        for status in MigrationStatus:
            job_count, records_processed = totals.get(
                status.value,
                (0, 0),
            )

            MIGRATION_JOBS.labels(status=status.value).set(job_count)
            MIGRATION_RECORDS_PROCESSED.labels(status=status.value).set(
                records_processed
            )

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    @staticmethod
    def _job_from_row(row: sqlite3.Row) -> MigrationJob:
        return MigrationJob(
            migration_id=row["migration_id"],
            source_shard_id=row["source_shard_id"],
            destination_shard_id=row["destination_shard_id"],
            status=MigrationStatus(row["status"]),
            snapshot_offset=row["snapshot_offset"],
            last_processed_offset=row["last_processed_offset"],
            records_processed=row["records_processed"],
            records_failed=row["records_failed"],
            verification_passed=bool(row["verification_passed"]),
            error_message=row["error_message"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
        )

    def create_job(
        self,
        source_shard_id: str,
        destination_shard_id: str,
    ) -> MigrationJob:
        """Create a new migration job in PENDING state."""

        if not source_shard_id or not destination_shard_id:
            raise ValueError("Source and destination shard IDs are required.")

        if source_shard_id == destination_shard_id:
            raise ValueError("Source and destination shards must be different.")

        now = self._now()
        migration_id = uuid4().hex

        with self._lock:
            self._connection.execute(
                """
                INSERT INTO shard_migrations (
                    migration_id,
                    source_shard_id,
                    destination_shard_id,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    migration_id,
                    source_shard_id,
                    destination_shard_id,
                    MigrationStatus.PENDING.value,
                    now,
                    now,
                ),
            )
            self._connection.commit()

        job = self.get_job(migration_id)
        if job is None:
            raise RuntimeError("Created migration job could not be retrieved.")

        self._refresh_migration_metrics()
        return job

    def get_job(self, migration_id: str) -> MigrationJob | None:
        """Return one migration job by ID."""

        with self._lock:
            row = self._connection.execute(
                """
                SELECT *
                FROM shard_migrations
                WHERE migration_id = ?
                """,
                (migration_id,),
            ).fetchone()

        return self._job_from_row(row) if row is not None else None

    def list_jobs(
        self,
        status: MigrationStatus | str | None = None,
    ) -> list[MigrationJob]:
        """Return migration jobs, optionally filtered by status."""

        with self._lock:
            if status is None:
                rows = self._connection.execute(
                    """
                    SELECT *
                    FROM shard_migrations
                    ORDER BY created_at DESC
                    """
                ).fetchall()
            else:
                selected_status = MigrationStatus(status)
                rows = self._connection.execute(
                    """
                    SELECT *
                    FROM shard_migrations
                    WHERE status = ?
                    ORDER BY created_at DESC
                    """,
                    (selected_status.value,),
                ).fetchall()

        return [self._job_from_row(row) for row in rows]

    def transition(
        self,
        migration_id: str,
        target_status: MigrationStatus | str,
        error_message: str | None = None,
    ) -> MigrationJob:
        """Move a migration job to an allowed lifecycle state."""

        target = MigrationStatus(target_status)
        now = self._now()

        with self._lock:
            row = self._connection.execute(
                """
                SELECT *
                FROM shard_migrations
                WHERE migration_id = ?
                """,
                (migration_id,),
            ).fetchone()

            if row is None:
                raise MigrationNotFoundError(
                    f"Migration '{migration_id}' does not exist."
                )

            current = MigrationStatus(row["status"])

            if target not in ALLOWED_MIGRATION_TRANSITIONS[current]:
                raise InvalidMigrationTransitionError(
                    f"Migration '{migration_id}' cannot transition "
                    f"from {current.value} to {target.value}."
                )

            if target == MigrationStatus.COMPLETED and not bool(
                row["verification_passed"]
            ):
                raise InvalidMigrationTransitionError(
                    "Migration cannot complete before successful verification."
                )

            is_retry = (
                current == MigrationStatus.FAILED and target == MigrationStatus.COPYING
            )
            completed_at = now if target == MigrationStatus.COMPLETED else None

            self._connection.execute(
                """
                UPDATE shard_migrations
                SET status = ?,
                    snapshot_offset = ?,
                    last_processed_offset = ?,
                    records_processed = ?,
                    records_failed = ?,
                    verification_passed = ?,
                    error_message = ?,
                    updated_at = ?,
                    completed_at = ?
                WHERE migration_id = ?
                """,
                (
                    target.value,
                    None if is_retry else row["snapshot_offset"],
                    0 if is_retry else row["last_processed_offset"],
                    0 if is_retry else row["records_processed"],
                    0 if is_retry else row["records_failed"],
                    0 if is_retry else row["verification_passed"],
                    error_message,
                    now,
                    completed_at,
                    migration_id,
                ),
            )
            self._connection.commit()

        if target == MigrationStatus.FAILED and current != MigrationStatus.FAILED:
            MIGRATION_FAILURES.inc()

        if target in {
            MigrationStatus.COMPLETED,
            MigrationStatus.FAILED,
        }:
            created_at = datetime.fromisoformat(row["created_at"])
            finished_at = datetime.fromisoformat(now)
            duration_seconds = max(
                0.0,
                (finished_at - created_at).total_seconds(),
            )

            MIGRATION_DURATION.labels(outcome=target.value.lower()).observe(
                duration_seconds
            )

        self._refresh_migration_metrics()
        job = self.get_job(migration_id)
        if job is None:
            raise MigrationNotFoundError(
                f"Migration '{migration_id}' disappeared after transition."
            )

        return job

    def set_snapshot_offset(
        self,
        migration_id: str,
        snapshot_offset: int,
    ) -> MigrationJob:
        """Persist the source replication watermark for the snapshot."""

        if snapshot_offset < 0:
            raise ValueError("Snapshot offset cannot be negative.")

        with self._lock:
            row = self._connection.execute(
                """
                SELECT status, snapshot_offset
                FROM shard_migrations
                WHERE migration_id = ?
                """,
                (migration_id,),
            ).fetchone()

            if row is None:
                raise MigrationNotFoundError(
                    f"Migration '{migration_id}' does not exist."
                )

            if MigrationStatus(row["status"]) != MigrationStatus.COPYING:
                raise InvalidMigrationTransitionError(
                    "Snapshot offset can only be set while COPYING."
                )

            existing_offset = row["snapshot_offset"]
            if existing_offset is not None and existing_offset != snapshot_offset:
                raise InvalidMigrationProgressError(
                    "Snapshot offset cannot be changed once recorded."
                )

            self._connection.execute(
                """
                UPDATE shard_migrations
                SET snapshot_offset = ?, updated_at = ?
                WHERE migration_id = ?
                """,
                (snapshot_offset, self._now(), migration_id),
            )
            self._connection.commit()

        job = self.get_job(migration_id)
        if job is None:
            raise MigrationNotFoundError(migration_id)

        return job

    def update_progress(
        self,
        migration_id: str,
        last_processed_offset: int,
        records_processed: int,
        records_failed: int = 0,
    ) -> MigrationJob:
        """Persist monotonic migration progress."""

        if min(last_processed_offset, records_processed, records_failed) < 0:
            raise ValueError("Migration progress values cannot be negative.")

        with self._lock:
            row = self._connection.execute(
                """
                SELECT status, last_processed_offset,
                    records_processed, records_failed
                FROM shard_migrations
                WHERE migration_id = ?
                """,
                (migration_id,),
            ).fetchone()

            if row is None:
                raise MigrationNotFoundError(
                    f"Migration '{migration_id}' does not exist."
                )

            if MigrationStatus(row["status"]) not in {
                MigrationStatus.COPYING,
                MigrationStatus.CATCHING_UP,
            }:
                raise InvalidMigrationTransitionError(
                    "Progress can only be updated while COPYING or CATCHING_UP."
                )

            if (
                last_processed_offset < row["last_processed_offset"]
                or records_processed < row["records_processed"]
                or records_failed < row["records_failed"]
            ):
                raise InvalidMigrationProgressError(
                    "Migration progress counters cannot move backwards."
                )

            self._connection.execute(
                """
                UPDATE shard_migrations
                SET last_processed_offset = ?,
                    records_processed = ?,
                    records_failed = ?,
                    updated_at = ?
                WHERE migration_id = ?
                """,
                (
                    last_processed_offset,
                    records_processed,
                    records_failed,
                    self._now(),
                    migration_id,
                ),
            )
            self._connection.commit()

        job = self.get_job(migration_id)
        if job is None:
            raise MigrationNotFoundError(migration_id)

        self._refresh_migration_metrics()
        return job

    def set_verification_result(
        self,
        migration_id: str,
        passed: bool,
    ) -> MigrationJob:
        """Record destination verification while in VERIFYING state."""

        with self._lock:
            row = self._connection.execute(
                """
                SELECT status
                FROM shard_migrations
                WHERE migration_id = ?
                """,
                (migration_id,),
            ).fetchone()

            if row is None:
                raise MigrationNotFoundError(
                    f"Migration '{migration_id}' does not exist."
                )

            if MigrationStatus(row["status"]) != MigrationStatus.VERIFYING:
                raise InvalidMigrationTransitionError(
                    "Verification can only be recorded while VERIFYING."
                )

            self._connection.execute(
                """
                UPDATE shard_migrations
                SET verification_passed = ?,
                    updated_at = ?
                WHERE migration_id = ?
                """,
                (int(passed), self._now(), migration_id),
            )
            self._connection.commit()

        job = self.get_job(migration_id)
        if job is None:
            raise MigrationNotFoundError(migration_id)

        return job

    def close(self) -> None:
        """Close the SQLite connection."""

        with self._lock:
            self._connection.close()


migration_registry = ShardMigrationRegistry(
    settings.shard_migration_registry_db_path,
)
