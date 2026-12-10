import json

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session

from app.mcp.authorization import Authorization
from app.mcp.coordinator_client import CoordinatorAPIError
from app.mcp.tools import register_tools


class FakeCoordinator:
    def __init__(self):
        self.calls = []
        self.record = {
            "tableName": "users",
            "partitionKey": "user-1",
            "value": {"name": "Test User"},
        }

    async def exists(self, table, partition_key):
        self.calls.append(("exists", table, partition_key))
        return {
            "tableName": table,
            "partitionKey": partition_key,
            "exists": True,
        }

    async def create(self, table, partition_key, content):
        self.calls.append(("create", table, partition_key, content))
        return {"created": True, "value": content}

    async def read(self, table, partition_key):
        self.calls.append(("read", table, partition_key))
        return self.record

    async def delete(self, table, partition_key):
        self.calls.append(("delete", table, partition_key))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def mcp_setup():
    server = FastMCP("Cloud Capstone Test")
    coordinator = FakeCoordinator()
    authorization = Authorization(frozenset({"read", "write", "delete"}))

    register_tools(server, coordinator, authorization)

    return server, coordinator


def get_payload(result):
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return structured

    return json.loads(result.content[0].text)


@pytest.mark.anyio
async def test_mcp_discovers_all_four_tools(mcp_setup):
    server, _ = mcp_setup

    async with create_connected_server_and_client_session(server) as session:
        result = await session.list_tools()

    tools = {tool.name: tool for tool in result.tools}

    assert set(tools) == {"EXISTS", "CREATE", "READ", "DELETE"}

    assert set(tools["EXISTS"].inputSchema["properties"]) == {
        "table",
        "partitionKey",
    }
    assert set(tools["CREATE"].inputSchema["properties"]) == {
        "table",
        "partitionKey",
        "content",
    }
    assert set(tools["READ"].inputSchema["properties"]) == {
        "table",
        "partitionKey",
    }
    assert set(tools["DELETE"].inputSchema["properties"]) == {
        "table",
        "partitionKey",
        "confirm",
    }


@pytest.mark.anyio
async def test_mcp_supports_all_record_operations(mcp_setup):
    server, coordinator = mcp_setup

    async with create_connected_server_and_client_session(server) as session:
        exists_result = await session.call_tool(
            "EXISTS",
            {"table": "users", "partitionKey": "user-1"},
        )
        create_result = await session.call_tool(
            "CREATE",
            {
                "table": "users",
                "partitionKey": "user-2",
                "content": {"name": "Another User"},
            },
        )
        read_result = await session.call_tool(
            "READ",
            {"table": "users", "partitionKey": "user-1"},
        )
        delete_result = await session.call_tool(
            "DELETE",
            {
                "table": "users",
                "partitionKey": "user-1",
                "confirm": True,
            },
        )

    assert get_payload(exists_result)["data"]["exists"] is True
    assert get_payload(create_result)["data"]["created"] is True

    read_payload = get_payload(read_result)
    assert read_payload["content_trust"] == "untrusted"
    assert read_payload["data"]["value"]["name"] == "Test User"

    assert get_payload(delete_result)["data"]["deleted"] is True

    assert [call[0] for call in coordinator.calls] == [
        "exists",
        "create",
        "read",
        "delete",
    ]


@pytest.mark.anyio
async def test_read_permission_does_not_allow_write_or_delete():
    server = FastMCP("Cloud Capstone Read-only Test")
    coordinator = FakeCoordinator()

    register_tools(
        server,
        coordinator,
        Authorization(frozenset({"read"})),
    )

    async with create_connected_server_and_client_session(server) as session:
        read_result = await session.call_tool(
            "READ",
            {"table": "users", "partitionKey": "user-1"},
        )
        create_result = await session.call_tool(
            "CREATE",
            {
                "table": "users",
                "partitionKey": "user-2",
                "content": {"name": "Test"},
            },
        )
        delete_result = await session.call_tool(
            "DELETE",
            {
                "table": "users",
                "partitionKey": "user-1",
                "confirm": True,
            },
        )

    assert get_payload(read_result)["ok"] is True
    assert get_payload(create_result)["error"]["code"] == "permission_denied"
    assert get_payload(delete_result)["error"]["code"] == "permission_denied"

    assert [call[0] for call in coordinator.calls] == ["read"]


@pytest.mark.anyio
async def test_delete_requires_explicit_confirmation(mcp_setup):
    server, coordinator = mcp_setup

    async with create_connected_server_and_client_session(server) as session:
        result = await session.call_tool(
            "DELETE",
            {
                "table": "users",
                "partitionKey": "user-1",
                "confirm": False,
            },
        )

    payload = get_payload(result)

    assert payload["ok"] is False
    assert payload["error"]["code"] == "confirmation_required"
    assert coordinator.calls == []


@pytest.mark.anyio
async def test_invalid_table_name_is_rejected(mcp_setup):
    server, coordinator = mcp_setup

    async with create_connected_server_and_client_session(server) as session:
        result = await session.call_tool(
            "READ",
            {"table": "invalid table name", "partitionKey": "user-1"},
        )

    payload = get_payload(result)

    assert payload["ok"] is False
    assert payload["error"]["code"] == "invalid_argument"
    assert coordinator.calls == []


@pytest.mark.anyio
async def test_coordinator_errors_are_returned_predictably():
    class FailingCoordinator(FakeCoordinator):
        async def read(self, table, partition_key):
            raise CoordinatorAPIError(
                404,
                "Record not found",
                "The requested record does not exist.",
            )

    server = FastMCP("Cloud Capstone Error Test")

    register_tools(
        server,
        FailingCoordinator(),
        Authorization(frozenset({"read"})),
    )

    async with create_connected_server_and_client_session(server) as session:
        result = await session.call_tool(
            "READ",
            {"table": "users", "partitionKey": "missing"},
        )

    payload = get_payload(result)

    assert payload["ok"] is False
    assert payload["error"]["code"] == "not_found"
    assert payload["error"]["message"] == "Record not found"
    assert payload["error"]["detail"] == "The requested record does not exist."
