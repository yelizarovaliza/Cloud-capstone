import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from threading import RLock

from app.core.config import settings
from app.core.replication import REPLICATION_FACTOR
from app.observability.metrics import (
    ACTIVE_SHARD_GROUP_COUNT,
    SHARD_GROUP_LIFECYCLE_COUNT,
)
from app.schemas.shard import ShardRegistration


class DuplicateShardAddressError(Exception):
    """Raised when another replica already uses the same base URL."""


class DuplicateReplicaIdError(Exception):
    """Raised when a replica ID is already registered in a shard group."""


class DuplicateLeaderError(Exception):
    """Raised when a shard group already has a Leader."""


class ReplicaRoleConflictError(Exception):
    """Raised when an existing replica attempts to change its role."""


class ReplicaGroupFullError(Exception):
    """Raised when a replica group exceeds its configured replication factor."""


class IncompleteShardGroupError(Exception):
    """Raised when an incomplete shard group is activated."""


class ShardReplicaSetChangedError(Exception):
    """Raised when shard membership changes after readiness checks."""


class InvalidShardLifecycleTransitionError(Exception):
    """Raised when a shard group lifecycle transition is not allowed."""


class InvalidShardTopologyError(Exception):
    """Raised when an invalid committed or target topology is requested."""


class ShardGroupLifecycle(StrEnum):
    PROVISIONING = "PROVISIONING"
    INITIALIZING = "INITIALIZING"
    ACTIVE = "ACTIVE"
    REBALANCING = "REBALANCING"
    DRAINING = "DRAINING"
    UNAVAILABLE = "UNAVAILABLE"


_ALLOWED_LIFECYCLE_TRANSITIONS = {
    ShardGroupLifecycle.PROVISIONING: {
        ShardGroupLifecycle.INITIALIZING,
        ShardGroupLifecycle.UNAVAILABLE,
    },
    ShardGroupLifecycle.INITIALIZING: {
        ShardGroupLifecycle.ACTIVE,
        ShardGroupLifecycle.UNAVAILABLE,
    },
    ShardGroupLifecycle.ACTIVE: {
        ShardGroupLifecycle.REBALANCING,
        ShardGroupLifecycle.DRAINING,
        ShardGroupLifecycle.UNAVAILABLE,
    },
    ShardGroupLifecycle.REBALANCING: {
        ShardGroupLifecycle.ACTIVE,
        ShardGroupLifecycle.DRAINING,
        ShardGroupLifecycle.UNAVAILABLE,
    },
    ShardGroupLifecycle.DRAINING: {
        ShardGroupLifecycle.UNAVAILABLE,
    },
    ShardGroupLifecycle.UNAVAILABLE: {
        ShardGroupLifecycle.INITIALIZING,
    },
}


