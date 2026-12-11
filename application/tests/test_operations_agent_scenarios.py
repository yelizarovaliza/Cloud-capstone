from app.schemas.operations_agent import OperationsAgentInput
from app.services.operations_agent import OperationsAgent


def make_agent():
    return OperationsAgent(
        min_shard_groups=1,
        max_shard_groups=5,
    )


def test_high_latency_and_replica_failure_produce_both_recommendations():
    state = OperationsAgentInput(
        p99_latency_ms=1500,
        active_shard_groups=2,
        unavailable_replicas=1,
        sustained_high_p99=True,
    )

    result = make_agent().recommend(state)
    actions = {item.action for item in result.recommendations}

    assert "scale_up" in actions
    assert "investigate_replica" in actions


def test_migration_failure_and_incomplete_migration_are_reported():
    state = OperationsAgentInput(
        active_shard_groups=3,
        failed_migrations=1,
        incomplete_migrations=2,
    )

    result = make_agent().recommend(state)

    recommendation = next(
        item
        for item in result.recommendations
        if item.action == "investigate_migration"
    )

    assert "1" in " ".join(recommendation.supporting_evidence)
    assert "2" in " ".join(recommendation.supporting_evidence)


def test_low_latency_does_not_recommend_scale_down_during_migration():
    state = OperationsAgentInput(
        p99_latency_ms=300,
        active_shard_groups=3,
        sustained_low_p99=True,
        incomplete_migrations=1,
    )

    result = make_agent().recommend(state)

    assert all(item.action != "scale_down" for item in result.recommendations)
    assert any(
        item.action == "investigate_migration" for item in result.recommendations
    )


def test_unknown_latency_trend_does_not_trigger_scaling():
    state = OperationsAgentInput(
        p99_latency_ms=None,
        active_shard_groups=3,
        sustained_high_p99=None,
        sustained_low_p99=None,
    )

    result = make_agent().recommend(state)

    assert all(
        item.action not in {"scale_up", "scale_down"} for item in result.recommendations
    )


def test_recommendations_are_deterministic():
    agent = make_agent()

    state = OperationsAgentInput(
        p99_latency_ms=1500,
        active_shard_groups=2,
        sustained_high_p99=True,
        unavailable_replicas=1,
        failed_migrations=1,
    )

    first = agent.recommend(state).model_dump()
    second = agent.recommend(state).model_dump()

    assert first == second


def test_every_recommendation_contains_required_explanation():
    state = OperationsAgentInput(
        p99_latency_ms=1500,
        active_shard_groups=2,
        sustained_high_p99=True,
        unavailable_replicas=1,
        failed_migrations=1,
    )

    result = make_agent().recommend(state)

    assert result.recommendations

    for recommendation in result.recommendations:
        assert recommendation.reason.strip()
        assert recommendation.supporting_evidence
        assert recommendation.expected_benefit.strip()
        assert isinstance(recommendation.risks, list)
