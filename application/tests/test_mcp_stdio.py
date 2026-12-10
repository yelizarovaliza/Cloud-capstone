import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_mcp_server_works_through_stdio_client():
    async def run_client():
        env = os.environ.copy()
        env["MCP_AUTH_TOKEN"] = "stdio-test-token"
        env["MCP_CREDENTIALS_JSON"] = '{"stdio-test-token":["read","write","delete"]}'
        env["COORDINATOR_BASE_URL"] = "http://127.0.0.1:8000"

        server_params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.mcp.server"],
            env=env,
        )

        async with (
            stdio_client(server_params) as (read_stream, write_stream),
            ClientSession(read_stream, write_stream) as session,
        ):
            await session.initialize()
            result = await session.list_tools()

            assert {tool.name for tool in result.tools} == {
                "EXISTS",
                "CREATE",
                "READ",
                "DELETE",
            }

    asyncio.run(run_client())
