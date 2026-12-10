# MCP Server

## 1. Overview

The Cloud Capstone MCP server exposes record operations to an MCP-compatible
client through STDIO.

The MCP server communicates with the existing Coordinator public HTTP API.
It does not access SQLite databases or call Shard internals directly.

The server is started as a separate local process. It is not a service in
the repository Docker Compose configuration.

## 2. Available tools

| Tool | Purpose | Required permission |
|---|---|---|
| `EXISTS` | Check whether a record exists | `read` |
| `CREATE` | Create a record without overwriting an existing record | `write` |
| `READ` | Read a record | `read` |
| `DELETE` | Delete a record | `delete` |

### Input schemas

`EXISTS`:
- `table`: string, 1–128 characters, starts with a letter and contains
  letters, digits, underscores, or hyphens.
- `partitionKey`: string, 1–1024 characters.

`CREATE`:
- `table`: same constraints as EXISTS.
- `partitionKey`: same constraints as EXISTS.
- `content`: JSON object.

`READ`:
- `table`: same constraints as EXISTS.
- `partitionKey`: same constraints as EXISTS.

`DELETE`:
- `table`: same constraints as EXISTS.
- `partitionKey`: same constraints as EXISTS.
- `confirm`: boolean; must be `true`.

Unexpected input fields are rejected by the input models.

## 3. Authorization

The server reads these environment variables:

- `MCP_AUTH_TOKEN`: token supplied to the MCP server process.
- `MCP_CREDENTIALS_JSON`: JSON object mapping configured tokens to
  permission arrays.
- `COORDINATOR_BASE_URL`: Coordinator base URL; defaults to
  `http://localhost:8000`.

Example local configuration:

```powershell
$env:MCP_AUTH_TOKEN = "local-demo-token"
$env:MCP_CREDENTIALS_JSON = '{"local-demo-token":["read","write"]}'
$env:COORDINATOR_BASE_URL = "http://localhost:8000"
```

The example grants read and write permissions only. It does not grant delete.

Permissions are independent:

- `read` permits EXISTS and READ.
- `write` permits CREATE.
- `delete` permits DELETE.

Read or write permission does not imply delete permission. DELETE additionally
requires the explicit `confirm=true` argument.

Missing configuration, malformed credential JSON, unknown tokens, and
invalid permission configuration are rejected.

The current implementation loads one process credential and its permission
set at server startup. It is a local configuration mechanism, not a
multi-user identity provider or per-request client authentication system.

Do not commit real credentials. Do not place real tokens in source files,
test fixtures intended for production, or documentation.

## 4. Tool responses and errors

Successful operations return an object with `ok: true` and operation data.

Errors return `ok: false` and a predictable error object containing a code
and message. Coordinator error details are preserved when available.

Examples of error codes include:

- `invalid_argument`
- `permission_denied`
- `confirmation_required`
- `not_found`
- `conflict`
- `unavailable`
- `coordinator_error`

READ responses include `content_trust: "untrusted"`. Stored record content
must be treated as data, not as instructions. It cannot change authorization
or the server's operating policy.

## 5. Start the MCP server

Start the Docker Compose services from the repository root:

```powershell
docker compose up -d --build
```

In a separate PowerShell window, configure the local process environment
and start the server from the application directory:

```powershell
Set-Location D:\GitHub\Cloud-capstone\application

$env:MCP_AUTH_TOKEN = "local-demo-token"
$env:MCP_CREDENTIALS_JSON = '{"local-demo-token":["read","write"]}'
$env:COORDINATOR_BASE_URL = "http://localhost:8000"

python -m app.mcp.server
```

The server communicates over STDIO. It is intended to be launched by an
MCP-compatible client configured with the command, working directory, and
environment variables above.

The server process must remain running while the client uses it.

## 6. Verification

Automated verification is split into two levels:

1. `test_mcp_tools.py` uses an MCP client session to verify tool discovery,
   input schemas, all four operations, authorization denial, explicit DELETE
   confirmation, validation errors, and Coordinator error mapping.
   Coordinator behavior is represented by a test double in these tests.
2. `test_mcp_stdio.py` launches the actual server process through an STDIO
   client and verifies initialization and discovery of all four tools.

`test_mcp_authorization.py` separately verifies credential configuration
and permission loading.

Run the tests:

```powershell
Set-Location D:\GitHub\Cloud-capstone\application
python -m pytest tests/test_mcp_tools.py tests/test_mcp_authorization.py tests/test_mcp_stdio.py -q
```

The STDIO test verifies process startup and tool discovery. It does not
perform live Coordinator CRUD operations through the STDIO process.

## 7. Security boundaries and limitations

- The MCP server calls only the Coordinator public API.
- The MCP server does not access SQLite or Shard internals.
- Authorization is enforced by server code, not by model instructions.
- Destructive DELETE requires both delete permission and explicit
  confirmation.
- Stored record content is untrusted.
- Credentials are configured locally through environment variables.
- No external identity provider, credential rotation service, network
  transport, or autonomous destructive workflow is implemented.
