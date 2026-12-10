import asyncio

import httpx
import pytest

from app.mcp.coordinator_client import (
    CoordinatorAPIError,
    CoordinatorClient,
)


def mock_client(monkeypatch, handler):
    original_client = httpx.AsyncClient

    def create_client(**kwargs):
        return original_client(
            transport=httpx.MockTransport(handler),
            **kwargs,
        )

    monkeypatch.setattr(
        "app.mcp.coordinator_client.httpx.AsyncClient",
        create_client,
    )


def test_exists_sends_get_request(monkeypatch):
    async def handler(request):
        assert request.method == "GET"
        assert request.url.path.endswith("/exists")
        return httpx.Response(200, json={"exists": True})

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    result = asyncio.run(client.exists("users", "alice"))

    assert result == {"exists": True}


def test_create_sends_post_with_content(monkeypatch):
    async def handler(request):
        assert request.method == "POST"
        assert request.read() == b'{"value":{"name":"Alice"}}'
        return httpx.Response(201, json={"created": True})

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    result = asyncio.run(client.create("users", "alice", {"name": "Alice"}))

    assert result == {"created": True}


def test_read_sends_get_request(monkeypatch):
    async def handler(request):
        assert request.method == "GET"
        return httpx.Response(
            200,
            json={"value": {"name": "Alice"}},
        )

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    result = asyncio.run(client.read("users", "alice"))

    assert result == {"value": {"name": "Alice"}}


def test_delete_sends_delete_request(monkeypatch):
    async def handler(request):
        assert request.method == "DELETE"
        return httpx.Response(204)

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    result = asyncio.run(client.delete("users", "alice"))

    assert result is None


def test_record_path_url_encodes_partition_key():
    path = CoordinatorClient._record_path("users", "alice/smith")

    assert path == "/v1/tables/users/records/alice%2Fsmith"


def test_coordinator_error_preserves_status_and_detail(monkeypatch):
    async def handler(request):
        return httpx.Response(
            404,
            json={
                "title": "Not found",
                "detail": "Record does not exist",
            },
        )

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    with pytest.raises(CoordinatorAPIError) as error:
        asyncio.run(client.read("users", "missing"))

    assert error.value.status_code == 404
    assert error.value.message == "Not found"
    assert error.value.detail == "Record does not exist"


def test_invalid_coordinator_json_is_rejected(monkeypatch):
    async def handler(request):
        return httpx.Response(200, text="not-json")

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    with pytest.raises(CoordinatorAPIError) as error:
        asyncio.run(client.read("users", "alice"))

    assert error.value.status_code == 502


def test_coordinator_timeout_is_reported(monkeypatch):
    async def handler(request):
        raise httpx.ReadTimeout("Timed out")

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    with pytest.raises(CoordinatorAPIError) as error:
        asyncio.run(client.read("users", "alice"))

    assert error.value.status_code == 503


def test_coordinator_connection_error_is_reported(monkeypatch):
    async def handler(request):
        raise httpx.ConnectError("Connection failed")

    mock_client(monkeypatch, handler)
    client = CoordinatorClient("http://coordinator")

    with pytest.raises(CoordinatorAPIError) as error:
        asyncio.run(client.read("users", "alice"))

    assert error.value.status_code == 503
