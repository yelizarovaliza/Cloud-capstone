# Milestone 4 Local Runbook

## 1. Prerequisites

- Docker Desktop with Docker Compose.
- Python 3.11 or newer.
- A virtual environment is recommended for local Python commands.

## 2. Start the application and monitoring stack

Run from the repository root:

```powershell
Set-Location D:\GitHub\Cloud-capstone
docker compose up -d --build
docker compose ps
```

Expected services:

- `capstone-coordinator`
- `capstone-shard-leader`
- `capstone-shard-follower-1`
- `capstone-shard-follower-2`
- `capstone-prometheus`
- `capstone-grafana`

Check Coordinator health:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Check metrics:

```powershell
Invoke-WebRequest http://localhost:8000/metrics
```

## 3. Verify monitoring

Open:

- Prometheus targets: `http://localhost:9090/targets`
- Prometheus alerts: `http://localhost:9090/alerts`
- Grafana: `http://localhost:3000`

The local Grafana credentials configured in Compose are `admin` / `admin`.
Use them only for the local demonstration.

Verify that Coordinator and all three Shard targets are reported as UP.
Open the provisioned `Cloud Capstone Overview` dashboard.

## 4. Verify alert rule definitions

Run:

```powershell
docker compose exec prometheus promtool test rules /etc/prometheus/alert-tests.yml
```

The rule tests cover NodeUnavailable, HighP99Latency, and HighReplicationLag.

## 5. Start the MCP server

The MCP server runs separately from Docker Compose.

In a second PowerShell window:

```powershell
Set-Location D:\GitHub\Cloud-capstone\application

$env:MCP_AUTH_TOKEN = "local-demo-token"
$env:MCP_CREDENTIALS_JSON = '{"local-demo-token":["read","write"]}'
$env:COORDINATOR_BASE_URL = "http://localhost:8000"

python -m app.mcp.server
```

Configure an MCP-compatible client to launch this command in the
`application` directory with the same environment variables.

This example intentionally does not grant the `delete` permission.

## 6. Run automated tests

```powershell
Set-Location D:\GitHub\Cloud-capstone\application

python -m pytest tests/ -q
python -m ruff check app/ tests/
python -m ruff format --check app/ tests/
```

## 7. Stop the stack

From the repository root:

```powershell
docker compose down
```

This stops containers but preserves named volumes.

To remove persistent local data as well, use `docker compose down -v`.
This deletes the local Compose volumes and their stored data; do not run it
when you need to preserve test data.

## 8. Scope and limitations

This runbook describes local verification only. It does not describe or
claim an AWS deployment.

M4 does not implement automatic Leader election, Follower promotion,
Alertmanager notifications, or a production credential management system.
