import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from app.observability.logging import install_request_logging
from app.observability.metrics import install_metrics
from app.services.follower_synchronizer import FollowerSynchronizer
from app.shard.registration import register_with_coordinator
from app.shard.routes.records import router as records_router
from app.shard.routes.replication import router as replication_router
from app.storage.sqlite_record_store import SQLiteRecordStore


def required_env(name: str) -> str:
    value = os.getenv(name)

    if not value:
        raise RuntimeError(f"Required environment variable '{name}' is not set.")

    return value


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize local storage and register the Shard."""

    shard_id = required_env("SHARD_ID")
    replica_id = required_env("SHARD_REPLICA_ID")
    role = required_env("SHARD_ROLE")
    base_url = required_env("SHARD_BASE_URL")
    coordinator_url = required_env("COORDINATOR_URL")

    app.state.shard_id = shard_id
    app.state.replica_id = replica_id

    database_path = Path(
        os.getenv(
            "SHARD_DB_PATH",
            f"data/{shard_id}-{replica_id}.sqlite3",
        )
    )

    record_store = SQLiteRecordStore(
        database_path=database_path,
        shard_id=shard_id,
    )
    record_store.initialize()

    app.state.record_store = record_store
    app.state.role = role
    app.state.follower_synchronizer = None

    registration_result = await register_with_coordinator(
        coordinator_url=coordinator_url,
        shard_id=shard_id,
        replica_id=replica_id,
        role=role,
        base_url=base_url,
    )

    app.state.registration = registration_result

    sync_task: asyncio.Task[None] | None = None
    if role == "follower":
        synchronizer = FollowerSynchronizer(
            coordinator_url=coordinator_url,
            shard_id=shard_id,
            record_store=record_store,
            replica_id=replica_id,
        )
        app.state.follower_synchronizer = synchronizer
        sync_task = asyncio.create_task(synchronizer.run_forever())

    try:
        yield
    finally:
        if sync_task is not None:
            sync_task.cancel()
            try:
                await sync_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="Cloud Capstone Shard",
    version="0.1.0",
    lifespan=lifespan,
)
install_metrics(app, service="shard")
install_request_logging(app, service="shard")

app.include_router(records_router)
app.include_router(replication_router)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str | bool | None]:
    record_store = getattr(app.state, "record_store", None)
    synchronizer = getattr(app.state, "follower_synchronizer", None)
    role = getattr(app.state, "role", None)

    storage_ready = record_store is not None

    if role == "follower":
        replication_ready = synchronizer is not None and synchronizer.is_ready
    else:
        replication_ready = role == "leader"

    ready = storage_ready and replication_ready

    return {
        "status": "ok" if ready else "not_ready",
        "ready": ready,
        "storageReady": storage_ready,
        "replicationReady": replication_ready,
        "shardId": getattr(app.state, "shard_id", None),
        "replicaId": getattr(app.state, "replica_id", None),
        "role": role,
        "processHealthy": True,
        "replicaReady": ready,
    }
