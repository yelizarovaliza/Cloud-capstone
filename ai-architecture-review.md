# AI-Assisted Architecture Review — Milestone 4

## Scope

This review evaluates the M4 architecture and implementation boundaries:
observability, failure recovery, record versioning, and the MCP interface.

It records design recommendations and the disposition of each recommendation.
It does not claim an independent production security audit.

## Recommendation 1 — Keep MCP access behind the Coordinator API

**Recommendation:** The MCP server should call the Coordinator public API
rather than accessing SQLite databases or Shard internals.

**Decision:** Accepted and implemented.

**Rationale:** This preserves the existing service boundary and avoids
duplicating routing, replication, and record validation logic in the MCP
layer. The MCP Coordinator client uses the public record endpoints.

**Verification:** MCP Coordinator client tests validate the HTTP request
mapping and error handling. MCP tool tests exercise the tool layer through
an MCP client session.

## Recommendation 2 — Treat destructive operations and stored content
as separate security concerns

**Recommendation:** A destructive operation should require an explicit
permission and a separate confirmation argument. Data returned from storage
should never be treated as instructions that can change authorization.

**Decision:** Accepted and implemented.

**Rationale:** The DELETE tool requires the `delete` permission and
`confirm=true`. The read/write permission set does not imply delete access.
READ marks returned content as untrusted.

**Verification:** MCP tests verify permission denial for a read-only
credential, confirmation enforcement, and the untrusted-content marker.

## Recommendation 3 — Make monitoring thresholds measurable and testable

**Recommendation:** Monitoring thresholds should be expressed as explicit
Prometheus alert rules and covered by rule tests.

**Decision:** Accepted and implemented.

**Rationale:** Explicit rules make failure conditions reviewable and
repeatable. The configuration defines node unavailability after 15 seconds,
p99 latency above 1000 ms for 5 minutes, and replication lag above five
unapplied events for 2 minutes.

**Verification:** `monitoring/prometheus-alert-tests.yml` contains test
cases for all three alert rules.

## Deferred improvements

The following items are outside the M4 scope:

- External identity provider and multi-user authentication.
- Credential rotation and secret-management integration.
- Alertmanager notification delivery.
- Automatic Leader election and Follower promotion.
- MCP network transport and autonomous destructive workflows.

These items are not represented as implemented M4 capabilities.
