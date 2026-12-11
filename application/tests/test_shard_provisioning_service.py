import asyncio

import pytest

from app.schemas.shard import ShardRegistration
from app.services import shard_provisioning_service as provisioning_module
from app.services.shard_provisioner import (
    ProvisionedReplica,
    ProvisioningRequest,
    ProvisioningResult,
    ShardProvisioningError,
)
from app.services.shard_provisioning_service import ShardProvisioningService
from app.services.shard_registry import (
    ShardGroupLifecycle,
    ShardRegistry,
)


class FakeProvisioner:
    def __init__(self, registry, fail=False, invalid_result=False):
        self.registry = registry
        self.fail = fail
        self.invalid_result = invalid_result
        self.cleaned_groups = []
        self.requests = []

    async def provision_group(self, request: ProvisioningRequest):
        self.requests.append(request)

        if self.fail:
            raise ShardProvisioningError("Docker provisioning failed.")

        replicas = []

        for index, replica in enumerate(request.replicas):
            base_url = f"http://127.0.0.1:{9000 + index}"

            self.registry.register(
                ShardRegistration(
                    shardId=request.shard_id,
                    replicaId=replica.replica_id,
                    role=replica.role,
                    baseUrl=base_url,
                )
            )

            replicas.append(
                ProvisionedReplica(
                    replica_id=replica.replica_id,
                    role=replica.role,
                    base_url=base_url,
                )
            )

        if self.invalid_result:
            replicas.pop()

        return ProvisioningResult(
            shard_id=request.shard_id,
            replicas=tuple(replicas),
        )

    async def cleanup_group(self, shard_id: str):
        self.cleaned_groups.append(shard_id)


@pytest.fixture
def registry():
    instance = ShardRegistry()
    yield instance
    instance.close()


def activate_group(shard_id, registry):
    replicas = registry.get_replicas(shard_id)
    state = registry.activate_group(shard_id, replicas)

    if state == ShardGroupLifecycle.ACTIVE:
        registry.bootstrap_committed_topology(shard_id)

    return state


def test_create_request_generates_one_leader_and_two_followers():
    request = ShardProvisioningService._create_request("http://coordinator:8000/")

    assert request.coordinator_url == "http://coordinator:8000"
    assert request.shard_id.startswith("shard-")
    assert len(request.replicas) == 3
    assert [replica.role for replica in request.replicas].count("leader") == 1
    assert [replica.role for replica in request.replicas].count("follower") == 2
    assert len({replica.replica_id for replica in request.replicas}) == 3


def test_create_request_generates_unique_identifiers():
    first = ShardProvisioningService._create_request("http://coordinator:8000")
    second = ShardProvisioningService._create_request("http://coordinator:8000")

    assert first.shard_id != second.shard_id
    assert {replica.replica_id for replica in first.replicas}.isdisjoint(
        {replica.replica_id for replica in second.replicas}
    )


def test_provision_group_registers_and_activates_replicas(
    registry,
    monkeypatch,
):
    provisioner = FakeProvisioner(registry)

    async def fake_activate(shard_id, registry):
        return activate_group(shard_id, registry)

    monkeypatch.setattr(
        provisioning_module,
        "activate_shard_group",
        fake_activate,
    )

    service = ShardProvisioningService(
        provisioner=provisioner,
        registry=registry,
    )

    shard_id = asyncio.run(service.provision_group("http://coordinator:8000"))

    assert registry.get_lifecycle_state(shard_id) == ShardGroupLifecycle.ACTIVE
    assert len(registry.get_replicas(shard_id)) == 3
    assert len(provisioner.requests) == 1
    assert provisioner.cleaned_groups == []
    assert registry.get_topology("committed") == (shard_id,)


def test_provision_group_cleans_up_when_provisioner_fails(registry):
    provisioner = FakeProvisioner(registry, fail=True)

    service = ShardProvisioningService(
        provisioner=provisioner,
        registry=registry,
    )

    with pytest.raises(ShardProvisioningError):
        asyncio.run(service.provision_group("http://coordinator:8000"))

    shard_id = provisioner.requests[0].shard_id

    assert provisioner.cleaned_groups == [shard_id]
    assert registry.get_lifecycle_state(shard_id) == (ShardGroupLifecycle.UNAVAILABLE)


def test_provision_group_cleans_up_when_replica_count_is_invalid(registry):
    provisioner = FakeProvisioner(
        registry,
        invalid_result=True,
    )

    service = ShardProvisioningService(
        provisioner=provisioner,
        registry=registry,
    )

    with pytest.raises(ShardProvisioningError):
        asyncio.run(service.provision_group("http://coordinator:8000"))

    shard_id = provisioner.requests[0].shard_id

    assert provisioner.cleaned_groups == [shard_id]
    assert registry.get_lifecycle_state(shard_id) == (ShardGroupLifecycle.UNAVAILABLE)


def test_provision_group_rejects_unexpected_replica_metadata(registry):
    class WrongReplicaProvisioner(FakeProvisioner):
        async def provision_group(self, request):
            self.requests.append(request)

            return ProvisioningResult(
                shard_id=request.shard_id,
                replicas=(
                    ProvisionedReplica(
                        replica_id="unexpected-replica",
                        role="leader",
                        base_url="http://127.0.0.1:9001",
                    ),
                    ProvisionedReplica(
                        replica_id="unexpected-follower-1",
                        role="follower",
                        base_url="http://127.0.0.1:9002",
                    ),
                    ProvisionedReplica(
                        replica_id="unexpected-follower-2",
                        role="follower",
                        base_url="http://127.0.0.1:9003",
                    ),
                ),
            )

    provisioner = WrongReplicaProvisioner(registry)

    service = ShardProvisioningService(
        provisioner=provisioner,
        registry=registry,
    )

    with pytest.raises(ShardProvisioningError):
        asyncio.run(service.provision_group("http://coordinator:8000"))

    shard_id = provisioner.requests[0].shard_id

    assert provisioner.cleaned_groups == [shard_id]
    assert registry.get_lifecycle_state(shard_id) == (ShardGroupLifecycle.UNAVAILABLE)


def test_constructor_rejects_non_positive_timeouts(registry):
    provisioner = FakeProvisioner(registry)

    with pytest.raises(ValueError):
        ShardProvisioningService(
            provisioner=provisioner,
            registry=registry,
            registration_timeout_seconds=0,
        )

    with pytest.raises(ValueError):
        ShardProvisioningService(
            provisioner=provisioner,
            registry=registry,
            polling_interval_seconds=0,
        )
