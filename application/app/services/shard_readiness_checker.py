import asyncio
from dataclasses import dataclass

import httpx

from app.schemas.shard import ShardRegistration


@dataclass(frozen=True)
class ReadinessResult:
    ready: bool
    replica_errors: dict[str, str]


class ShardReadinessChecker:
    """Check that every registered replica reports a matching ready state."""

    def __init__(
        self,
        timeout: float = 2.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero.")
        self.timeout = timeout
        self.transport = transport

    async def check_group(
        self,
        shard_id: str,
        replicas: list[ShardRegistration],
    ) -> ReadinessResult:
        if not replicas:
            return ReadinessResult(
                ready=False,
                replica_errors={"<group>": "No replicas are registered."},
            )

        async with httpx.AsyncClient(
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            outcomes = await asyncio.gather(
                *(
                    self._check_replica(client, shard_id, replica)
                    for replica in replicas
                )
            )

        replica_errors = {
            replica.replica_id: error
            for replica, error in zip(replicas, outcomes, strict=True)
            if error is not None
        }
        return ReadinessResult(
            ready=not replica_errors,
            replica_errors=replica_errors,
        )

    @staticmethod
    async def _check_replica(
        client: httpx.AsyncClient,
        shard_id: str,
        replica: ShardRegistration,
    ) -> str | None:
        health_url = f"{str(replica.base_url).rstrip('/')}/health"

        try:
            response = await client.get(health_url)
            response.raise_for_status()
        except httpx.TimeoutException:
            return "Health request timed out."
        except httpx.HTTPStatusError as exc:
            return f"Health endpoint returned HTTP {exc.response.status_code}."
        except httpx.RequestError as exc:
            return f"Health request failed: {exc}."

        if response.status_code != 200:
            return f"Expected HTTP 200, got {response.status_code}."

        try:
            payload = response.json()
        except ValueError:
            return "Health endpoint returned invalid JSON."

        if not isinstance(payload, dict):
            return "Health endpoint must return a JSON object."

        expected = {
            "status": "ok",
            "ready": True,
            "storageReady": True,
            "replicationReady": True,
            "shardId": shard_id,
            "replicaId": replica.replica_id,
            "role": replica.role,
        }
        mismatches = []
        for field, expected_value in expected.items():
            actual_value = payload.get(field)
            matches = (
                actual_value is expected_value
                if isinstance(expected_value, bool)
                else actual_value == expected_value
            )
            if not matches:
                mismatches.append(
                    f"{field} expected {expected_value!r}, got {actual_value!r}"
                )

        return "; ".join(mismatches) if mismatches else None


shard_readiness_checker = ShardReadinessChecker()
