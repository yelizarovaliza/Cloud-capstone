from dataclasses import dataclass

from app.schemas.record_response import ReplicaRecordState
from app.services.shard_migration_registry import (
    MigrationStatus,
    ShardMigrationRegistry,
)
from app.storage.sqlite_record_store import SQLiteRecordStore


class MigrationCatchUpError(Exception):
    """Raised when replication catch-up cannot be completed."""


@dataclass(frozen=True)
class MigrationCatchUpResult:
    migration_id: str
    target_offset: int
    last_processed_offset: int
    records_processed: int


class ShardMigrationCatchUp:
    """Apply source replication events created after a migration snapshot."""

    def __init__(
        self,
        migration_registry: ShardMigrationRegistry,
    ) -> None:
        self.migration_registry = migration_registry

    def catch_up(
        self,
        migration_id: str,
        source_store: SQLiteRecordStore,
        destination_store: SQLiteRecordStore,
        moved_keys: set[tuple[str, str]],
    ) -> MigrationCatchUpResult:
        job = self.migration_registry.get_job(migration_id)

        if job is None:
            raise MigrationCatchUpError(f"Migration '{migration_id}' does not exist.")

        if job.source_shard_id != source_store.shard_id:
            raise MigrationCatchUpError(
                "Source store does not match the migration source shard."
            )

        if job.destination_shard_id != destination_store.shard_id:
            raise MigrationCatchUpError(
                "Destination store does not match the migration destination shard."
            )

        if job.snapshot_offset is None:
            raise MigrationCatchUpError(
                "Migration snapshot offset has not been recorded."
            )

        if job.status == MigrationStatus.COPYING:
            self.migration_registry.transition(
                migration_id,
                MigrationStatus.CATCHING_UP,
            )
        elif job.status != MigrationStatus.CATCHING_UP:
            raise MigrationCatchUpError(
                f"Cannot catch up migration in state {job.status.value}."
            )

        target_offset = source_store.get_last_offset(source_store.shard_id)

        events = source_store.get_events(
            source_store.shard_id,
            after_offset=job.snapshot_offset,
        )

        last_processed_offset = max(
            job.last_processed_offset,
            job.snapshot_offset,
        )
        records_processed = job.records_processed

        try:
            for event in events:
                if event.offset > target_offset:
                    break

                key = (event.table_name, event.partition_key)

                if key in moved_keys:
                    state = ReplicaRecordState(
                        tableName=event.table_name,
                        partitionKey=event.partition_key,
                        version=event.version,
                        recordVersion=event.record_version,
                        deleted=event.operation == "DELETE",
                        value=event.value,
                    )

                    destination_store.import_migration_state(state)
                    records_processed += 1

                last_processed_offset = event.offset

            self.migration_registry.update_progress(
                migration_id=migration_id,
                last_processed_offset=last_processed_offset,
                records_processed=records_processed,
            )

        except Exception as error:
            self.migration_registry.transition(
                migration_id,
                MigrationStatus.FAILED,
                error_message=str(error),
            )
            raise

        return MigrationCatchUpResult(
            migration_id=migration_id,
            target_offset=target_offset,
            last_processed_offset=last_processed_offset,
            records_processed=records_processed,
        )
