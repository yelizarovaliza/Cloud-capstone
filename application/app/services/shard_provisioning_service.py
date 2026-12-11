import asyncio
import logging
from uuid import uuid4

from app.core.replication import REPLICATION_FACTOR
from app.services.shard_lifecycle_service import (
    ShardGroupNotReadyError,
    activate_shard_group,
)
from app.services.shard_provisioner import (
    ProvisioningRequest,
    ProvisioningResult,
    ReplicaSpec,
    ShardGroupProvisioner,
    ShardProvisioningError,
)
from app.services.shard_registry import (
    ShardGroupLifecycle,
    ShardRegistry,
    shard_registry,
)

logger = logging.getLogger(__name__)


class ShardProvisioningService:
    """Coordinate provisioning and activation of a complete shard group."""

    def __init__(
        self,
        provisioner: ShardGroupProvisioner,
        registry: ShardRegistry = shard_registry,
        registration_timeout_seconds: float = 60.0,
        polling_interval_seconds: float = 1.0,
    ) -> None:
        if registration_timeout_seconds <= 0:
            raise ValueError("Registration timeout must be positive.")

        if polling_interval_seconds <= 0:
            raise ValueError("Polling interval must be positive.")

        self.provisioner = provisioner
        self.registry = registry
        self.registration_timeout_seconds = registration_timeout_seconds
        self.polling_interval_seconds = polling_interval_seconds

    @staticmethod
    def _create_request(
        coordinator_url: str,
    ) -> ProvisioningRequest:
        """Generate unique IDs for one Leader and two Followers."""

        unique_id = uuid4().hex[:12]
        shard_id = f"shard-{unique_id}"

        return ProvisioningRequest(
            shard_id=shard_id,
            coordinator_url=coordinator_url.rstrip("/"),
            replicas=(
                ReplicaSpec(
                    replica_id=f"{unique_id}-leader",
                    role="leader",
                ),
                ReplicaSpec(
                    replica_id=f"{unique_id}-follower-1",
                    role="follower",
                ),
                ReplicaSpec(
                    replica_id=f"{unique_id}-follower-2",
                    role="follower",
                ),
            ),
        )

    @staticmethod
    def _validate_provisioning_result(
        request: ProvisioningRequest,
        result: ProvisioningResult,
    ) -> None:
        """Verify that the provisioner started the requested replicas."""

        if result.shard_id != request.shard_id:
            raise ShardProvisioningError("Provisioner returned an unexpected shard ID.")

        if len(result.replicas) != REPLICATION_FACTOR:
            raise ShardProvisioningError(
                f"Expected {REPLICATION_FACTOR} provisioned replicas, "
                f"received {len(result.replicas)}."
            )

        expected = {replica.replica_id: replica.role for replica in request.replicas}
        actual = {replica.replica_id: replica.role for replica in result.replicas}

        if actual != expected:
            raise ShardProvisioningError(
                "Provisioner returned unexpected replica IDs or roles."
            )

        if any(not replica.base_url.strip() for replica in result.replicas):
            raise ShardProvisioningError(
                "Provisioner returned a replica without a base URL."
            )

    async def _wait_for_registration(
        self,
        shard_id: str,
    ) -> None:
        """Wait until all replicas register with the Coordinator."""

        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.registration_timeout_seconds

        while loop.time() < deadline:
            replicas = await asyncio.to_thread(
                self.registry.get_replicas,
                shard_id,
            )

            if len(replicas) == REPLICATION_FACTOR:
                logger.info(
                    "All %s replicas registered for shard group %s.",
                    REPLICATION_FACTOR,
                    shard_id,
                )
                return

            await asyncio.sleep(self.polling_interval_seconds)

        replicas = await asyncio.to_thread(
            self.registry.get_replicas,
            shard_id,
        )

        raise ShardProvisioningError(
            f"Timed out waiting for shard group '{shard_id}' "
            f"registration: expected {REPLICATION_FACTOR} replicas, "
            f"found {len(replicas)}."
        )

    async def provision_group(
        self,
        coordinator_url: str,
    ) -> str:
        """Provision, register, verify, and activate a shard group."""

        request = self._create_request(coordinator_url)
        shard_id = request.shard_id

        created = await asyncio.to_thread(
            self.registry.create_group,
            shard_id,
        )

        if not created:
            raise ShardProvisioningError(f"Shard group '{shard_id}' already exists.")

        try:
            result = await self.provisioner.provision_group(request)

            self._validate_provisioning_result(request, result)

            await self._wait_for_registration(shard_id)

            # This is an async lifecycle operation: await it directly.
            state = await activate_shard_group(
                shard_id,
                registry=self.registry,
            )

            if state != ShardGroupLifecycle.ACTIVE:
                raise ShardProvisioningError(
                    f"Shard group '{shard_id}' was not activated."
                )

            logger.info(
                "Shard group %s provisioned and activated successfully.",
                shard_id,
            )

            return shard_id

        except Exception as exc:
            logger.exception(
                "Shard group provisioning failed for %s.",
                shard_id,
            )

            try:
                await self.provisioner.cleanup_group(shard_id)
            except Exception:
                logger.exception(
                    "Failed to clean up Docker resources for %s.",
                    shard_id,
                )

            try:
                current_state = await asyncio.to_thread(
                    self.registry.get_lifecycle_state,
                    shard_id,
                )

                if current_state in {
                    ShardGroupLifecycle.PROVISIONING,
                    ShardGroupLifecycle.INITIALIZING,
                }:
                    await asyncio.to_thread(
                        self.registry.set_lifecycle_state,
                        shard_id,
                        ShardGroupLifecycle.UNAVAILABLE,
                    )
            except Exception:
                logger.exception(
                    "Failed to update lifecycle state for %s.",
                    shard_id,
                )

            if isinstance(exc, ShardProvisioningError):
                raise

            if isinstance(exc, ShardGroupNotReadyError):
                raise ShardProvisioningError(
                    f"Shard group '{shard_id}' failed readiness checks."
                ) from exc

            raise ShardProvisioningError(
                f"Failed to provision shard group '{shard_id}'."
            ) from exc
