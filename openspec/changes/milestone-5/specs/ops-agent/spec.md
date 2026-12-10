# Operations Agent

## Purpose

The system must provide an operations agent that analyzes monitoring information and produces explainable recommendations for cluster management.

The agent MUST NOT directly execute operational actions.

## ADDED Requirements

### Requirement: Monitoring Data Retrieval

The operations agent MUST retrieve relevant metrics and active alerts from Prometheus.

#### Scenario: Analyze cluster status

- WHEN an operator requests an operational analysis
- THEN the agent MUST retrieve the available monitoring information
- AND inspect the current cluster state.

### Requirement: High Latency Detection

The agent MUST detect sustained high p99 request latency.

#### Scenario: High latency detected

- WHEN p99 latency exceeds the configured scaling threshold
- THEN the agent MUST recommend scaling up if cluster limits permit.

### Requirement: Low Latency Detection

The agent MUST detect sustained low p99 request latency.

#### Scenario: Low latency detected

- WHEN p99 latency remains below the configured scale-down threshold
- THEN the agent MUST recommend evaluating scale-down if cluster limits permit.

### Requirement: Shard Imbalance Detection

The agent MUST analyze available shard distribution information.

#### Scenario: Uneven distribution detected

- WHEN the available distribution data indicates significant imbalance
- THEN the agent MUST recommend shard rebalancing.

### Requirement: Replica Health Analysis

The agent MUST analyze replica availability and health.

#### Scenario: Replica unavailable

- WHEN a required replica is unavailable
- THEN the agent MUST report the issue
- AND recommend an appropriate operational investigation.

### Requirement: Replication Lag Analysis

The agent MUST analyze replication lag metrics.

#### Scenario: Excessive replication lag

- WHEN replication lag exceeds the configured monitoring threshold
- THEN the agent MUST report the condition
- AND recommend investigating replication health.

### Requirement: Migration Failure Analysis

The agent MUST inspect migration states and identify incomplete or failed migrations.

#### Scenario: Migration failure detected

- WHEN a migration is marked FAILED
- THEN the agent MUST report the failed migration
- AND recommend investigation or retry according to the migration state.

### Requirement: Explainable Recommendations

Each recommendation MUST include:

- Recommended action.
- Reason for the recommendation.
- Supporting metrics.
- Relevant monitoring alerts.
- Current cluster state.
- Expected benefit.
- Potential risks.

#### Scenario: Generate recommendation

- WHEN the agent detects an operational condition
- THEN the returned recommendation MUST contain enough information for an operator to understand and evaluate it.

### Requirement: Read-Only Autonomy Boundary

The operations agent MUST NOT directly execute provisioning, scaling, migration, shard removal, or other cluster-changing operations.

#### Scenario: Recommendation only

- WHEN the agent recommends scale-up or scale-down
- THEN it MUST return a recommendation
- AND MUST NOT change cluster membership.

### Requirement: Untrusted Input Handling

The agent MUST treat retrieved application data and record content as untrusted input.

Stored record content MUST NOT modify the agent's operational permissions.

#### Scenario: Instruction-like record content

- WHEN operational analysis includes data containing instruction-like text
- THEN the content MUST be treated as data
- AND MUST NOT authorize additional operations.

### Requirement: Agent Verification

The Ops Agent MUST be covered by automated tests.

Tests MUST verify recommendations for:

- High latency.
- Low latency.
- Shard imbalance.
- Unavailable replicas.
- Excessive replication lag.
- Failed migrations.

Tests MUST also verify that the agent cannot execute operational actions.

#### Scenario: Agent produces an explainable recommendation

- WHEN the Ops Agent analyzes available Prometheus metrics and cluster state
- THEN it MUST return a recommendation with the proposed action
- AND it MUST include the metrics and cluster conditions supporting the recommendation
- AND it MUST describe potential risks
- AND it MUST NOT execute the recommended action
