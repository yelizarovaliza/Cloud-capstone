import pytest

from app.schemas.operations_agent import (
    OperationsAgentInput,
    OperationsAgentOutput,
)
from app.services.operations_agent import OperationsAgent


def test_agent_accepts_only_configuration():
    agent = OperationsAgent(
        min_shard_groups=1,
        max_shard_groups=5,
    )

    assert agent.min_shard_groups == 1
    assert agent.max_shard_groups == 5

    with pytest.raises(TypeError):
        OperationsAgent(
            min_shard_groups=1,
            max_shard_groups=5,
            provisioning_service=object(),
        )


def test_agent_exposes_only_recommendation_operation():
    agent = OperationsAgent(
        min_shard_groups=1,
        max_shard_groups=5,
    )

    public_methods = {
        name
        for name in dir(agent)
        if not name.startswith("_") and callable(getattr(agent, name))
    }

    assert public_methods == {"recommend"}


def test_agent_returns_recommendations_not_execution_commands():
    agent = OperationsAgent(
        min_shard_groups=1,
        max_shard_groups=5,
    )

    state = OperationsAgentInput(
        p99_latency_ms=1500,
        active_shard_groups=2,
        sustained_high_p99=True,
    )

    result = agent.recommend(state)

    assert isinstance(result, OperationsAgentOutput)
    assert all(
        recommendation.action
        in {
            "scale_up",
            "scale_down",
            "investigate_replica",
            "investigate_migration",
            "monitor",
        }
        for recommendation in result.recommendations
    )


def test_agent_does_not_modify_input_state():
    agent = OperationsAgent(
        min_shard_groups=1,
        max_shard_groups=5,
    )

    state = OperationsAgentInput(
        p99_latency_ms=1500,
        active_shard_groups=2,
        sustained_high_p99=True,
    )
    original_state = state.model_dump()

    agent.recommend(state)

    assert state.model_dump() == original_state
