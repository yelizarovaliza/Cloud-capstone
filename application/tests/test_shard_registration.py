import asyncio
import json
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app.shard.main import app
from app.shard.registration import register_with_coordinator


def test_registration_sends_correct_request():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == (
            "http://coordinator:8000/v1/internal/shards/register"
        )

        payload = json.loads(request.content)

        assert payload == {
            "shardId": "shard-1",
            "replicaId": "replica-1",
            "role": "leader",
            "baseUrl": "http://shard-1:8001",
        }

        return httpx.Response(
            201,
            json={
                "shardId": "shard-1",
                "registered": True,
                "virtualNodeCount": 128,
            },
        )

    transport = httpx.MockTransport(handler)

    result = asyncio.run(
        register_with_coordinator(
            coordinator_url="http://coordinator:8000",
            shard_id="shard-1",
            replica_id="replica-1",
            role="leader",
            base_url="http://shard-1:8001",
            transport=transport,
        )
    )

    assert result["registered"] is True
    assert result["virtualNodeCount"] == 128


def test_registration_fails_when_coordinator_returns_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    transport = httpx.MockTransport(handler)

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(
            register_with_coordinator(
                coordinator_url="http://coordinator:8000",
                shard_id="shard-1",
                replica_id="replica-1",
                role="leader",
                base_url="http://shard-1:8001",
                transport=transport,
            )
        )


def test_shard_registers_during_startup(monkeypatch):
    monkeypatch.setenv("SHARD_ID", "shard-1")
    monkeypatch.setenv("SHARD_REPLICA_ID", "replica-1")
    monkeypatch.setenv("SHARD_ROLE", "leader")
    monkeypatch.setenv(
        "SHARD_BASE_URL",
        "http://127.0.0.1:8001",
    )
    monkeypatch.setenv(
        "COORDINATOR_URL",
        "http://127.0.0.1:8000",
    )

    calls = []

    async def fake_register(
        coordinator_url: str,
        shard_id: str,
        replica_id: str,
        role: str,
        base_url: str,
    ) -> dict:
        calls.append((coordinator_url, shard_id, replica_id, role, base_url))
        return {
            "shardId": shard_id,
            "registered": True,
            "virtualNodeCount": 128,
        }

    monkeypatch.setattr(
        "app.shard.main.register_with_coordinator",
        fake_register,
    )

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert app.state.shard_id == "shard-1"
        assert app.state.replica_id == "replica-1"

    assert calls == [
        (
            "http://127.0.0.1:8000",
            "shard-1",
            "replica-1",
            "leader",
            "http://127.0.0.1:8001",
        )
    ]


def test_default_database_path_includes_replica_id(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SHARD_ID", "shard-1")
    monkeypatch.setenv("SHARD_REPLICA_ID", "replica-2")
    monkeypatch.setenv("SHARD_ROLE", "leader")
    monkeypatch.setenv("SHARD_BASE_URL", "http://127.0.0.1:8002")
    monkeypatch.setenv("COORDINATOR_URL", "http://127.0.0.1:8000")
    monkeypatch.delenv("SHARD_DB_PATH", raising=False)

    async def fake_register(
        coordinator_url: str,
        shard_id: str,
        replica_id: str,
        role: str,
        base_url: str,
    ) -> dict:
        return {
            "shardId": shard_id,
            "registered": True,
            "virtualNodeCount": 128,
        }

    monkeypatch.setattr(
        "app.shard.main.register_with_coordinator",
        fake_register,
    )

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert app.state.record_store.database_path.resolve() == (
            tmp_path / "data" / "shard-1-replica-2.sqlite3"
        )


def test_follower_starts_and_stops_background_synchronization(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("SHARD_ID", "shard-1")
    monkeypatch.setenv("SHARD_REPLICA_ID", "replica-2")
    monkeypatch.setenv("SHARD_ROLE", "follower")
    monkeypatch.setenv("SHARD_BASE_URL", "http://127.0.0.1:8002")
    monkeypatch.setenv("COORDINATOR_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("SHARD_DB_PATH", str(tmp_path / "follower.sqlite3"))

    async def fake_register(
        coordinator_url: str,
        shard_id: str,
        replica_id: str,
        role: str,
        base_url: str,
    ) -> dict:
        return {
            "shardId": shard_id,
            "registered": True,
            "virtualNodeCount": 128,
        }

    started = Event()
    stopped = Event()

    async def fake_run_forever(self):
        started.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    monkeypatch.setattr(
        "app.shard.main.register_with_coordinator",
        fake_register,
    )
    monkeypatch.setattr(
        "app.shard.main.FollowerSynchronizer.run_forever",
        fake_run_forever,
    )

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert app.state.role == "follower"
        assert app.state.record_store.database_path == (tmp_path / "follower.sqlite3")
        assert started.wait(timeout=1)

    assert stopped.wait(timeout=1)


def test_shard_startup_fails_without_required_configuration(
    monkeypatch,
):
    monkeypatch.delenv("SHARD_ID", raising=False)
    monkeypatch.delenv("SHARD_REPLICA_ID", raising=False)
    monkeypatch.delenv("SHARD_ROLE", raising=False)
    monkeypatch.delenv("SHARD_BASE_URL", raising=False)
    monkeypatch.delenv("COORDINATOR_URL", raising=False)

    with pytest.raises(RuntimeError), TestClient(app):
        pass
