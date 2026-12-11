from types import SimpleNamespace
from unittest.mock import Mock

from app.services.operations_state_reader import OperationsStateReader


def make_reader(groups, jobs):
    shard_registry = Mock()
    migration_registry = Mock()

    shard_registry.get_all.return_value = [
        SimpleNamespace(shard_id=shard_id) for shard_id in groups
    ]
    shard_registry.get_topology.return_value = ()
    shard_registry.get_replicas.side_effect = lambda shard_id: groups[shard_id][
        "replicas"
    ]
    shard_registry.get_lifecycle_state.side_effect = lambda shard_id: groups[shard_id][
        "state"
    ]

    migration_registry.list_jobs.return_value = jobs

    return OperationsStateReader(shard_registry, migration_registry)


def test_reads_shard_groups_and_replica_state():
    reader = make_reader(
        {
            "shard-1": {
                "state": "ACTIVE",
                "replicas": [
                    SimpleNamespace(replica_id="replica-1", role="leader"),
                    SimpleNamespace(replica_id="replica-2", role="follower"),
                    SimpleNamespace(replica_id="replica-3", role="follower"),
                ],
            },
            "shard-2": {
                "state": "UNAVAILABLE",
                "replicas": [
                    SimpleNamespace(replica_id="replica-4", role="leader"),
                ],
            },
        },
        [],
    )

    state = reader.read_state()

    assert state.active_shard_groups == 1
    assert state.unavailable_shard_groups == 1
    assert state.unavailable_replicas == 2
    assert len(state.shard_groups) == 2
    assert state.shard_groups[0].shard_id == "shard-1"
    assert state.shard_groups[0].replicas[0].replica_id == "replica-1"
    assert state.shard_groups[0].replicas[0].role == "leader"
    assert state.shard_groups[1].missing_replica_count == 2


def test_detects_failed_and_incomplete_migrations():
    reader = make_reader(
        {},
        [
            SimpleNamespace(
                migration_id="migration-1",
                status="FAILED",
                source_shard_id="shard-1",
                destination_shard_id="shard-2",
            ),
            SimpleNamespace(
                migration_id="migration-2",
                status="COPYING",
                source_shard_id="shard-3",
                destination_shard_id="shard-4",
            ),
            SimpleNamespace(
                migration_id="migration-3",
                status="COMPLETED",
                source_shard_id="shard-5",
                destination_shard_id="shard-6",
            ),
        ],
    )

    state = reader.read_state()

    assert state.failed_migrations == 1
    assert state.incomplete_migrations == 1
    assert len(state.migrations) == 3


def test_reads_target_topology_groups_too():
    reader = make_reader({}, [])
    reader.shard_registry.get_topology.side_effect = lambda topology: (
        ("shard-target",) if topology == "target" else ()
    )
    reader.shard_registry.get_replicas.side_effect = None
    reader.shard_registry.get_replicas.return_value = []
    reader.shard_registry.get_lifecycle_state.side_effect = None
    reader.shard_registry.get_lifecycle_state.return_value = None

    groups = reader.read_shard_groups()

    assert len(groups) == 1
    assert groups[0].shard_id == "shard-target"
    assert groups[0].lifecycle_state == "UNKNOWN"


def test_reader_does_not_execute_operational_actions():
    reader = make_reader({}, [])

    reader.read_state()

    forbidden_methods = (
        "register",
        "activate_group",
        "set_target_topology",
        "commit_target_topology",
        "remove_evacuated_group",
    )

    for method_name in forbidden_methods:
        assert not getattr(reader.shard_registry, method_name).called

    assert not reader.migration_registry.create_job.called
    assert not reader.migration_registry.transition.called
