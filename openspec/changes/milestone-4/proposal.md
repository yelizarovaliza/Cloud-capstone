# Milestone 4: Monitoring, Failure Handling, Conflict Resolution, and MCP

## Why

Milestone 3 introduced a replicated key-value store with one Leader and two Followers per logical shard group. Followers asynchronously synchronize their state using an ordered replication log.

The current system does not provide sufficient operational visibility, explicit conflict resolution for record versions, or an interface for AI agents.

Milestone 4 addresses these limitations by introducing observability, failure detection and recovery verification, Last-Write-Wins conflict resolution, and an MCP server.

## What Changes

- Add application metrics for the Coordinator and Shards, including request latency percentiles, throughput, and error rate.
- Add structured logs with trace IDs to correlate requests across the Coordinator and Shards.
- Provide monitoring dashboards for cluster health, replication lag, and shard distribution.
- Configure alerts for unavailable nodes, high p99 latency, and excessive replication lag.
- Introduce record versioning using timestamps and deterministic tie-breaking.
- Implement Last-Write-Wins (LWW) conflict resolution, including deletion tombstones.
- Preserve the existing replication log offsets as the mechanism for ordering replication events.
- Expose EXISTS, CREATE, READ, and DELETE operations through an MCP server.
- Define MCP authorization rules and restrict the actions available to an AI agent.
- Verify the MCP interface using an MCP-compatible client.

## Scope

### In Scope

- Coordinator and Shard observability.
- Structured request tracing.
- Monitoring dashboard and alert rules.
- Record versioning and LWW conflict resolution.
- Correct handling of concurrent or competing record versions.
- MCP server and the four required tools.
- MCP input validation, error handling, and authorization.
- Failure detection and verification of Follower recovery.
- Tests, documentation, and a reproducible local demonstration.

### Out of Scope

- Automatic Leader election.
- Multi-Leader replication.
- Replacing the existing replication log or its offset mechanism.
- Introducing a new distributed message broker.
- Automatic incident ticket creation.
- Automated cloud backups and retention cleanup.
- Alternative conflict resolution strategies.
- Autonomous destructive actions by AI agents.

Operational automation is optional in the assignment and is not part of the required implementation scope.

## Expected Outcome

The system will expose operational metrics and correlated logs, detect important failure conditions, resolve record versions deterministically using LWW, and provide a controlled MCP interface for AI agents.

The implementation must preserve the existing M2 and M3 behavior unless an explicitly approved M4 requirement changes it.
