import asyncio

import pytest

from app.services.docker_shard_provisioner import DockerShardGroupProvisioner
from app.services.shard_provisioner import (
    ProvisioningRequest,
    ReplicaSpec,
    ShardProvisioningError,
)


class FakeImageCollection:
    def __init__(self):
        self.requested_images = []

    def get(self, image):
        self.requested_images.append(image)
        return object()


class FakeNetworkCollection:
    def __init__(self):
        self.requested_networks = []

    def get(self, network):
        self.requested_networks.append(network)
        return object()


class FakeVolume:
    def __init__(self, name):
        self.name = name
        self.removed = False

    def remove(self, force=False):
        self.removed = True


class FakeVolumeCollection:
    def __init__(self):
        self.created = []

    def create(self, name, labels):
        volume = FakeVolume(name)
        self.created.append(
            {
                "volume": volume,
                "labels": labels,
            }
        )
        return volume

    def list(self, filters=None):
        return [
            item["volume"]
            for item in self.created
            if item["labels"].get("cloud-capstone.managed") == "true"
        ]


class FakeContainer:
    def __init__(self, name):
        self.name = name
        self.short_id = name[:8]
        self.removed = False

    def remove(self, force=False, v=False):
        self.removed = True


class FakeContainerCollection:
    def __init__(self, fail_on_run=False):
        self.created = []
        self.fail_on_run = fail_on_run

    def run(self, **kwargs):
        if self.fail_on_run:
            raise RuntimeError("Container startup failed.")

        container = FakeContainer(kwargs["name"])
        self.created.append(
            {
                "container": container,
                "kwargs": kwargs,
            }
        )
        return container

    def list(self, all=False, filters=None):
        return [item["container"] for item in self.created]


class FakeDockerClient:
    def __init__(self, fail_on_run=False):
        self.images = FakeImageCollection()
        self.networks = FakeNetworkCollection()
        self.volumes = FakeVolumeCollection()
        self.containers = FakeContainerCollection(fail_on_run=fail_on_run)


@pytest.fixture
def shard_request():
    return ProvisioningRequest(
        shard_id="shard-test",
        coordinator_url="http://coordinator:8000",
        replicas=(
            ReplicaSpec("replica-leader", "leader"),
            ReplicaSpec("replica-follower-1", "follower"),
            ReplicaSpec("replica-follower-2", "follower"),
        ),
    )


def test_provisioner_requires_image_and_network():
    client = FakeDockerClient()

    with pytest.raises(ValueError):
        DockerShardGroupProvisioner(
            image="",
            network="cloud-capstone",
            docker_client=client,
        )

    with pytest.raises(ValueError):
        DockerShardGroupProvisioner(
            image="cloud-capstone:local",
            network="",
            docker_client=client,
        )


def test_provisions_three_replicas_with_persistent_volumes(shard_request):
    client = FakeDockerClient()

    provisioner = DockerShardGroupProvisioner(
        image="cloud-capstone:local",
        network="cloud-capstone",
        docker_client=client,
    )

    result = asyncio.run(provisioner.provision_group(shard_request))

    assert result.shard_id == shard_request.shard_id
    assert len(result.replicas) == 3
    assert len(client.containers.created) == 3
    assert len(client.volumes.created) == 3

    assert [replica.role for replica in result.replicas] == [
        "leader",
        "follower",
        "follower",
    ]

    for item in client.containers.created:
        kwargs = item["kwargs"]

        assert kwargs["image"] == "cloud-capstone:local"
        assert kwargs["network"] == "cloud-capstone"
        assert kwargs["detach"] is True
        assert kwargs["environment"]["SHARD_ID"] == shard_request.shard_id
        assert kwargs["environment"]["COORDINATOR_URL"] == (
            shard_request.coordinator_url
        )
        assert kwargs["environment"]["SHARD_DB_PATH"] == ("/data/shard.sqlite3")
        assert "/data" in next(iter(kwargs["volumes"].values()))["bind"]


def test_provisioner_uses_unique_container_and_volume_names(shard_request):
    client = FakeDockerClient()

    provisioner = DockerShardGroupProvisioner(
        image="cloud-capstone:local",
        network="cloud-capstone",
        docker_client=client,
    )

    asyncio.run(provisioner.provision_group(shard_request))

    container_names = [item["kwargs"]["name"] for item in client.containers.created]
    volume_names = [item["volume"].name for item in client.volumes.created]

    assert len(set(container_names)) == 3
    assert len(set(volume_names)) == 3


def test_provisioner_cleans_up_after_partial_failure(shard_request):
    client = FakeDockerClient(fail_on_run=True)

    provisioner = DockerShardGroupProvisioner(
        image="cloud-capstone:local",
        network="cloud-capstone",
        docker_client=client,
    )

    with pytest.raises(ShardProvisioningError):
        asyncio.run(provisioner.provision_group(shard_request))

    assert all(item["volume"].removed for item in client.volumes.created)


def test_cleanup_removes_only_managed_group_resources(shard_request):
    client = FakeDockerClient()

    provisioner = DockerShardGroupProvisioner(
        image="cloud-capstone:local",
        network="cloud-capstone",
        docker_client=client,
    )

    asyncio.run(provisioner.provision_group(shard_request))
    asyncio.run(provisioner.cleanup_group(shard_request.shard_id))

    assert all(item["container"].removed for item in client.containers.created)
    assert all(item["volume"].removed for item in client.volumes.created)


def test_container_name_sanitizes_identifiers():
    assert (
        DockerShardGroupProvisioner._safe_identifier("Shard Group / One")
        == "shard-group-one"
    )
