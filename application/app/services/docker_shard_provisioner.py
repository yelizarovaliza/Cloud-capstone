import asyncio
import logging
import re
from typing import Any

import docker
from docker.errors import DockerException, NotFound

from app.services.shard_provisioner import (
    ProvisionedReplica,
    ProvisioningRequest,
    ProvisioningResult,
    ShardGroupProvisioner,
    ShardProvisioningError,
)

logger = logging.getLogger(__name__)


class DockerShardGroupProvisioner(ShardGroupProvisioner):
    """Provision local shard groups using the Docker Engine API."""

    MANAGED_LABEL = "cloud-capstone.managed"
    SHARD_ID_LABEL = "cloud-capstone.shard-id"
    REPLICA_ID_LABEL = "cloud-capstone.replica-id"

    def __init__(
        self,
        image: str,
        network: str,
        docker_client: Any | None = None,
        container_prefix: str = "capstone",
    ) -> None:
        if not image.strip():
            raise ValueError("Docker image must not be empty.")

        if not network.strip():
            raise ValueError("Docker network must not be empty.")

        if not container_prefix.strip():
            raise ValueError("Container prefix must not be empty.")

        self.image = image
        self.network = network
        self.container_prefix = container_prefix
        self._client = docker_client or docker.from_env()

    @staticmethod
    def _safe_identifier(value: str) -> str:
        """Convert an identifier into a Docker-compatible name segment."""

        normalized = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value.strip())
        normalized = normalized.strip("-.").lower()

        if not normalized:
            raise ValueError("Identifier must contain valid characters.")

        return normalized

    def _container_name(self, shard_id: str, replica_id: str) -> str:
        return (
            f"{self.container_prefix}-"
            f"{self._safe_identifier(shard_id)}-"
            f"{self._safe_identifier(replica_id)}"
        )

    def _volume_name(self, shard_id: str, replica_id: str) -> str:
        return f"{self._container_name(shard_id, replica_id)}-data"

    def _provision_group_sync(
        self,
        request: ProvisioningRequest,
    ) -> ProvisioningResult:
        provisioned: list[ProvisionedReplica] = []

        try:
            self._client.images.get(self.image)

            self._client.networks.get(self.network)

            for replica in request.replicas:
                container_name = self._container_name(
                    request.shard_id,
                    replica.replica_id,
                )
                volume_name = self._volume_name(
                    request.shard_id,
                    replica.replica_id,
                )
                base_url = f"http://{container_name}:8000"

                labels = {
                    self.MANAGED_LABEL: "true",
                    self.SHARD_ID_LABEL: request.shard_id,
                    self.REPLICA_ID_LABEL: replica.replica_id,
                }

                volume = self._client.volumes.create(
                    name=volume_name,
                    labels=labels,
                )

                container = self._client.containers.run(
                    image=self.image,
                    name=container_name,
                    detach=True,
                    command=[
                        "uvicorn",
                        "app.shard.main:app",
                        "--host",
                        "0.0.0.0",
                        "--port",
                        "8000",
                    ],
                    environment={
                        "SHARD_ID": request.shard_id,
                        "SHARD_REPLICA_ID": replica.replica_id,
                        "SHARD_ROLE": replica.role,
                        "SHARD_BASE_URL": base_url,
                        "COORDINATOR_URL": request.coordinator_url,
                        "SHARD_DB_PATH": "/data/shard.sqlite3",
                    },
                    volumes={
                        volume.name: {
                            "bind": "/data",
                            "mode": "rw",
                        }
                    },
                    network=self.network,
                    labels=labels,
                    restart_policy={"Name": "unless-stopped"},
                )

                logger.info(
                    "Started shard replica container %s (container id: %s).",
                    container_name,
                    container.short_id,
                )

                provisioned.append(
                    ProvisionedReplica(
                        replica_id=replica.replica_id,
                        role=replica.role,
                        base_url=base_url,
                    )
                )

            return ProvisioningResult(
                shard_id=request.shard_id,
                replicas=tuple(provisioned),
            )

        except Exception as exc:
            logger.exception(
                "Failed to provision shard group %s.",
                request.shard_id,
            )

            self._cleanup_group_sync(request.shard_id)

            raise ShardProvisioningError(
                f"Failed to provision shard group '{request.shard_id}'."
            ) from exc

    def _cleanup_group_sync(self, shard_id: str) -> None:
        """Remove only containers and volumes belonging to this group."""

        filters = {
            "label": [
                f"{self.MANAGED_LABEL}=true",
                f"{self.SHARD_ID_LABEL}={shard_id}",
            ]
        }

        try:
            containers = self._client.containers.list(
                all=True,
                filters=filters,
            )

            for container in containers:
                try:
                    container.remove(force=True, v=True)
                except NotFound:
                    continue

            volumes = self._client.volumes.list(filters=filters)

            for volume in volumes:
                try:
                    volume.remove(force=True)
                except NotFound:
                    continue

            logger.info(
                "Cleaned up Docker resources for shard group %s.",
                shard_id,
            )

        except DockerException as exc:
            logger.exception(
                "Docker cleanup failed for shard group %s.",
                shard_id,
            )
            raise ShardProvisioningError(
                f"Failed to clean up shard group '{shard_id}'."
            ) from exc

    async def provision_group(
        self,
        request: ProvisioningRequest,
    ) -> ProvisioningResult:
        """Start all replicas without blocking the event loop."""

        return await asyncio.to_thread(
            self._provision_group_sync,
            request,
        )

    async def cleanup_group(self, shard_id: str) -> None:
        """Remove resources created for an incomplete shard group."""

        await asyncio.to_thread(
            self._cleanup_group_sync,
            shard_id,
        )
