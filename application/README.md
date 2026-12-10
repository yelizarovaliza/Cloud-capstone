# Cloud Capstone Application

Python application scaffold for the Cloud Capstone project. It currently provides only a health-check endpoint; key-value, Coordinator, and Shard behavior has not been implemented.

## Setup

From this directory, create and activate a virtual environment, then install the application and test dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[test]"
```

Copy `.env.example` to `.env` and adjust local settings as needed.

## Run

```powershell
uvicorn app.main:app --reload
```

The health endpoint is available at `http://127.0.0.1:8000/health`.
The Coordinator persists shard membership and lifecycle state in
`data/coordinator-registry.sqlite3` by default. Set
`SHARD_REGISTRY_DB_PATH` to use another SQLite file. The Docker Compose
Coordinator stores this file in the persistent `coordinator_data` volume.

## Test

```powershell
pytest
```

## Milestone 4

The application also provides an MCP server that exposes the Coordinator
record API through the `EXISTS`, `CREATE`, `READ`, and `DELETE` tools.

The MCP server uses local environment configuration:

- `MCP_AUTH_TOKEN`
- `MCP_CREDENTIALS_JSON`
- `COORDINATOR_BASE_URL` (defaults to `http://localhost:8000`)

Start the server from this directory after starting the root Docker Compose
stack:

```powershell
$env:MCP_AUTH_TOKEN = "local-demo-token"
$env:MCP_CREDENTIALS_JSON = '{"local-demo-token":["read","write"]}'
$env:COORDINATOR_BASE_URL = "http://localhost:8000"

python -m app.mcp.server
```

The server uses STDIO and is intended to be launched by an MCP-compatible
client. The example credential grants read and write permissions, but not
delete permission.

See the repository [MCP documentation](../docs/testing/mcp-server.md) and
[M4 local runbook](../docs/testing/milestone-4-local-runbook.md).
