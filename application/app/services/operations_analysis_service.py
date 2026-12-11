import logging

from app.core.config import Settings
from app.schemas.operations_agent import (
    OperationsAgentInput,
    OperationsAgentOutput,
)
from app.services.operations_agent import OperationsAgent
from app.services.operations_latency_analyzer import OperationsLatencyAnalyzer
from app.services.operations_state_reader import OperationsStateReader
from app.services.prometheus_metrics_client import PrometheusMetricsClient


class OperationsAnalysisService:
    """Collect operational data and produce read-only recommendations."""

    def __init__(
        self,
        metrics_client: PrometheusMetricsClient,
        state_reader: OperationsStateReader,
        agent: OperationsAgent,
        settings: Settings,
        logger: logging.Logger,
    ) -> None:
        self.metrics_client = metrics_client
        self.state_reader = state_reader
        self.agent = agent
        self.settings = settings
        self.logger = logger

    async def analyze(self) -> OperationsAgentOutput:
        """Collect metrics and topology state, then generate recommendations."""

        scale_up_window = self.settings.scale_up_observation_window_seconds
        scale_down_window = self.settings.scale_down_observation_window_seconds

        p99_latency_ms = await self.metrics_client.get_p99_latency_ms(
            window_seconds=scale_up_window,
        )

        scale_up_samples = await self.metrics_client.get_p99_latency_samples(
            observation_window_seconds=scale_up_window,
        )

        scale_down_samples = await self.metrics_client.get_p99_latency_samples(
            observation_window_seconds=scale_down_window,
        )

        active_alerts = await self.metrics_client.get_active_alerts()

        state_data = self.state_reader.read_state().model_dump()
        state_data.update(
            {
                "p99_latency_ms": p99_latency_ms,
                "active_alerts": active_alerts,
                "sustained_high_p99": (
                    OperationsLatencyAnalyzer.is_sustained_high(
                        scale_up_samples,
                        self.settings.scale_up_p99_threshold_ms,
                    )
                ),
                "sustained_low_p99": (
                    OperationsLatencyAnalyzer.is_sustained_low(
                        scale_down_samples,
                        self.settings.scale_down_p99_threshold_ms,
                    )
                ),
            }
        )

        state = OperationsAgentInput(**state_data)
        result = self.agent.recommend(state)
        self.logger.info(
            "Operations Agent analysis completed.",
            extra={
                "event": "operations_analysis_completed",
                "service": "operations_agent",
                "details": {
                    "p99_latency_ms": state.p99_latency_ms,
                    "active_alerts": state.active_alerts,
                    "active_shard_groups": state.active_shard_groups,
                    "unavailable_replicas": state.unavailable_replicas,
                    "failed_migrations": state.failed_migrations,
                    "incomplete_migrations": state.incomplete_migrations,
                    "sustained_high_p99": state.sustained_high_p99,
                    "sustained_low_p99": state.sustained_low_p99,
                    "recommendations": [
                        recommendation.model_dump(mode="json")
                        for recommendation in result.recommendations
                    ],
                },
            },
        )

        return result
