import logging

from fastapi import APIRouter, Response, status

from app.api.routes.tables import problem_response
from app.core.replication import REPLICATION_FACTOR
from app.observability.metrics import SHARD_REPLICA_COUNT
from app.schemas.shard import (
    ShardRegistration,
    ShardRegistrationResult,
)
from app.services.shard_lifecycle_service import (
    ShardGroupNotReadyError,
    activate_shard_group,
)
from app.services.shard_registry import (
    DuplicateLeaderError,
    DuplicateReplicaIdError,
    DuplicateShardAddressError,
    InvalidShardLifecycleTransitionError,
    ReplicaGroupFullError,
    ReplicaRoleConflictError,
    ShardGroupLifecycle,
    ShardReplicaSetChangedError,
    shard_registry,
)

router = APIRouter(
    prefix="/v1/internal/shards",
    tags=["Shard Registry"],
)
logger = logging.getLogger(__name__)


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=ShardRegistrationResult,
    response_model_by_alias=True,
    responses={
        200: {
            "model": ShardRegistrationResult,
            "description": "Shard registration refreshed",
        },
        400: {"description": "Invalid registration request"},
        409: {"description": "Shard registration conflict"},
    },
)
async def register_shard(
    payload: ShardRegistration,
    response: Response,
):
    """Register a new Shard or refresh an existing registration."""

    try:
        created, registration = shard_registry.register(payload)
    except (
        DuplicateShardAddressError,
        DuplicateReplicaIdError,
        DuplicateLeaderError,
        ReplicaGroupFullError,
        ReplicaRoleConflictError,
    ) as exc:
        return problem_response(
            status_code=status.HTTP_409_CONFLICT,
            title="Shard registration conflict",
            detail=str(exc),
        )

    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK

    replicas = shard_registry.get_replicas(registration.shard_id)
    for role in ("leader", "follower"):
        replica_count = sum(replica.role == role for replica in replicas)
        SHARD_REPLICA_COUNT.labels(
            shard_id=registration.shard_id,
            role=role,
        ).set(replica_count)

    if (
        shard_registry.get_lifecycle_state(registration.shard_id)
        == ShardGroupLifecycle.INITIALIZING
        and len(replicas) == REPLICATION_FACTOR
        and sum(replica.role == "leader" for replica in replicas) == 1
        and sum(replica.role == "follower" for replica in replicas)
        == REPLICATION_FACTOR - 1
    ):
        try:
            await activate_shard_group(registration.shard_id)
        except (
            ShardGroupNotReadyError,
            ShardReplicaSetChangedError,
            InvalidShardLifecycleTransitionError,
        ) as exc:
            logger.warning(
                "Shard group %s was not activated: %s",
                registration.shard_id,
                exc,
            )

    return ShardRegistrationResult(
        shardId=registration.shard_id,
        registered=True,
        virtualNodeCount=128,
    )


@router.get(
    "/{shard_id}/replicas",
    response_model=list[ShardRegistration],
    response_model_by_alias=True,
    responses={
        404: {"description": "Shard group not found"},
    },
)
def get_shard_replicas(shard_id: str):
    """Return all registered replicas of a logical shard group."""

    replicas = shard_registry.get_replicas(shard_id)

    if not replicas:
        return problem_response(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Shard group not found",
            detail=f"Shard group '{shard_id}' is not registered.",
        )

    return replicas
