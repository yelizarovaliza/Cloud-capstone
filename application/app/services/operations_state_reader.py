from app.core.replication import REPLICATION_FACTOR
from app.schemas.operations_agent import (
    OperationsAgentInput,
    OperationsMigrationState,
    OperationsReplicaState,
    OperationsShardGroupState,
)
from app.services.shard_migration_registry import ShardMigrationRegistry
from app.services.shard_registry import ShardRegistry


class OperationsStateReader:
    """Collects operational state without executing mutations."""

    def __init__(
        self,
        shard_registry: ShardRegistry,
        migration_registry: ShardMigrationRegistry,
    ) -> None:
        self.shard_registry = shard_registry
        self.migration_registry = migration_registry

    @staticmethod
    def _value(value: object) -> str:
        return str(getattr(value, "value", value))

    def read_shard_groups(self) -> list[OperationsShardGroupState]:
        leaders = self.shard_registry.get_all()
        shard_ids = {leader.shard_id for leader in leaders}

        for topology in ("committed", "target"):
            shard_ids.update(self.shard_registry.get_topology(topology))

        groups = []

        for shard_id in sorted(shard_ids):
            replicas = self.shard_registry.get_replicas(shard_id)
            lifecycle = self.shard_registry.get_lifecycle_state(shard_id)

            groups.append(
                OperationsShardGroupState(
                    shard_id=shard_id,
                    lifecycle_state=(
                        self._value(lifecycle) if lifecycle is not None else "UNKNOWN"
                    ),
                    replicas=[
                        OperationsReplicaState(
                            replica_id=replica.replica_id,
                            role=replica.role,
                        )
                        for replica in replicas
                    ],
                    missing_replica_count=max(
                        0,
                        REPLICATION_FACTOR - len(replicas),
                    ),
                )
            )

        return groups

    def read_migrations(self) -> list[OperationsMigrationState]:
        jobs = self.migration_registry.list_jobs()

        return [
            OperationsMigrationState(
                migration_id=job.migration_id,
                status=self._value(job.status),
                source_shard_id=job.source_shard_id,
                destination_shard_id=job.destination_shard_id,
            )
            for job in jobs
        ]

    def read_state(self) -> OperationsAgentInput:
        groups = self.read_shard_groups()
        migrations = self.read_migrations()

        active_groups = sum(group.lifecycle_state == "ACTIVE" for group in groups)
        unavailable_groups = sum(
            group.lifecycle_state == "UNAVAILABLE" for group in groups
        )
        unavailable_replicas = sum(group.missing_replica_count for group in groups)
        failed_migrations = sum(
            migration.status == "FAILED" for migration in migrations
        )
        incomplete_migrations = sum(
            migration.status not in {"COMPLETED", "FAILED"} for migration in migrations
        )

        return OperationsAgentInput(
            active_shard_groups=active_groups,
            unavailable_replicas=unavailable_replicas,
            failed_migrations=failed_migrations,
            incomplete_migrations=incomplete_migrations,
            unavailable_shard_groups=unavailable_groups,
            shard_groups=groups,
            migrations=migrations,
        )
