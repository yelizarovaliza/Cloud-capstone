from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from app.core.replication import READ_QUORUM, REPLICATION_FACTOR
from app.schemas.record_response import Record, ReplicaRecordState
from app.schemas.record_version import compare_versions
from app.schemas.shard import ShardRegistration
from app.services.record_errors import ShardUnavailableError
from app.services.shard_client import ShardHttpClient
from app.services.shard_registry import shard_registry
from app.services.shard_router import (
    NoRegisteredShardsError,
    ShardRouter,
)


class ShardClientProtocol(Protocol):
    def create(
        self,
        base_url: str,
        table_name: str,
        partition_key: str,
        value: dict,
    ) -> Record: ...

    def read(
        self,
        base_url: str,
        table_name: str,
        partition_key: str,
    ) -> Record | None: ...

    def read_versioned(
        self,
        base_url: str,
        table_name: str,
        partition_key: str,
    ) -> ReplicaRecordState: ...

    def exists(
        self,
        base_url: str,
        table_name: str,
        partition_key: str,
    ) -> bool: ...

    def delete(
        self,
        base_url: str,
        table_name: str,
        partition_key: str,
    ) -> bool: ...


class RoutingRecordBackend:
    """Routes record operations to the responsible Shard."""

    def __init__(
        self,
        router: ShardRouter | None = None,
        client: ShardClientProtocol | None = None,
    ) -> None:
        self.router = router or ShardRouter(shard_registry)
        self.client = client or ShardHttpClient()

    def _resolve(self, table_name: str, partition_key: str) -> str:
        try:
            registration = self.router.resolve(
                table_name,
                partition_key,
            )
        except NoRegisteredShardsError as exc:
            raise ShardUnavailableError("No responsible Shard is registered.") from exc

        return str(registration.base_url).rstrip("/")

    def _resolve_replicas(
        self,
        table_name: str,
        partition_key: str,
    ) -> list[ShardRegistration]:
        try:
            leader = self.router.resolve(table_name, partition_key)
        except NoRegisteredShardsError as exc:
            raise ShardUnavailableError("No responsible Shard is registered.") from exc

        replicas = self.router.registry.get_replicas(leader.shard_id)
        if len(replicas) != REPLICATION_FACTOR:
            raise ShardUnavailableError(
                f"Shard group '{leader.shard_id}' must have exactly "
                f"{REPLICATION_FACTOR} registered replicas."
            )
        return replicas

    def create(
        self,
        table_name: str,
        partition_key: str,
        value: dict,
    ) -> Record:
        base_url = self._resolve(table_name, partition_key)

        return self.client.create(
            base_url,
            table_name,
            partition_key,
            value,
        )

    def read(
        self,
        table_name: str,
        partition_key: str,
    ) -> Record | None:
        replicas = self._resolve_replicas(table_name, partition_key)

        with ThreadPoolExecutor(max_workers=READ_QUORUM) as executor:
            futures = [
                executor.submit(
                    self.client.read_versioned,
                    str(replica.base_url).rstrip("/"),
                    table_name,
                    partition_key,
                )
                for replica in replicas
            ]

            states: list[ReplicaRecordState] = []
            unavailable = False
            for future in futures:
                try:
                    state = future.result()
                except ShardUnavailableError:
                    unavailable = True
                    continue

                if (
                    state.table_name != table_name
                    or state.partition_key != partition_key
                ):
                    unavailable = True
                    continue
                states.append(state)

        if unavailable or len(states) != READ_QUORUM:
            raise ShardUnavailableError("The required read quorum is unavailable.")

        newest_version = max(
            (state.record_version for state in states),
            key=lambda version: version.comparison_key(),
        )
        newest_states = [
            state
            for state in states
            if compare_versions(state.record_version, newest_version) == 0
        ]
        latest = newest_states[0]
        if any(
            state.deleted != latest.deleted or state.value != latest.value
            for state in newest_states[1:]
        ):
            raise ShardUnavailableError(
                "Replicas returned conflicting states for the newest version."
            )

        if latest.deleted or latest.value is None:
            return None

        return Record(
            tableName=latest.table_name,
            partitionKey=latest.partition_key,
            value=latest.value,
        )

    def exists(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        return self.read(table_name, partition_key) is not None

    def delete(
        self,
        table_name: str,
        partition_key: str,
    ) -> bool:
        base_url = self._resolve(table_name, partition_key)

        return self.client.delete(
            base_url,
            table_name,
            partition_key,
        )
