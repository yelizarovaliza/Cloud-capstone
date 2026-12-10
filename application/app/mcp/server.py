import os

from mcp.server.fastmcp import FastMCP

from app.mcp.authorization import load_authorization
from app.mcp.coordinator_client import CoordinatorClient
from app.mcp.tools import register_tools


def create_server() -> FastMCP:
    authorization = load_authorization()

    coordinator_url = os.getenv(
        "COORDINATOR_BASE_URL",
        "http://localhost:8000",
    )

    coordinator = CoordinatorClient(coordinator_url)

    mcp = FastMCP("Cloud Capstone")

    register_tools(
        mcp=mcp,
        coordinator=coordinator,
        authorization=authorization,
    )

    return mcp


def main() -> None:
    server = create_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
