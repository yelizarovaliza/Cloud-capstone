import pytest
from pydantic import ValidationError

from app.schemas.operations_agent import (
    OperationsAgentInput,
    OperationsAgentOutput,
    OperationsRecommendation,
)


def test_operations_agent_input_accepts_valid_state():
    data = OperationsAgentInput(
        p99_latency_ms=1250.0,
        active_alerts=["HighP99Latency"],
        active_shard_groups=3,
        unavailable_replicas=1,
        failed_migrations=0,
        incomplete_migrations=1,
    )

    assert data.p99_latency_ms == 1250.0
    assert data.active_shard_groups == 3
    assert data.unavailable_replicas == 1


def test_operations_agent_input_accepts_missing_p99():
    data = OperationsAgentInput(
        active_shard_groups=2,
    )

    assert data.p99_latency_ms is None
    assert data.active_alerts == []


def test_operations_agent_input_rejects_negative_group_count():
    with pytest.raises(ValidationError):
        OperationsAgentInput(active_shard_groups=-1)


def test_recommendation_accepts_valid_action():
    recommendation = OperationsRecommendation(
        action="scale_up",
        reason="P99 latency exceeds the configured threshold.",
        supporting_evidence=["P99 latency: 1250 ms"],
        expected_benefit="Reduce request latency by adding capacity.",
        risks=["Additional resource consumption."],
    )

    assert recommendation.action == "scale_up"


def test_recommendation_rejects_unknown_action():
    with pytest.raises(ValidationError):
        OperationsRecommendation(
            action="execute_migration",
            reason="Test",
            expected_benefit="Test",
        )


def test_operations_agent_output_accepts_recommendations():
    output = OperationsAgentOutput(
        recommendations=[
            OperationsRecommendation(
                action="investigate_replica",
                reason="One replica is unavailable.",
                supporting_evidence=["Unavailable replicas: 1"],
                expected_benefit="Restore replication availability.",
                risks=["Temporary reduction in redundancy."],
            )
        ]
    )

    assert len(output.recommendations) == 1
