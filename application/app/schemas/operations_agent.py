from typing import Literal

from pydantic import BaseModel, Field


class OperationsReplicaState(BaseModel):
    replica_id: str
    role: Literal["leader", "follower"]


class OperationsShardGroupState(BaseModel):
    shard_id: str
    lifecycle_state: str
    replicas: list[OperationsReplicaState] = Field(default_factory=list)
    missing_replica_count: int = Field(default=0, ge=0)


class OperationsMigrationState(BaseModel):
    migration_id: str
    status: str
    source_shard_id: str | None = None
    destination_shard_id: str | None = None


class OperationsAgentInput(BaseModel):
    """Read-only system state provided to the operations agent."""

    p99_latency_ms: float | None = Field(default=None, ge=0)
    active_alerts: list[str] = Field(default_factory=list)
    active_shard_groups: int = Field(ge=0)
    unavailable_replicas: int = Field(default=0, ge=0)
    failed_migrations: int = Field(default=0, ge=0)
    incomplete_migrations: int = Field(default=0, ge=0)
    shard_groups: list[OperationsShardGroupState] = Field(default_factory=list)
    migrations: list[OperationsMigrationState] = Field(default_factory=list)
    unavailable_shard_groups: int = Field(default=0, ge=0)
    sustained_high_p99: bool | None = None
    sustained_low_p99: bool | None = None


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
