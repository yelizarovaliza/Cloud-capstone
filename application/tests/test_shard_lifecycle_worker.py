import asyncio

from app.schemas.shard import ShardRegistration
from app.services.shard_lifecycle_service import (
    run_shard_readiness_worker,
)
from app.services.shard_readiness_checker import ReadinessResult
from app.services.shard_registry import (
    ShardGroupLifecycle,
    ShardRegistry,
)


def create_registry() -> ShardRegistry:
    registry = ShardRegistry()

    replicas = [
        ShardRegistration(
            shardId="shard-1",
            replicaId="replica-1",
            role="leader",
            baseUrl="http://127.0.0.1:8001",
        ),
        ShardRegistration(
            shardId="shard-1",
            replicaId="replica-2",
            role="follower",
            baseUrl="http://127.0.0.1:8002",
        ),
        ShardRegistration(
            shardId="shard-1",
            replicaId="replica-3",
            role="follower",
            baseUrl="http://127.0.0.1:8003",
        ),
    ]

    for replica in replicas:
        registry.register(replica)

    return registry


def test_worker_retries_until_all_replicas_are_ready():
    async def scenario():
        registry = create_registry()

        class EventuallyReadyChecker:
            def __init__(self):
                self.calls = 0

            async def check_group(self, shard_id, replicas):
                self.calls += 1

                if self.calls == 1:
                    return ReadinessResult(
                        ready=False,
                        replica_errors={
                            "replica-2": "Follower is still synchronizing."
                        },
                    )

                return ReadinessResult(
                    ready=True,
                    replica_errors={},
                )

        checker = EventuallyReadyChecker()

        worker = asyncio.create_task(
            run_shard_readiness_worker(
                registry=registry,
                readiness_checker=checker,
                interval_seconds=0.01,
            )
        )

        try:
            deadline = asyncio.get_running_loop().time() + 2.0

            while registry.get_lifecycle_state("shard-1") != ShardGroupLifecycle.ACTIVE:
                if asyncio.get_running_loop().time() >= deadline:
                    raise AssertionError(
                        "Shard group did not become ACTIVE after "
                        "the replicas became ready."
                    )

                await asyncio.sleep(0.01)

            assert checker.calls >= 2
            assert registry.get_lifecycle_state("shard-1") == (
                ShardGroupLifecycle.ACTIVE
            )
            assert registry.get_topology("committed") == ("shard-1",)
        finally:
            worker.cancel()

            try:
                await worker
            except asyncio.CancelledError:
                pass

            registry.close()

    asyncio.run(scenario())


def test_worker_does_not_activate_group_with_unready_replicas():
    async def scenario():
        registry = create_registry()

        class NeverReadyChecker:
            async def check_group(self, shard_id, replicas):
                return ReadinessResult(
                    ready=False,
                    replica_errors={"replica-2": "Follower is unavailable."},
                )

        worker = asyncio.create_task(
            run_shard_readiness_worker(
                registry=registry,
                readiness_checker=NeverReadyChecker(),
                interval_seconds=0.01,
            )
        )

        try:
            await asyncio.sleep(0.05)

            assert registry.get_lifecycle_state("shard-1") == (
                ShardGroupLifecycle.INITIALIZING
            )
            assert registry.get_topology("committed") == ()
        finally:
            worker.cancel()

            try:
                await worker
            except asyncio.CancelledError:
                pass

            registry.close()

    asyncio.run(scenario())


def test_worker_bootstraps_topology_for_existing_active_group():
    async def scenario():
        registry = create_registry()
        registry.activate_group("shard-1", registry.get_replicas("shard-1"))

        class ReadyChecker:
            async def check_group(self, shard_id, replicas):
                return ReadinessResult(ready=True, replica_errors={})

        worker = asyncio.create_task(
            run_shard_readiness_worker(
                registry=registry,
                readiness_checker=ReadyChecker(),
                interval_seconds=0.01,
            )
        )

        try:
            deadline = asyncio.get_running_loop().time() + 2.0

            while not registry.get_topology("committed"):
                if asyncio.get_running_loop().time() >= deadline:
                    raise AssertionError("Worker did not bootstrap committed topology.")
                await asyncio.sleep(0.01)

            assert registry.get_topology("committed") == ("shard-1",)
            assert registry.get_lifecycle_state("shard-1") == (
                ShardGroupLifecycle.ACTIVE
            )
        finally:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass
            registry.close()

    asyncio.run(scenario())
