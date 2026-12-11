from app.schemas.operations_agent import (
    OperationsAgentInput,
    OperationsAgentOutput,
    OperationsRecommendation,
)


class OperationsAgent:
    """Produces read-only operational recommendations."""

    def __init__(
        self,
        min_shard_groups: int,
        max_shard_groups: int,
    ) -> None:
        if min_shard_groups < 1:
            raise ValueError("Minimum shard groups must be at least one.")

        if max_shard_groups < min_shard_groups:
            raise ValueError(
                "Maximum shard groups must be greater than or equal "
                "to minimum shard groups."
            )

        self.min_shard_groups = min_shard_groups
        self.max_shard_groups = max_shard_groups

    def recommend(
        self,
        state: OperationsAgentInput,
    ) -> OperationsAgentOutput:
        recommendations = []

        if state.sustained_high_p99 is True:
            evidence = [
                f"Sustained p99 latency: {state.p99_latency_ms} ms.",
                "Latency remained above the scale-up threshold "
                "throughout the observation window.",
            ]

            if state.active_shard_groups < self.max_shard_groups:
                recommendations.append(
                    OperationsRecommendation(
                        action="scale_up",
                        reason="Sustained high p99 latency was detected.",
                        supporting_evidence=evidence,
                        expected_benefit=(
                            "Additional shard capacity may reduce request latency."
                        ),
                        risks=[
                            "Additional infrastructure increases resource "
                            "usage and operating cost.",
                            "Scaling may not resolve a bottleneck outside "
                            "the shard groups.",
                        ],
                    )
                )
            else:
                recommendations.append(
                    OperationsRecommendation(
                        action="monitor",
                        reason=(
                            "High p99 latency persists, but the configured "
                            "maximum shard group count has been reached."
                        ),
                        supporting_evidence=evidence,
                        expected_benefit=(
                            "Keeps the capacity limit visible without "
                            "recommending an invalid scale-up."
                        ),
                        risks=[
                            "Latency may remain elevated until the "
                            "underlying bottleneck is resolved."
                        ],
                    )
                )

        if state.sustained_low_p99 is True:
            healthy = (
                state.unavailable_replicas == 0
                and state.unavailable_shard_groups == 0
                and state.failed_migrations == 0
                and state.incomplete_migrations == 0
                and not state.active_alerts
            )

            if healthy and state.active_shard_groups > self.min_shard_groups:
                recommendations.append(
                    OperationsRecommendation(
                        action="scale_down",
                        reason=(
                            "Low p99 latency has been sustained and "
                            "the system currently has no reported "
                            "replica, group, migration, or alert issues."
                        ),
                        supporting_evidence=[
                            f"Current active shard groups: "
                            f"{state.active_shard_groups}.",
                            "p99 latency remained below the scale-down "
                            "threshold throughout the observation window.",
                        ],
                        expected_benefit=(
                            "Reducing excess shard capacity may lower "
                            "resource usage and operating cost."
                        ),
                        risks=[
                            "Removing capacity may increase latency if demand rises.",
                            "Evacuation and migration must be completed "
                            "safely before a group is removed.",
                        ],
                    )
                )

        if state.unavailable_replicas > 0 or state.unavailable_shard_groups > 0:
            recommendations.append(
                OperationsRecommendation(
                    action="investigate_replica",
                    reason=(
                        "One or more shard replicas or groups are "
                        "reported as unavailable or missing."
                    ),
                    supporting_evidence=[
                        f"Unavailable replicas: {state.unavailable_replicas}.",
                        f"Unavailable shard groups: {state.unavailable_shard_groups}.",
                    ],
                    expected_benefit=(
                        "Identifying unavailable components can help "
                        "restore replication and service availability."
                    ),
                    risks=[
                        "Changing replica membership without checking "
                        "replication state may risk data consistency."
                    ],
                )
            )

        if state.failed_migrations > 0 or state.incomplete_migrations > 0:
            recommendations.append(
                OperationsRecommendation(
                    action="investigate_migration",
                    reason=(
                        "Failed or incomplete shard migrations require investigation."
                    ),
                    supporting_evidence=[
                        f"Failed migrations: {state.failed_migrations}.",
                        f"Incomplete migrations: {state.incomplete_migrations}.",
                    ],
                    expected_benefit=(
                        "Reviewing migration state can identify "
                        "unfinished or failed topology changes."
                    ),
                    risks=[
                        "Retrying or cancelling a migration without "
                        "checking its progress may affect data movement."
                    ],
                )
            )

        if not recommendations:
            recommendations.append(
                OperationsRecommendation(
                    action="monitor",
                    reason=(
                        "No operational condition currently requires "
                        "a specific recommendation."
                    ),
                    supporting_evidence=[
                        (
                            "p99 trend is sustained low/high."
                            if (
                                state.sustained_high_p99 is True
                                or state.sustained_low_p99 is True
                            )
                            else "No sustained p99 condition was confirmed."
                        ),
                        f"Active shard groups: {state.active_shard_groups}.",
                        f"Active alerts: {len(state.active_alerts)}.",
                    ],
                    expected_benefit=(
                        "Continued monitoring helps detect changes "
                        "before recommending operational action."
                    ),
                    risks=["A condition may develop between observation cycles."],
                )
            )

        return OperationsAgentOutput(recommendations=recommendations)
