import json
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from app.core.config import settings
from app.observability.logging import configure_operations_agent_logging
from app.schemas.operations_agent import OperationsAgentOutput
from app.services.operations_agent import OperationsAgent
from app.services.operations_analysis_service import OperationsAnalysisService
from app.services.operations_state_reader import OperationsStateReader
from app.services.prometheus_metrics_client import PrometheusMetricsClient
from app.services.shard_migration_registry import migration_registry
from app.services.shard_registry import shard_registry

router = APIRouter(prefix="/v1/operations", tags=["operations"])
logger = configure_operations_agent_logging()

metrics_client = PrometheusMetricsClient(settings.prometheus_url)
state_reader = OperationsStateReader(
    shard_registry=shard_registry,
    migration_registry=migration_registry,
)
agent = OperationsAgent(
    min_shard_groups=settings.autoscaling_min_shard_groups,
    max_shard_groups=settings.autoscaling_max_shard_groups,
)
analysis_service = OperationsAnalysisService(
    metrics_client=metrics_client,
    state_reader=state_reader,
    agent=agent,
    settings=settings,
    logger=logger,
)


def _get_log_path() -> Path:
    return Path(
        os.getenv(
            "OPS_AGENT_LOG_PATH",
            "logs/operations-agent.log",
        )
    )


@router.post("/analyze", response_model=OperationsAgentOutput)
async def analyze_operations() -> OperationsAgentOutput:
    """Run the read-only operations analysis."""

    try:
        return await analysis_service.analyze()
    except Exception as exc:
        logger.exception(
            "Operations Agent analysis failed.",
            extra={
                "event": "operations_analysis_failed",
                "service": "operations_agent",
                "details": {
                    "error": str(exc),
                    "error_type": type(exc).__name__,
                },
            },
        )
        raise HTTPException(
            status_code=502,
            detail="Failed to complete operations analysis.",
        ) from exc


@router.get("/logs")
def get_operations_logs(
    limit: int = Query(default=50, ge=1, le=1000),
) -> list[dict]:
    """Return the latest Operations Agent log entries."""

    log_path = _get_log_path()
    if not log_path.exists():
        return []

    entries: list[dict] = []
    with log_path.open("r", encoding="utf-8") as log_file:
        lines = log_file.readlines()[-limit:]

    for line in lines:
        if not line.strip():
            continue

        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue

        if isinstance(entry, dict):
            entries.append(entry)

    return entries
