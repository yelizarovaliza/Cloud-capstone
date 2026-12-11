import logging
import secrets
from functools import lru_cache

from fastapi import APIRouter, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.api.routes.tables import problem_response
from app.core.config import settings
from app.observability.metrics import SHARD_REPLICA_COUNT
from app.schemas.shard import (
    ShardRegistration,
    ShardRegistrationResult,
)
from app.services.docker_shard_provisioner import DockerShardGroupProvisioner
from app.services.shard_provisioner import ShardProvisioningError
from app.services.shard_provisioning_service import ShardProvisioningService
from app.services.shard_registry import (
    DuplicateLeaderError,
    DuplicateReplicaIdError,
    DuplicateShardAddressError,
    ReplicaGroupFullError,
    ReplicaRoleConflictError,
    ShardGroupLifecycle,
    shard_registry,
)

router = APIRouter(
    prefix="/v1/internal/shards",
    tags=["Shard Registry"],
)
logger = logging.getLogger(__name__)


class ShardProvisioningResponse(BaseModel):
    """Result of provisioning a logical shard group."""

    model_config = ConfigDict(populate_by_name=True)

    shard_id: str = Field(alias="shardId")
    lifecycle_state: ShardGroupLifecycle = Field(alias="lifecycleState")
    replica_count: int = Field(alias="replicaCount")


@lru_cache(maxsize=1)
def get_provisioning_service() -> ShardProvisioningService:
    """Create the local Docker provisioning service once."""

    if not settings.shard_image:
        raise RuntimeError("SHARD_IMAGE is not configured.")

    if not settings.docker_network_name:
        raise RuntimeError("DOCKER_NETWORK_NAME is not configured.")

    provisioner = DockerShardGroupProvisioner(
        image=settings.shard_image,
        network=settings.docker_network_name,
    )

    return ShardProvisioningService(
        provisioner=provisioner,
        registry=shard_registry,
    )


@router.post(
    "/provision",
    status_code=status.HTTP_201_CREATED,
    response_model=ShardProvisioningResponse,
    response_model_by_alias=True,
    responses={
        401: {"description": "Invalid provisioning token"},
        502: {"description": "Shard provisioning failed"},
        503: {"description": "Provisioning is not configured"},
    },
)
async def provision_shard_group(
    provisioning_token: str | None = Header(
        default=None,
        alias="X-Provisioning-Token",
    ),
) -> ShardProvisioningResponse:
    """Provision and activate one Leader plus two Followers."""

    expected_token = settings.shard_provisioning_token

    if not expected_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Shard provisioning authentication is not configured.",
        )

    if provisioning_token is None or not secrets.compare_digest(
        provisioning_token,
        expected_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid provisioning token.",
        )

    try:
        service = get_provisioning_service()
    except (RuntimeError, Exception) as exc:
        logger.exception("Shard provisioning is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Shard provisioning is not available.",
        ) from exc

    try:
        shard_id = await service.provision_group(
            coordinator_url=settings.coordinator_url,
        )
    except ShardProvisioningError as exc:
        logger.exception("Shard group provisioning failed.")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    replicas = shard_registry.get_replicas(shard_id)
    lifecycle_state = shard_registry.get_lifecycle_state(shard_id)

    for role in ("leader", "follower"):
        replica_count = sum(replica.role == role for replica in replicas)
        SHARD_REPLICA_COUNT.labels(
            shard_id=shard_id,
            role=role,
        ).set(replica_count)

    logger.info(
        "Shard group %s provisioned successfully with %s replicas.",
        shard_id,
        len(replicas),
    )

    return ShardProvisioningResponse(
        shardId=shard_id,
        lifecycleState=lifecycle_state,
        replicaCount=len(replicas),
    )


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
def register_shard(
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

    logger.info(
        "Registered shard replica %s for group %s. Current replica count: %s.",
        registration.replica_id,
        registration.shard_id,
        len(replicas),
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
