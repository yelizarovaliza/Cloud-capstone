import asyncio
from unittest.mock import AsyncMock, Mock

from app.services.autoscaling_service import AutoscalingService
from app.services.shard_registry import ShardGroupLifecycle


def create_service(
    p99_latency_ms=1500,
    active_groups=2,
    provisioning_result="new-shard",
    cooldown_seconds=300,
):
    metrics = Mock()
    metrics.get_p99_latency_ms = AsyncMock(return_value=p99_latency_ms)

    provisioning = Mock()
    provisioning.provision_group = AsyncMock(return_value=provisioning_result)

    registry = Mock()
    registry.get_lifecycle_state.return_value = ShardGroupLifecycle.ACTIVE

    service = AutoscalingService(
        metrics_client=metrics,
        provisioning_service=provisioning,
        registry=registry,
        get_active_group_count=lambda: active_groups,
        scale_up_threshold_ms=1000,
        scale_down_threshold_ms=500,
        scale_up_window_seconds=300,
        scale_down_window_seconds=600,
        cooldown_seconds=cooldown_seconds,
    )

    return service, metrics, provisioning, registry


def test_scale_up_provisions_group_when_p99_exceeds_threshold():
    async def run():
        service, _, provisioning, _ = create_service(
            p99_latency_ms=1500,
        )

        result = await service.evaluate_scale_up()

        assert result == "new-shard"
        provisioning.provision_group.assert_awaited_once()

    asyncio.run(run())


def test_scale_up_skips_when_p99_is_below_threshold():
    async def run():
        service, _, provisioning, _ = create_service(
            p99_latency_ms=800,
        )

        result = await service.evaluate_scale_up()

        assert result is None
        provisioning.provision_group.assert_not_awaited()

    asyncio.run(run())


def test_scale_up_skips_when_maximum_group_count_reached():
    async def run():
        service, _, provisioning, _ = create_service(
            p99_latency_ms=1500,
            active_groups=10,
        )
        service.max_shard_groups = 10

        result = await service.evaluate_scale_up()

        assert result is None
        provisioning.provision_group.assert_not_awaited()

    asyncio.run(run())


def test_scale_down_allowed_when_p99_is_below_threshold():
    async def run():
        service, _, _, _ = create_service(
            p99_latency_ms=300,
            active_groups=2,
        )

        result = await service.evaluate_scale_down()

        assert result is True

    asyncio.run(run())


def test_scale_down_blocked_at_minimum_group_count():
    async def run():
        service, _, _, _ = create_service(
            p99_latency_ms=300,
            active_groups=1,
        )

        result = await service.evaluate_scale_down()

        assert result is False

    asyncio.run(run())


def test_scale_up_skips_when_prometheus_returns_no_data():
    async def run():
        service, _, provisioning, _ = create_service(
            p99_latency_ms=None,
        )

        result = await service.evaluate_scale_up()

        assert result is None
        provisioning.provision_group.assert_not_awaited()

    asyncio.run(run())


def test_scale_down_skips_when_prometheus_fails():
    async def run():
        service, metrics, _, _ = create_service()
        metrics.get_p99_latency_ms.side_effect = RuntimeError("Prometheus unavailable")

        result = await service.evaluate_scale_down()

        assert result is False

    asyncio.run(run())


def test_scale_up_starts_cooldown_after_success():
    async def run():
        service, _, _, _ = create_service()

        result = await service.evaluate_scale_up()

        assert result == "new-shard"
        assert service.is_in_cooldown() is True

    asyncio.run(run())


def test_scale_up_blocked_during_cooldown():
    async def run():
        service, _, provisioning, _ = create_service()
        service.record_scale_action()

        result = await service.evaluate_scale_up()

        assert result is None
        provisioning.provision_group.assert_not_awaited()

    asyncio.run(run())


def test_scale_up_blocked_when_another_operation_holds_lock():
    async def run():
        service, _, provisioning, _ = create_service()

        await service._scaling_lock.acquire()
        try:
            result = await service.evaluate_scale_up()
        finally:
            service._scaling_lock.release()

        assert result is None
        provisioning.provision_group.assert_not_awaited()

    asyncio.run(run())


def test_scale_down_blocked_when_another_operation_holds_lock():
    async def run():
        service, _, _, _ = create_service()

        await service._scaling_lock.acquire()
        try:
            result = await service.evaluate_scale_down()
        finally:
            service._scaling_lock.release()

        assert result is False

    asyncio.run(run())


def test_scale_up_skips_when_active_group_count_is_unavailable():
    async def run():
        service, _, provisioning, _ = create_service()
        service.get_active_group_count = None

        result = await service.evaluate_scale_up()

        assert result is None
        provisioning.provision_group.assert_not_awaited()

    asyncio.run(run())
