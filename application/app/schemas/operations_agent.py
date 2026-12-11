from typing import Literal

from pydantic import BaseModel, Field


class OperationsAgentInput(BaseModel):
    """Read-only system state provided to the operations agent."""

    p99_latency_ms: float | None = Field(default=None, ge=0)
    active_alerts: list[str] = Field(default_factory=list)
    active_shard_groups: int = Field(ge=0)
    unavailable_replicas: int = Field(default=0, ge=0)
    failed_migrations: int = Field(default=0, ge=0)
    incomplete_migrations: int = Field(default=0, ge=0)


class OperationsRecommendation(BaseModel):
    """A recommendation that never executes an operational action."""

    action: Literal[
        "scale_up",
        "scale_down",
        "investigate_replica",
        "investigate_migration",
        "monitor",
    ]
    reason: str = Field(min_length=1)
    supporting_evidence: list[str] = Field(default_factory=list)
    expected_benefit: str = Field(min_length=1)
    risks: list[str] = Field(default_factory=list)


class OperationsAgentOutput(BaseModel):
    """Read-only analysis result."""

    recommendations: list[OperationsRecommendation] = Field(default_factory=list)
