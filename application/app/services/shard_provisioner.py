from dataclasses import dataclass
from typing import Literal, Protocol

ReplicaRole = Literal["leader", "follower"]


@dataclass(frozen=True)
class ReplicaSpec:
    """Describe one replica without depending on its runtime."""

    replica_id: str
    role: ReplicaRole


@dataclass(frozen=True)
class ProvisioningRequest:
    """Describe the complete logical shard group to provision."""

    shard_id: str
    coordinator_url: str
    replicas: tuple[ReplicaSpec, ...]

    def __post_init__(self) -> None:
        if not self.shard_id:
            raise ValueError("shard_id must not be empty.")

        if not self.coordinator_url:
            raise ValueError("coordinator_url must not be empty.")

        if len(self.replicas) != 3:
            raise ValueError("A shard group must contain exactly three replicas.")

        replica_ids = [replica.replica_id for replica in self.replicas]

        if len(set(replica_ids)) != 3 or any(not item for item in replica_ids):
            raise ValueError("Replica IDs must be non-empty and unique.")

        roles = [replica.role for replica in self.replicas]

        if roles.count("leader") != 1 or roles.count("follower") != 2:
            raise ValueError("A shard group must contain one Leader and two Followers.")


@dataclass(frozen=True)
class ProvisionedReplica:
    """Describe a replica successfully started by a provisioner."""

    replica_id: str
    role: ReplicaRole
    base_url: str


@dataclass(frozen=True)
class ProvisioningResult:
    """Describe the result of provisioning a logical shard group."""

    shard_id: str
    replicas: tuple[ProvisionedReplica, ...]


class ShardProvisioningError(Exception):
    """Raised when a shard group cannot be provisioned."""


class ShardGroupProvisioner(Protocol):
    """Runtime-independent contract for provisioning shard groups."""

    async def provision_group(
        self,
        request: ProvisioningRequest,
    ) -> ProvisioningResult:
        """Start all replicas and return their runtime addresses."""
        ...

    async def cleanup_group(
        self,
        shard_id: str,
    ) -> None:
        """Remove resources created for an incomplete shard group."""
        ...
