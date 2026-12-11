import asyncio
import logging

from app.core.replication import REPLICATION_FACTOR
from app.services.shard_readiness_checker import (
    ReadinessResult,
    ShardReadinessChecker,
    shard_readiness_checker,
)
from app.services.shard_registry import (
    IncompleteShardGroupError,
    InvalidShardLifecycleTransitionError,
    ShardGroupLifecycle,
    ShardRegistry,
    ShardReplicaSetChangedError,
    shard_registry,
)

logger = logging.getLogger(__name__)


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
    """Activate a group only after all registered replicas pass readiness."""

    replicas = registry.get_replicas(shard_id)

    if len(replicas) != REPLICATION_FACTOR:
        raise ShardGroupNotReadyError(
            shard_id,
            ReadinessResult(
                ready=False,
                replica_errors={
                    "<group>": (
                        f"Expected {REPLICATION_FACTOR} replicas, "
                        f"found {len(replicas)}."
                    )
                },
            ),
        )

    result = await readiness_checker.check_group(shard_id, replicas)

    if not result.ready:
        raise ShardGroupNotReadyError(shard_id, result)

    state = registry.activate_group(shard_id, replicas)

    if state == ShardGroupLifecycle.ACTIVE:
        created = registry.bootstrap_committed_topology(shard_id)

        if created:
            logger.info(
                "Shard group %s bootstrapped as the initial committed topology.",
                shard_id,
            )

    return state


async def reconcile_initializing_shard_groups(
    registry: ShardRegistry = shard_registry,
    readiness_checker: ShardReadinessChecker = shard_readiness_checker,
) -> None:
    """
    Reconcile INITIALIZING groups and bootstrap the first ACTIVE group
    after Coordinator restart when committed topology is still empty.
    """

    for leader in registry.get_all():
        shard_id = leader.shard_id
        lifecycle_state = registry.get_lifecycle_state(shard_id)

        if lifecycle_state == ShardGroupLifecycle.ACTIVE:
            if registry.get_topology("committed"):
                continue

            replicas = registry.get_replicas(shard_id)

            try:
                result = await readiness_checker.check_group(shard_id, replicas)

                if not result.ready:
                    logger.info(
                        "Active shard group %s cannot bootstrap topology: %s",
                        shard_id,
                        result.replica_errors,
                    )
                    continue

                created = registry.bootstrap_committed_topology(shard_id)

                if created:
                    logger.info(
                        "Restored initial committed topology with shard group %s.",
                        shard_id,
                    )

            except Exception:
                logger.exception(
                    "Failed to bootstrap committed topology for shard group %s.",
                    shard_id,
                )

            continue

        if lifecycle_state != ShardGroupLifecycle.INITIALIZING:
            continue

        try:
            state = await activate_shard_group(
                shard_id,
                registry=registry,
                readiness_checker=readiness_checker,
            )
        except (
            ShardGroupNotReadyError,
            ShardReplicaSetChangedError,
            InvalidShardLifecycleTransitionError,
            IncompleteShardGroupError,
        ) as exc:
            logger.info(
                "Shard group %s is not ready for activation yet: %s",
                shard_id,
                exc,
            )
            continue
        except Exception:
            logger.exception(
                "Unexpected error while checking shard group %s readiness.",
                shard_id,
            )
            continue

        if state == ShardGroupLifecycle.ACTIVE:
            logger.info(
                "Shard group %s became ACTIVE after readiness checks.",
                shard_id,
            )


async def run_shard_readiness_worker(
    registry: ShardRegistry = shard_registry,
    readiness_checker: ShardReadinessChecker = shard_readiness_checker,
    interval_seconds: float = 2.0,
) -> None:
    """
    Periodically retry activation of INITIALIZING shard groups.

    A single worker processes groups sequentially. This prevents overlapping
    readiness checks for the same group inside this Coordinator process.
    """

    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be greater than zero.")

    logger.info(
        "Shard readiness worker started; polling interval: %.2f seconds.",
        interval_seconds,
    )

    while True:
        await reconcile_initializing_shard_groups(
            registry=registry,
            readiness_checker=readiness_checker,
        )
        await asyncio.sleep(interval_seconds)
