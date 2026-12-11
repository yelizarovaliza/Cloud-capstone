from app.services.shard_readiness_checker import (
    ReadinessResult,
    ShardReadinessChecker,
    shard_readiness_checker,
)
from app.services.shard_registry import (
    ShardGroupLifecycle,
    ShardRegistry,
    shard_registry,
)


class ShardGroupNotReadyError(Exception):
    """Raised when a shard group fails its replica health checks."""

    def __init__(self, shard_id: str, result: ReadinessResult) -> None:
        self.result = result
        super().__init__(
            f"Shard group '{shard_id}' is not ready: {result.replica_errors}"
        )


async def activate_shard_group(
    shard_id: str,
    registry: ShardRegistry = shard_registry,
    readiness_checker: ShardReadinessChecker = shard_readiness_checker,
) -> ShardGroupLifecycle:
    replicas = registry.get_replicas(shard_id)
    result = await readiness_checker.check_group(shard_id, replicas)
    if not result.ready:
        raise ShardGroupNotReadyError(shard_id, result)

    return registry.activate_group(shard_id, replicas)
