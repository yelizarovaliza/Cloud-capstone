# Milestone 4 Architecture

## 1. Scope

Milestone 4 adds observability, failure detection and recovery verification,
record versioning with Last-Write-Wins (LWW) conflict resolution, and an
MCP interface with permission-based authorization.

Milestone 4 is verified locally. This documentation does not claim that
the M4 monitoring stack or MCP server has been deployed to AWS.

## 2. Runtime architecture

The local Docker Compose environment contains:

- Coordinator: public HTTP API and request routing.
- Shard Leader: handles record writes and maintains the replication log.
- Shard Follower 1: asynchronously applies Leader replication events.
- Shard Follower 2: asynchronously applies Leader replication events.
- Prometheus: scrapes Coordinator and Shard metrics.
- Grafana: visualizes Prometheus metrics using a provisioned dashboard.

The three Shard processes belong to one logical shard group. The Coordinator
continues to communicate with Shards through the existing internal API.

Each Shard replica uses its own persistent Docker volume for SQLite data.

## 3. Request and replication flow

Client record requests are sent to the Coordinator public API.
The Coordinator routes requests to the logical shard group.

Writes are handled by the Leader. The Leader persists record state and
replication events. Followers asynchronously retrieve and apply replication
events, resuming from their persisted replication offsets after restart.

Replication offsets represent log progress. They are not record versions.

## 4. Observability architecture

Prometheus scrapes:

- Coordinator at `coordinator:8000/metrics`.
- Leader at `shard-leader:8000/metrics`.
- Follower 1 at `shard-follower-1:8000/metrics`.
- Follower 2 at `shard-follower-2:8000/metrics`.

The scrape and rule evaluation interval is five seconds.

Grafana uses the provisioned Prometheus datasource and the
`Cloud Capstone Overview` dashboard.

The dashboard displays request throughput, request errors, p95 and p99
latency, replication lag, replica counts by role, and Prometheus target health.

## 5. Failure detection and recovery

Prometheus detects unavailable scrape targets through the `up` metric.
The `NodeUnavailable` alert fires after a target remains unavailable for
15 seconds.

Followers resume synchronization using their persisted replication offsets
after temporary Leader unavailability.

M4 does not implement automatic Leader election or Follower promotion.
Writes still depend on the Leader being available. An unavailable shard or
insufficient read availability can result in a failed request.

See [Failure Detection and Recovery](../testing/failure-detection-and-recovery.md).

## 6. Record versioning

M4 adds a record version independent of the replication log offset.
Record versions are used to compare competing record states using LWW.

The comparison is deterministic: timestamp is compared first, followed by
writer identity as a tie-breaker. DELETE tombstones participate in the same
comparison and prevent older states from resurrecting deleted records.

Legacy records are migrated with deterministic version information.
Legacy replication events without an explicit record version remain
supported for compatibility.

See [Record Versioning and LWW](record-versioning-and-lww.md).

## 7. MCP integration

The MCP server is a separate STDIO process. It calls the Coordinator public
HTTP API and does not access SQLite files or Shard internals directly.

It exposes four tools:

- `EXISTS`
- `CREATE`
- `READ`
- `DELETE`

Authorization is enforced by the MCP server using local environment
configuration. Permissions are independent: `read`, `write`, and `delete`.
DELETE also requires explicit `confirm=true`.

Content returned by READ is marked as untrusted data.

See [MCP Server](../testing/mcp-server.md).

## 8. Local deployment boundary

Docker Compose starts the Coordinator, three Shard replicas, Prometheus,
and Grafana. The MCP STDIO server is started separately by an MCP-compatible
client or a local process.

No MCP network listener, external identity provider, automatic destructive
agent workflow, or AWS deployment is part of this milestone.