class ShardRegistry:
    """SQLite-backed registry of logical shard groups and their replicas."""

    def __init__(
        self,
        database_path: str | Path = ":memory:",
        publish_metrics: bool = False,
    ) -> None:
        path = str(database_path)
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = sqlite3.connect(
            path,
            timeout=5.0,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._lock = RLock()
        self._publish_metrics = publish_metrics
        self._initialize()

    def _initialize(self) -> None:
        states = ", ".join(f"'{state.value}'" for state in ShardGroupLifecycle)
        with self._lock:
            self._connection.executescript(
                f"""
                CREATE TABLE IF NOT EXISTS shard_groups (
                    shard_id TEXT PRIMARY KEY,
                    lifecycle_state TEXT NOT NULL
                        CHECK (lifecycle_state IN ({states}))
                );

                CREATE TABLE IF NOT EXISTS shard_replicas (
                    shard_id TEXT NOT NULL,
                    replica_id TEXT NOT NULL UNIQUE,
                    role TEXT NOT NULL CHECK (role IN ('leader', 'follower')),
                    base_url TEXT NOT NULL UNIQUE,
                    PRIMARY KEY (shard_id, replica_id),
                    FOREIGN KEY (shard_id)
                        REFERENCES shard_groups(shard_id)
                        ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS shard_topology_members (
                    topology TEXT NOT NULL
                        CHECK (topology IN ('committed', 'target')),
                    shard_id TEXT NOT NULL,
                    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
                    PRIMARY KEY (topology, shard_id),
                    UNIQUE (topology, ordinal),
                    FOREIGN KEY (shard_id)
                        REFERENCES shard_groups(shard_id)
                        ON DELETE CASCADE
                );
                """
            )
            self._connection.commit()
            self._refresh_metrics()

    @contextmanager
    def _write_transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
                self._connection.commit()
            except Exception:
                self._connection.rollback()
                raise
            self._refresh_metrics()

    def _refresh_metrics(self) -> None:
        if not self._publish_metrics:
            return

        with self._lock:
            counts = {
                row["lifecycle_state"]: row["group_count"]
                for row in self._connection.execute(
                    """
                    SELECT lifecycle_state, COUNT(*) AS group_count
                    FROM shard_groups
                    GROUP BY lifecycle_state
                    """
                ).fetchall()
            }

            ACTIVE_SHARD_GROUP_COUNT.set(
                counts.get(ShardGroupLifecycle.ACTIVE.value, 0)
            )
            for state in ShardGroupLifecycle:
                SHARD_GROUP_LIFECYCLE_COUNT.labels(state=state.value).set(
                    counts.get(state.value, 0)
                )

    @staticmethod
    def _registration_from_row(row: sqlite3.Row) -> ShardRegistration:
        return ShardRegistration(
            shardId=row["shard_id"],
            replicaId=row["replica_id"],
            role=row["role"],
            baseUrl=row["base_url"],
        )

    def create_group(self, shard_id: str) -> bool:
        """Create a group in PROVISIONING before its replicas are started."""

        if not shard_id:
            raise ValueError("shard_id must not be empty.")

        with self._lock, self._write_transaction() as connection:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO shard_groups (shard_id, lifecycle_state)
                VALUES (?, ?)
                """,
                (shard_id, ShardGroupLifecycle.PROVISIONING.value),
            )
            return cursor.rowcount == 1

    def register(
        self,
        registration: ShardRegistration,
    ) -> tuple[bool, ShardRegistration]:
        """Persist a replica registration or refresh its existing address."""

        shard_id = registration.shard_id
        replica_id = registration.replica_id
        base_url = str(registration.base_url).rstrip("/")
        normalized = ShardRegistration(
            shardId=shard_id,
            replicaId=replica_id,
            role=registration.role,
            baseUrl=base_url,
        )

        with self._lock, self._write_transaction() as connection:
            existing_replica = connection.execute(
                """
                SELECT shard_id
                FROM shard_replicas
                WHERE replica_id = ?
                """,
                (replica_id,),
            ).fetchone()
            if (
                existing_replica is not None
                and existing_replica["shard_id"] != shard_id
            ):
                raise DuplicateReplicaIdError(
                    f"Replica ID '{replica_id}' is already registered "
                    f"in shard '{existing_replica['shard_id']}'."
                )

            existing_address = connection.execute(
                """
                SELECT shard_id, replica_id
                FROM shard_replicas
                WHERE base_url = ?
                """,
                (base_url,),
            ).fetchone()
            if existing_address is not None and (
                existing_address["shard_id"] != shard_id
                or existing_address["replica_id"] != replica_id
            ):
                raise DuplicateShardAddressError(
                    f"Address '{base_url}' is already registered."
                )

            existing = connection.execute(
                """
                SELECT role
                FROM shard_replicas
                WHERE shard_id = ? AND replica_id = ?
                """,
                (shard_id, replica_id),
            ).fetchone()

            group = connection.execute(
                """
                SELECT lifecycle_state
                FROM shard_groups
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()

            if existing is not None:
                if existing["role"] != registration.role:
                    raise ReplicaRoleConflictError(
                        f"Replica '{replica_id}' cannot change its role "
                        f"from '{existing['role']}' to '{registration.role}'."
                    )

                connection.execute(
                    """
                    UPDATE shard_replicas
                    SET base_url = ?
                    WHERE shard_id = ? AND replica_id = ?
                    """,
                    (base_url, shard_id, replica_id),
                )
                if group["lifecycle_state"] == ShardGroupLifecycle.PROVISIONING.value:
                    connection.execute(
                        """
                        UPDATE shard_groups
                        SET lifecycle_state = ?
                        WHERE shard_id = ?
                        """,
                        (ShardGroupLifecycle.INITIALIZING.value, shard_id),
                    )
                return False, normalized

            replicas = connection.execute(
                """
                SELECT role
                FROM shard_replicas
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchall()
            if registration.role == "leader" and any(
                replica["role"] == "leader" for replica in replicas
            ):
                raise DuplicateLeaderError(
                    f"Shard group '{shard_id}' already has a Leader."
                )

            if len(replicas) >= REPLICATION_FACTOR:
                raise ReplicaGroupFullError(
                    f"Shard group '{shard_id}' already has "
                    f"{REPLICATION_FACTOR} replicas."
                )

            if group is None:
                connection.execute(
                    """
                    INSERT INTO shard_groups (shard_id, lifecycle_state)
                    VALUES (?, ?)
                    """,
                    (shard_id, ShardGroupLifecycle.INITIALIZING.value),
                )
            elif group["lifecycle_state"] == ShardGroupLifecycle.PROVISIONING.value:
                connection.execute(
                    """
                    UPDATE shard_groups
                    SET lifecycle_state = ?
                    WHERE shard_id = ?
                    """,
                    (ShardGroupLifecycle.INITIALIZING.value, shard_id),
                )

            connection.execute(
                """
                INSERT INTO shard_replicas (
                    shard_id,
                    replica_id,
                    role,
                    base_url
                )
                VALUES (?, ?, ?, ?)
                """,
                (shard_id, replica_id, registration.role, base_url),
            )

            return True, normalized

    def set_lifecycle_state(
        self,
        shard_id: str,
        lifecycle_state: ShardGroupLifecycle | str,
    ) -> ShardGroupLifecycle:
        """Persist an allowed lifecycle transition for a known group."""

        try:
            target_state = ShardGroupLifecycle(lifecycle_state)
        except ValueError as exc:
            raise ValueError(
                f"Unknown shard lifecycle state '{lifecycle_state}'."
            ) from exc

        if target_state == ShardGroupLifecycle.ACTIVE:
            raise InvalidShardLifecycleTransitionError(
                "Use activate_group() after replica readiness checks."
            )

        with self._lock, self._write_transaction() as connection:
            group = connection.execute(
                """
                SELECT lifecycle_state
                FROM shard_groups
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()
            if group is None:
                raise KeyError(f"Shard group '{shard_id}' does not exist.")

            current_state = ShardGroupLifecycle(group["lifecycle_state"])
            if target_state == current_state:
                return current_state

            if target_state not in _ALLOWED_LIFECYCLE_TRANSITIONS[current_state]:
                raise InvalidShardLifecycleTransitionError(
                    f"Shard group '{shard_id}' cannot transition from "
                    f"'{current_state.value}' to '{target_state.value}'."
                )

            connection.execute(
                """
                UPDATE shard_groups
                SET lifecycle_state = ?
                WHERE shard_id = ?
                """,
                (target_state.value, shard_id),
            )
            return target_state

    def activate_group(
        self,
        shard_id: str,
        verified_replicas: list[ShardRegistration],
    ) -> ShardGroupLifecycle:
        """Atomically activate an INITIALIZING group matching verified replicas."""

        with self._lock, self._write_transaction() as connection:
            group = connection.execute(
                """
                SELECT lifecycle_state
                FROM shard_groups
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()
            if group is None:
                raise KeyError(f"Shard group '{shard_id}' does not exist.")

            current_state = ShardGroupLifecycle(group["lifecycle_state"])
            if current_state != ShardGroupLifecycle.INITIALIZING:
                raise InvalidShardLifecycleTransitionError(
                    f"Shard group '{shard_id}' must be INITIALIZING before "
                    f"activation, not '{current_state.value}'."
                )

            actual_rows = connection.execute(
                """
                SELECT shard_id, replica_id, role, base_url
                FROM shard_replicas
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchall()
            actual_replicas = [self._registration_from_row(row) for row in actual_rows]

            def signature(replica: ShardRegistration) -> tuple[str, str, str, str]:
                return (
                    replica.shard_id,
                    replica.replica_id,
                    replica.role,
                    str(replica.base_url).rstrip("/"),
                )

            verified_signatures = {signature(replica) for replica in verified_replicas}
            actual_signatures = {signature(replica) for replica in actual_replicas}
            if (
                len(verified_signatures) != len(verified_replicas)
                or verified_signatures != actual_signatures
            ):
                raise ShardReplicaSetChangedError(
                    f"Shard group '{shard_id}' changed after readiness checks."
                )

            leader_count = sum(replica.role == "leader" for replica in actual_replicas)
            follower_count = sum(
                replica.role == "follower" for replica in actual_replicas
            )
            if (
                len(actual_replicas) != REPLICATION_FACTOR
                or leader_count != 1
                or follower_count != REPLICATION_FACTOR - 1
            ):
                raise IncompleteShardGroupError(
                    f"Shard group '{shard_id}' requires one Leader and "
                    f"{REPLICATION_FACTOR - 1} Followers before activation."
                )

            connection.execute(
                """
                UPDATE shard_groups
                SET lifecycle_state = ?
                WHERE shard_id = ?
                """,
                (ShardGroupLifecycle.ACTIVE.value, shard_id),
            )
            return ShardGroupLifecycle.ACTIVE

    def bootstrap_committed_topology(self, shard_id: str) -> bool:
        """
        Add the first ACTIVE shard group to the initial committed topology.

        Existing committed topology is never modified by this operation.
        Returns True if the initial topology was created.
        """
        with self._lock, self._write_transaction() as connection:
            committed = connection.execute(
                """
                SELECT 1
                FROM shard_topology_members
                WHERE topology = 'committed'
                LIMIT 1
                """
            ).fetchone()

            if committed is not None:
                return False

            group = connection.execute(
                """
                SELECT lifecycle_state
                FROM shard_groups
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()

            if (
                group is None
                or group["lifecycle_state"] != ShardGroupLifecycle.ACTIVE.value
            ):
                raise InvalidShardTopologyError(
                    f"Shard group '{shard_id}' must be ACTIVE "
                    "before topology bootstrap."
                )

            leader = connection.execute(
                """
                SELECT 1
                FROM shard_replicas
                WHERE shard_id = ? AND role = 'leader'
                """,
                (shard_id,),
            ).fetchone()

            if leader is None:
                raise InvalidShardTopologyError(
                    f"Shard group '{shard_id}' has no registered Leader."
                )

            connection.execute(
                """
                INSERT INTO shard_topology_members (
                    topology,
                    shard_id,
                    ordinal
                )
                VALUES ('committed', ?, 0)
                """,
                (shard_id,),
            )

        return True

    def get_topology(self, topology: str = "committed") -> tuple[str, ...]:
        if topology not in {"committed", "target"}:
            raise ValueError("topology must be 'committed' or 'target'.")

        with self._lock:
            rows = self._connection.execute(
                """
                SELECT shard_id
                FROM shard_topology_members
                WHERE topology = ?
                ORDER BY ordinal
                """,
                (topology,),
            ).fetchall()
            return tuple(row["shard_id"] for row in rows)

    def set_target_topology(self, shard_ids: Iterable[str]) -> tuple[str, ...]:
        """Persist a target topology without changing committed routing."""

        target_ids = tuple(shard_ids)
        if not target_ids:
            raise InvalidShardTopologyError("Target topology cannot be empty.")
        if len(set(target_ids)) != len(target_ids):
            raise InvalidShardTopologyError(
                "Target topology cannot contain duplicate shard IDs."
            )

        with self._lock, self._write_transaction() as connection:
            for shard_id in target_ids:
                group = connection.execute(
                    """
                    SELECT lifecycle_state
                    FROM shard_groups
                    WHERE shard_id = ?
                    """,
                    (shard_id,),
                ).fetchone()
                if group is None:
                    raise InvalidShardTopologyError(
                        f"Shard group '{shard_id}' does not exist."
                    )
                if group["lifecycle_state"] != ShardGroupLifecycle.ACTIVE.value:
                    raise InvalidShardTopologyError(
                        f"Shard group '{shard_id}' is not ACTIVE."
                    )

            connection.execute(
                "DELETE FROM shard_topology_members WHERE topology = 'target'"
            )
            connection.executemany(
                """
                INSERT INTO shard_topology_members (topology, shard_id, ordinal)
                VALUES ('target', ?, ?)
                """,
                ((shard_id, ordinal) for ordinal, shard_id in enumerate(target_ids)),
            )

        return target_ids

    def commit_target_topology(self) -> tuple[str, ...]:
        """Atomically replace committed routing with the verified target."""

        with self._lock, self._write_transaction() as connection:
            target_rows = connection.execute(
                """
                SELECT topology.shard_id, topology.ordinal,
                    groups.lifecycle_state
                FROM shard_topology_members AS topology
                JOIN shard_groups AS groups USING (shard_id)
                WHERE topology.topology = 'target'
                ORDER BY topology.ordinal
                """
            ).fetchall()
            if not target_rows:
                raise InvalidShardTopologyError(
                    "Cannot commit an empty target topology."
                )

            unavailable = [
                row["shard_id"]
                for row in target_rows
                if row["lifecycle_state"] != ShardGroupLifecycle.ACTIVE.value
            ]
            if unavailable:
                raise InvalidShardTopologyError(
                    "Target topology contains non-ACTIVE shard groups: "
                    + ", ".join(unavailable)
                    + "."
                )

            connection.execute(
                """
                DELETE FROM shard_topology_members
                WHERE topology = 'committed'
                """
            )
            connection.executemany(
                """
                INSERT INTO shard_topology_members (topology, shard_id, ordinal)
                VALUES ('committed', ?, ?)
                """,
                ((row["shard_id"], row["ordinal"]) for row in target_rows),
            )
            connection.execute(
                """
                DELETE FROM shard_topology_members
                WHERE topology = 'target'
                """
            )

        return tuple(row["shard_id"] for row in target_rows)

    def get_committed_leaders(self) -> list[ShardRegistration]:
        """Return leaders present in the committed topology."""

        with self._lock:
            rows = self._connection.execute(
                """
                SELECT replicas.shard_id, replicas.replica_id,
                    replicas.role, replicas.base_url
                FROM shard_topology_members AS topology
                JOIN shard_groups AS groups USING (shard_id)
                JOIN shard_replicas AS replicas USING (shard_id)
                WHERE topology.topology = 'committed'
                    AND replicas.role = 'leader'
                ORDER BY topology.ordinal
                """
            ).fetchall()
            return [self._registration_from_row(row) for row in rows]

    def get_lifecycle_state(
        self,
        shard_id: str,
    ) -> ShardGroupLifecycle | None:
        with self._lock:
            row = self._connection.execute(
                """
                SELECT lifecycle_state
                FROM shard_groups
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()
            return (
                ShardGroupLifecycle(row["lifecycle_state"]) if row is not None else None
            )

    def get(self, shard_id: str) -> ShardRegistration | None:
        """Return the Leader of a logical shard group."""

        with self._lock:
            row = self._connection.execute(
                """
                SELECT shard_id, replica_id, role, base_url
                FROM shard_replicas
                WHERE shard_id = ? AND role = 'leader'
                """,
                (shard_id,),
            ).fetchone()
            return self._registration_from_row(row) if row is not None else None

    def get_replicas(self, shard_id: str) -> list[ShardRegistration]:
        """Return all registered replicas of a logical shard group."""

        with self._lock:
            rows = self._connection.execute(
                """
                SELECT shard_id, replica_id, role, base_url
                FROM shard_replicas
                WHERE shard_id = ?
                ORDER BY rowid
                """,
                (shard_id,),
            ).fetchall()
            return [self._registration_from_row(row) for row in rows]

    def get_all(self) -> list[ShardRegistration]:
        """Return one Leader per logical shard group."""

        with self._lock:
            rows = self._connection.execute(
                """
                SELECT shard_id, replica_id, role, base_url
                FROM shard_replicas
                WHERE role = 'leader'
                ORDER BY rowid
                """
            ).fetchall()
            return [self._registration_from_row(row) for row in rows]

    def remove_evacuated_group(self, shard_id: str) -> None:
        """Remove an evacuated group that is no longer part of any topology."""

        with self._lock, self._write_transaction() as connection:
            group = connection.execute(
                """
                SELECT lifecycle_state
                FROM shard_groups
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()

            if group is None:
                raise KeyError(f"Shard group '{shard_id}' does not exist.")

            if group["lifecycle_state"] != ShardGroupLifecycle.UNAVAILABLE.value:
                raise InvalidShardLifecycleTransitionError(
                    f"Shard group '{shard_id}' must be UNAVAILABLE before removal."
                )

            topology_membership = connection.execute(
                """
                SELECT topology
                FROM shard_topology_members
                WHERE shard_id = ?
                """,
                (shard_id,),
            ).fetchone()

            if topology_membership is not None:
                raise InvalidShardTopologyError(
                    f"Shard group '{shard_id}' is still present in "
                    f"the {topology_membership['topology']} topology."
                )

            connection.execute(
                "DELETE FROM shard_groups WHERE shard_id = ?",
                (shard_id,),
            )

    def clear(self) -> None:
        """Remove all registered groups and replicas."""

        with self._lock, self._write_transaction() as connection:
            connection.execute("DELETE FROM shard_groups")

    def close(self) -> None:
        """Close the registry database connection."""

        with self._lock:
            self._connection.close()


shard_registry = ShardRegistry(
    settings.shard_registry_db_path,
    publish_metrics=True,
)
