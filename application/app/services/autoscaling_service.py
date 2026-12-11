import asyncio
import logging
import math
import time
from collections.abc import Callable

from app.core.config import settings
from app.observability.metrics import (
    AUTOSCALING_DECISIONS,
    AUTOSCALING_OPERATION_OUTCOMES,
)
from app.services.prometheus_metrics_client import PrometheusMetricsClient
from app.services.shard_provisioning_service import ShardProvisioningService
from app.services.shard_registry import (
    ShardGroupLifecycle,
    ShardRegistry,
    shard_registry,
)

logger = logging.getLogger(__name__)


class AutoscalingService:
    """Evaluate p99 latency and execute scaling operations."""

    def __init__(
        self,
        metrics_client: PrometheusMetricsClient,
        provisioning_service: ShardProvisioningService,
        registry: ShardRegistry = shard_registry,
        coordinator_url: str = settings.coordinator_url,
        scale_up_threshold_ms: int = settings.scale_up_p99_threshold_ms,
        scale_down_threshold_ms: int = settings.scale_down_p99_threshold_ms,
        scale_up_window_seconds: int = (settings.scale_up_observation_window_seconds),
        scale_down_window_seconds: int = (
            settings.scale_down_observation_window_seconds
        ),
        cooldown_seconds: int = settings.autoscaling_cooldown_seconds,
        clock: Callable[[], float] = time.monotonic,
        min_shard_groups: int = settings.autoscaling_min_shard_groups,
        max_shard_groups: int = settings.autoscaling_max_shard_groups,
        get_active_group_count: Callable[[], int] | None = None,
    ) -> None:
        self.metrics_client = metrics_client
        self.provisioning_service = provisioning_service
        self.registry = registry
        self.coordinator_url = coordinator_url
        self.scale_up_threshold_ms = scale_up_threshold_ms
        self.scale_down_threshold_ms = scale_down_threshold_ms
        self.scale_up_window_seconds = scale_up_window_seconds
        self.scale_down_window_seconds = scale_down_window_seconds
        self.cooldown_seconds = cooldown_seconds
        self.clock = clock
        self.last_scale_action_at: float | None = None
        self.min_shard_groups = min_shard_groups
        self.max_shard_groups = max_shard_groups
        self.get_active_group_count = get_active_group_count
        self._scaling_lock = asyncio.Lock()

    def is_in_cooldown(self) -> bool:
        """Return whether a previous scaling action is still in cooldown."""
        if self.last_scale_action_at is None:
            return False

        return (self.clock() - self.last_scale_action_at) < self.cooldown_seconds

    def record_scale_action(self) -> None:
        """Start cooldown after a successful scaling action."""
        self.last_scale_action_at = self.clock()

    def _can_scale(self) -> bool:
        if self.is_in_cooldown():
            last_action_at = self.last_scale_action_at
            if last_action_at is None:
                return True

            remaining_seconds = self.cooldown_seconds - (self.clock() - last_action_at)
            if remaining_seconds > 0:
                logger.info(
                    "Autoscaling skipped: cooldown is active for another %.1f seconds.",
                    remaining_seconds,
                )
                return False

        return True

    def _get_active_group_count(self) -> int | None:
        """Return the active shard group count, or None if unavailable."""
        if self.get_active_group_count is None:
            logger.error(
                "Autoscaling skipped: active shard group counter is not configured."
            )
            return None

        try:
            count = self.get_active_group_count()
        except Exception:
            logger.exception("Could not retrieve active shard group count.")
            return None

        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            logger.error("Invalid active shard group count: %r", count)
            return None

        return count

    async def evaluate_scale_up(self) -> str | None:
        """Run scale-up evaluation without overlapping another scaling action."""
        if self._scaling_lock.locked():
            AUTOSCALING_DECISIONS.labels(
                direction="scale_up",
                decision="skipped",
            ).inc()
            logger.info("Scale-up skipped: another scaling operation is running.")
            return None

        async with self._scaling_lock:
            result = await self._evaluate_scale_up()

        AUTOSCALING_DECISIONS.labels(
            direction="scale_up",
            decision="triggered" if result else "not_triggered",
        ).inc()

        return result

    async def _evaluate_scale_up(self) -> str | None:
        """Provision a group when p99 exceeds the configured threshold."""
        if not self._can_scale():
            return None

        active_group_count = self._get_active_group_count()
        if active_group_count is None:
            return None

        if active_group_count >= self.max_shard_groups:
            logger.info(
                "Scale-up skipped: maximum shard group count reached (%s).",
                self.max_shard_groups,
            )
            return None

        try:
            p99_latency_ms = await self.metrics_client.get_p99_latency_ms(
                self.scale_up_window_seconds
            )
        except Exception:
            logger.exception(
                "Scale-up skipped: monitoring data could not be retrieved."
            )
            return None

        if (
            p99_latency_ms is None
            or not isinstance(p99_latency_ms, (int, float))
            or isinstance(p99_latency_ms, bool)
            or (isinstance(p99_latency_ms, float) and not math.isfinite(p99_latency_ms))
            or p99_latency_ms < 0
        ):
            logger.warning("Autoscaling skipped: monitoring returned invalid p99 data.")
            return None

        if p99_latency_ms <= self.scale_up_threshold_ms:
            logger.info(
                "Scale-up not required: p99 %.2f ms, threshold %s ms.",
                p99_latency_ms,
                self.scale_up_threshold_ms,
            )
            return None

        logger.warning(
            "Scale-up required: p99 %.2f ms exceeds threshold %s ms.",
            p99_latency_ms,
            self.scale_up_threshold_ms,
        )

        try:
            shard_id = await self.provisioning_service.provision_group(
                self.coordinator_url
            )
        except Exception:
            AUTOSCALING_OPERATION_OUTCOMES.labels(
                direction="scale_up",
                outcome="failure",
            ).inc()
            logger.exception("Scale-up provisioning failed.")
            return None

        if self.registry.get_lifecycle_state(shard_id) != ShardGroupLifecycle.ACTIVE:
            AUTOSCALING_OPERATION_OUTCOMES.labels(
                direction="scale_up",
                outcome="failure",
            ).inc()
            logger.error(
                "Scale-up did not activate shard group %s.",
                shard_id,
            )
            return None

        logger.info("Scale-up completed: shard group %s is ACTIVE.", shard_id)
        self.record_scale_action()
        AUTOSCALING_OPERATION_OUTCOMES.labels(
            direction="scale_up",
            outcome="success",
        ).inc()
        return shard_id

    async def evaluate_scale_down(self) -> bool:
        """Run scale-down evaluation without overlapping another scaling action."""
        if self._scaling_lock.locked():
            AUTOSCALING_DECISIONS.labels(
                direction="scale_down",
                decision="skipped",
            ).inc()
            logger.info("Scale-down skipped: another scaling operation is running.")
            return False

        async with self._scaling_lock:
            result = await self._evaluate_scale_down()

        AUTOSCALING_DECISIONS.labels(
            direction="scale_down",
            decision="triggered" if result else "not_triggered",
        ).inc()

        return result

    async def _evaluate_scale_down(self) -> bool:
        """Evaluate whether current p99 latency allows scale-down."""
        if not self._can_scale():
            return False

        active_group_count = self._get_active_group_count()
        if active_group_count is None:
            return False

        if active_group_count <= self.min_shard_groups:
            logger.info(
                "Scale-down skipped: minimum shard group count reached (%s).",
                self.min_shard_groups,
            )
            return False

        try:
            p99_latency_ms = await self.metrics_client.get_p99_latency_ms(
                self.scale_down_window_seconds
            )
        except Exception:
            logger.exception(
                "Scale-down skipped: monitoring data could not be retrieved."
            )
            return False

        if (
            p99_latency_ms is None
            or not isinstance(p99_latency_ms, (int, float))
            or isinstance(p99_latency_ms, bool)
            or (isinstance(p99_latency_ms, float) and not math.isfinite(p99_latency_ms))
            or p99_latency_ms < 0
        ):
            logger.warning("Autoscaling skipped: monitoring returned invalid p99 data.")
            return False

        if p99_latency_ms >= self.scale_down_threshold_ms:
            logger.info(
                "Scale-down not required: p99 %.2f ms, threshold %s ms.",
                p99_latency_ms,
                self.scale_down_threshold_ms,
            )
            return False

        logger.info(
            "Scale-down condition met: p99 %.2f ms is below %s ms.",
            p99_latency_ms,
            self.scale_down_threshold_ms,
        )

        return True
