# ADR-016: Operations Agent Autonomy Boundaries

- **Status:** Proposed
- **Date:** 2026-12-11
- **Milestone:** 5

## Context

Milestone 4 introduced an MCP server with explicit authorization boundaries.

Milestone 5 requires an operations agent that analyzes system metrics and recommends operational actions.

The agent must operate within the existing security and authorization model.

Operational recommendations must be explainable and must not result in unauthorized cluster modifications.

## Decision Drivers

- Analyze Prometheus metrics and alerts.
- Provide useful operational recommendations.
- Explain the reasoning behind recommendations.
- Reuse existing monitoring infrastructure.
- Avoid unnecessary external AI API dependencies.
- Preserve explicit authorization boundaries.
- Prevent untrusted data from becoming operational instructions.
- Keep the implementation deterministic and testable.

## Decision

We will implement a deterministic, policy-based operations agent.

### Data Sources

The agent will use:

- Prometheus application metrics.
- Prometheus active alerts.
- Current logical shard group membership.
- Replica health information.
- Migration job state.

The agent will not access SQLite files directly.

### Recommendation Categories

The agent must support recommendations for:

- Scale-up.
- Scale-down evaluation.
- Shard rebalancing.
- Replica health investigation.
- Replication lag investigation.
- Failed migration investigation.

### Recommendation Output

Every recommendation must contain:

- Recommended action.
- Reason.
- Supporting metric values.
- Relevant alerts.
- Current cluster state.
- Expected benefit.
- Potential risks.

### Autonomy Boundary

The agent is read-only.

It may retrieve monitoring information, inspect cluster state, and generate recommendations.

It MUST NOT directly:

- Provision shard groups.
- Change hash ring membership.
- Start or stop physical replicas.
- Initiate migrations.
- Delete shard groups.
- Modify records.
- Perform destructive operations.

Operational changes remain under the control of the scaling controller or an explicitly authorized operator.

### Security

The agent must treat stored record content and other externally supplied text as untrusted data.

Instructions embedded in data must not change its permissions or operational capabilities.

The existing MCP authorization model remains in effect.

## Alternatives Considered

### Fully Autonomous Agent

Not selected because unrestricted infrastructure changes introduce unnecessary operational risk.

### Prompt-Only Safety Controls

Not selected because prompts do not provide an enforceable authorization boundary.

### External LLM-Based Decision Engine

Not selected for the required implementation because deterministic policies are easier to test, reproduce, and explain.

### Agent Without Monitoring Access

Not selected because monitoring analysis is the primary responsibility of the operations agent.

## Consequences

### Positive

- Recommendations are deterministic and explainable.
- Operational changes remain separately controlled.
- The agent can be tested without external AI services.
- Existing monitoring and authorization components are reused.
- Stored data cannot grant operational permissions.

### Negative

- The agent cannot autonomously resolve incidents.
- Recommendation quality depends on the configured policies and available metrics.
- Monitoring and cluster state must be retrieved consistently.

## Scope

This decision applies to the required local Milestone 5 implementation.

A human approval gate for optional autonomous execution may be considered separately, but unrestricted autonomous operations are explicitly excluded.
