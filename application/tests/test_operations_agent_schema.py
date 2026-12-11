from app.schemas.operations_agent import OperationsAgentInput
from app.services.operations_agent import OperationsAgent


def make_agent():
    return OperationsAgent(
        min_shard_groups=1,
        max_shard_groups=5,
    )


def test_recommends_scale_up_for_sustained_high_latency():
    state = OperationsAgentInput(
        p99_latency_ms=1500,
        active_shard_groups=2,
        sustained_high_p99=True,
    )

    result = make_agent().recommend(state)

    assert result.recommendations[0].action == "scale_up"
    assert result.recommendations[0].supporting_evidence
    assert result.recommendations[0].expected_benefit
    assert result.recommendations[0].risks


def test_does_not_recommend_scale_up_at_maximum_capacity():
    state = OperationsAgentInput(
        p99_latency_ms=1500,
        active_shard_groups=5,
        sustained_high_p99=True,
    )

    result = make_agent().recommend(state)

    assert all(
        recommendation.action != "scale_up" for recommendation in result.recommendations
    )
    assert any(
        recommendation.action == "monitor" for recommendation in result.recommendations
    )


def test_recommends_scale_down_when_system_is_healthy():
    state = OperationsAgentInput(
        p99_latency_ms=300,
        active_shard_groups=3,
        sustained_low_p99=True,
    )

    result = make_agent().recommend(state)

    assert result.recommendations[0].action == "scale_down"


def test_does_not_recommend_scale_down_when_minimum_is_reached():
    state = OperationsAgentInput(
        p99_latency_ms=300,
        active_shard_groups=1,
        sustained_low_p99=True,
    )

    result = make_agent().recommend(state)

    assert all(
        recommendation.action != "scale_down"
        for recommendation in result.recommendations
    )


def test_does_not_recommend_scale_down_when_system_is_unhealthy():
    state = OperationsAgentInput(
        p99_latency_ms=300,
        active_shard_groups=3,
        sustained_low_p99=True,
        unavailable_replicas=1,
    )

    result = make_agent().recommend(state)

    assert all(
        recommendation.action != "scale_down"
        for recommendation in result.recommendations
    )
    assert any(
        recommendation.action == "investigate_replica"
        for recommendation in result.recommendations
    )


def test_recommends_replica_investigation():
    state = OperationsAgentInput(
        active_shard_groups=2,
        unavailable_replicas=1,
        unavailable_shard_groups=1,
    )

    result = make_agent().recommend(state)

    assert any(
        recommendation.action == "investigate_replica"
        for recommendation in result.recommendations
    )


def test_recommends_migration_investigation():
    state = OperationsAgentInput(
        active_shard_groups=2,
        failed_migrations=1,
        incomplete_migrations=2,
    )

    result = make_agent().recommend(state)

    assert any(
        recommendation.action == "investigate_migration"
        for recommendation in result.recommendations
    )


def test_returns_monitor_when_no_action_is_needed():
    state = OperationsAgentInput(
        p99_latency_ms=700,
        active_shard_groups=2,
    )

    result = make_agent().recommend(state)

    assert len(result.recommendations) == 1
    assert result.recommendations[0].action == "monitor"


def test_active_alerts_prevent_scale_down():
    state = OperationsAgentInput(
        p99_latency_ms=300,
        active_shard_groups=3,
        sustained_low_p99=True,
        active_alerts=["HighReplicationLag"],
    )

    result = make_agent().recommend(state)

    assert all(
        recommendation.action != "scale_down"
        for recommendation in result.recommendations
    )


def test_rejects_invalid_group_limits():
    import pytest

    with pytest.raises(ValueError):
        OperationsAgent(min_shard_groups=0, max_shard_groups=5)

    with pytest.raises(ValueError):
        OperationsAgent(min_shard_groups=3, max_shard_groups=2)
