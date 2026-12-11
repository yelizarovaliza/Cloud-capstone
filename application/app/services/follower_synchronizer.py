import asyncio
import logging
from urllib.parse import quote

import httpx

from app.observability.metrics import REPLICATION_LAG
from app.schemas.replication_event import ReplicationEvent
from app.schemas.shard import ShardRegistration
from app.storage.sqlite_record_store import SQLiteRecordStore

logger = logging.getLogger(__name__)


class FollowerSynchronizer:
    """Pull and apply ordered replication events from the group's Leader."""

    timeout = 5.0

    def __init__(
        self,
        coordinator_url: str,
        shard_id: str,
        record_store: SQLiteRecordStore,
        replica_id: str = "unknown",
        poll_interval: float = 1.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if poll_interval <= 0:
            raise ValueError("poll_interval must be greater than zero.")

        self.coordinator_url = coordinator_url.rstrip("/")
        self.shard_id = shard_id
        self.replica_id = replica_id
        self.record_store = record_store
        self.poll_interval = poll_interval
        self.transport = transport
        self.is_ready = False
        self.last_leader_offset: int | None = None
        self.last_follower_offset: int | None = None

        REPLICATION_LAG.labels(
            shard_id=self.shard_id,
            replica_id=self.replica_id,
        ).set(0)

    async def synchronize_once(self) -> int:
        """Fetch and apply one available batch, returning applied count."""

        async with httpx.AsyncClient(
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            return await self._synchronize_once(client)

    async def _synchronize_once(self, client: httpx.AsyncClient) -> int:
        registrations_url = (
            f"{self.coordinator_url}/v1/internal/shards/"
            f"{quote(self.shard_id, safe='')}/replicas"
        )
        registrations_response = await client.get(registrations_url)

        if registrations_response.status_code == 404:
            self.is_ready = False
            return 0

        registrations_response.raise_for_status()
        registration_payload = registrations_response.json()

        if not isinstance(registration_payload, list):
            raise TypeError("Coordinator returned an invalid replica list.")

        registrations = [
            ShardRegistration.model_validate(item) for item in registration_payload
        ]

        leader = next(
            (replica for replica in registrations if replica.role == "leader"),
            None,
        )

        if leader is None:
            self.is_ready = False
            return 0

        leader_url = str(leader.base_url).rstrip("/")

        status_response = await client.get(
            f"{leader_url}/v1/internal/replication/status"
        )
        status_response.raise_for_status()

        status_payload = status_response.json()

        if not isinstance(status_payload, dict):
            raise TypeError("Leader returned an invalid replication status.")

        leader_shard_id = status_payload.get("shardId")
        leader_offset = status_payload.get("lastOffset")

        if leader_shard_id != self.shard_id:
            raise ValueError("Leader returned a status for a different shard.")

        if (
            isinstance(leader_offset, bool)
            or not isinstance(leader_offset, int)
            or leader_offset < 0
        ):
            raise ValueError("Leader returned an invalid replication offset.")

        after_offset = self.record_store.get_last_applied_offset()

        events_response = await client.get(
            f"{leader_url}/v1/internal/replication/events",
            params={"afterOffset": after_offset},
        )
        events_response.raise_for_status()

        event_payload = events_response.json()

        if not isinstance(event_payload, list):
            raise TypeError("Leader returned an invalid replication event list.")

        events = [ReplicationEvent.model_validate(item) for item in event_payload]

        applied_count = 0

        for event in events:
            if self.record_store.apply_replication_event(event):
                applied_count += 1

        follower_offset = self.record_store.get_last_applied_offset()
        replication_lag = max(0, leader_offset - follower_offset)
        self.last_leader_offset = leader_offset
        self.last_follower_offset = follower_offset
        self.is_ready = follower_offset == leader_offset

        REPLICATION_LAG.labels(
            shard_id=self.shard_id,
            replica_id=self.replica_id,
        ).set(replication_lag)

        return applied_count

    async def run_forever(self) -> None:
        """Poll continuously, retrying transient network and server failures."""

        async with httpx.AsyncClient(
            timeout=self.timeout,
            transport=self.transport,
        ) as client:
            while True:
                try:
                    await self._synchronize_once(client)

                except httpx.RequestError:
                    self.is_ready = False
                    logger.warning(
                        "Could not reach the Coordinator or Leader for shard %s; "
                        "will retry.",
                        self.shard_id,
                        exc_info=True,
                    )

                except httpx.HTTPStatusError as exc:
                    self.is_ready = False
                    status_code = exc.response.status_code

                    if status_code < 500 and status_code not in {408, 429}:
                        raise

                    logger.warning(
                        "Coordinator or Leader returned HTTP %s for shard %s; "
                        "will retry.",
                        status_code,
                        self.shard_id,
                    )

                await asyncio.sleep(self.poll_interval)
