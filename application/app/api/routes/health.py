from fastapi import APIRouter

from app.core.replication import REPLICATION_FACTOR
from app.services.shard_readiness_checker import shard_readiness_checker
from app.services.shard_registry import (
    ShardGroupLifecycle,
    shard_registry,
)

router = APIRouter()


@router.get("/health", tags=["Health"])
async def health_check() -> dict:
    """Report Coordinator process health and committed group readiness."""

    committed_shard_ids = shard_registry.get_topology("committed")
    group_results = []

    for shard_id in committed_shard_ids:
        replicas = shard_registry.get_replicas(shard_id)
        lifecycle = shard_registry.get_lifecycle_state(shard_id)

        replica_errors = {}

        leaders = sum(replica.role == "leader" for replica in replicas)
        followers = sum(replica.role == "follower" for replica in replicas)

        if (
            len(replicas) != REPLICATION_FACTOR
            or leaders != 1
            or followers != REPLICATION_FACTOR - 1
        ):
            replica_errors["<group>"] = (
                f"Expected one Leader and {REPLICATION_FACTOR - 1} "
                f"Followers, found {leaders} Leaders and {followers} Followers."
            )
        elif lifecycle != ShardGroupLifecycle.ACTIVE:
            replica_errors["<group>"] = f"Expected ACTIVE lifecycle, got {lifecycle}."
        else:
            result = await shard_readiness_checker.check_group(
                shard_id,
                replicas,
            )
            replica_errors.update(result.replica_errors)

        group_results.append(
            {
                "shardId": shard_id,
                "lifecycleState": (
                    lifecycle.value if lifecycle is not None else "UNKNOWN"
                ),
                "replicaCount": len(replicas),
                "ready": not replica_errors,
                "replicaErrors": replica_errors,
            }
        )

    ready_groups = sum(group["ready"] for group in group_results)
    groups_ready = bool(committed_shard_ids) and ready_groups == len(
        committed_shard_ids
    )

    return {
        "status": "ok",
        "processHealthy": True,
        "ready": groups_ready,
        "committedShardGroups": len(committed_shard_ids),
        "readyShardGroups": ready_groups,
        "shardGroups": group_results,
    }


@router.get("/version", tags=["Health"])
def version_info() -> dict[str, str]:
    """Return application and build version information."""

    from app.core.config import settings

    return {
        "applicationName": settings.app_name,
        "version": settings.app_version,
        "buildIdentifier": settings.build_identifier,
    }
