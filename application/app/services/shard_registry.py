from threading import RLock

from app.core.replication import REPLICATION_FACTOR
from app.schemas.shard import ShardRegistration


class DuplicateShardAddressError(Exception):
    """Raised when another replica already uses the same base URL."""


class DuplicateReplicaIdError(Exception):
    """Raised when a replica ID is already registered in a shard group."""


class DuplicateLeaderError(Exception):
    """Raised when a shard group already has a Leader."""


class ReplicaRoleConflictError(Exception):
    """Raised when an existing replica attempts to change its role."""


class ReplicaGroupFullError(Exception):
    """Raised when a replica group exceeds its configured replication factor."""


class ShardRegistry:
    """In-memory registry of logical shard groups and their replicas."""

    def __init__(self) -> None:
        self._shards: dict[str, dict[str, ShardRegistration]] = {}
        self._lock = RLock()

    def register(
        self,
        registration: ShardRegistration,
    ) -> tuple[bool, ShardRegistration]:
        """Register a replica or refresh its existing registration."""

        shard_id = registration.shard_id
        replica_id = registration.replica_id
        base_url = str(registration.base_url).rstrip("/")

        normalized = ShardRegistration(
            shardId=shard_id,
            replicaId=replica_id,
            role=registration.role,
            baseUrl=base_url,
        )

        with self._lock:
            for existing_shard_id, replicas in self._shards.items():
                for existing_replica in replicas.values():
                    existing_url = str(existing_replica.base_url).rstrip("/")

                    if (
                        existing_replica.replica_id == replica_id
                        and existing_shard_id != shard_id
                    ):
                        raise DuplicateReplicaIdError(
                            f"Replica ID '{replica_id}' is already registered "
                            f"in shard '{existing_shard_id}'."
                        )

                    if existing_url == base_url and (
                        existing_shard_id != shard_id
                        or existing_replica.replica_id != replica_id
                    ):
                        raise DuplicateShardAddressError(
                            f"Address '{base_url}' is already registered."
                        )

            replicas = self._shards.get(shard_id, {})
            existing = replicas.get(replica_id)

            if existing is not None:
                if existing.role != registration.role:
                    raise ReplicaRoleConflictError(
                        f"Replica '{replica_id}' cannot change its role "
                        f"from '{existing.role}' to '{registration.role}'."
                    )

                self._shards[shard_id][replica_id] = normalized
                return False, normalized

            if registration.role == "leader" and any(
                replica.role == "leader" for replica in replicas.values()
            ):
                raise DuplicateLeaderError(
                    f"Shard group '{shard_id}' already has a Leader."
                )

            if len(replicas) >= REPLICATION_FACTOR:
                raise ReplicaGroupFullError(
                    f"Shard group '{shard_id}' already has "
                    f"{REPLICATION_FACTOR} replicas."
                )

            if shard_id not in self._shards:
                self._shards[shard_id] = {}

            self._shards[shard_id][replica_id] = normalized

            return True, normalized

    def get(self, shard_id: str) -> ShardRegistration | None:
        """Return the Leader of a logical shard group."""

        with self._lock:
            replicas = self._shards.get(shard_id, {})

            for replica in replicas.values():
                if replica.role == "leader":
                    return replica

            return None

    def get_replicas(self, shard_id: str) -> list[ShardRegistration]:
        """Return all registered replicas of a logical shard group."""

        with self._lock:
            replicas = self._shards.get(shard_id, {})
            return list(replicas.values())

    def get_all(self) -> list[ShardRegistration]:
        """Return one Leader per logical shard group."""

        with self._lock:
            leaders = []

            for replicas in self._shards.values():
                for replica in replicas.values():
                    if replica.role == "leader":
                        leaders.append(replica)
                        break

            return leaders

    def clear(self) -> None:
        """Remove all registered replicas."""

        with self._lock:
            self._shards.clear()


shard_registry = ShardRegistry()
