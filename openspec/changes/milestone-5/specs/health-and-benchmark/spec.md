# Health Checks and Benchmark

## Purpose

The system must expose sufficient health and version information for operational verification and provide reproducible performance evaluation of the M5 implementation.

## ADDED Requirements

### Requirement: Coordinator Health

The Coordinator MUST expose a health endpoint.

#### Scenario: Coordinator available

- WHEN the Coordinator process is running and able to respond
- THEN its health endpoint MUST return a successful response.

### Requirement: Shard Health

Each Shard MUST expose a health endpoint.

#### Scenario: Shard available

- WHEN a Shard process is running and able to respond
- THEN its health endpoint MUST return a successful response.

### Requirement: Logical Shard Group Readiness

The system MUST distinguish process health from logical shard group readiness.

#### Scenario: Incomplete replica group

- WHEN a logical shard group does not have all required healthy replicas
- THEN it MUST NOT be reported as fully ready.

### Requirement: Application Version

The Coordinator and Shards MUST expose application version information.

The version response MUST include application name, application version, and build identifier.

#### Scenario: Retrieve application version

- WHEN a client requests GET /version
- THEN the application MUST return its version information.

### Requirement: OpenAPI Documentation

The health and version endpoints MUST be documented in the OpenAPI contract.

#### Scenario: Inspect API contract

- WHEN an operator inspects the OpenAPI document
- THEN the health and version endpoints MUST be documented.

### Requirement: Gradual Load Increase Benchmark

The project MUST provide a reproducible YCSB scenario with gradually increasing workload intensity.

#### Scenario: Observe gradual scaling

- WHEN workload intensity increases
- THEN the benchmark MUST record latency, throughput, error rate, and scaling behavior.

### Requirement: Sudden Load Spike Benchmark

The project MUST provide a reproducible scenario that introduces a sudden increase in workload.

#### Scenario: Observe spike response

- WHEN a sudden load increase occurs
- THEN the benchmark MUST record the system response, including p99 latency and scaling behavior.

### Requirement: Sustained High Load Benchmark

The project MUST provide a reproducible sustained high-load scenario.

#### Scenario: Observe sustained operation

- WHEN the system processes sustained high workload
- THEN the benchmark MUST record performance and cluster stability.

### Requirement: Benchmark Metrics

The benchmark report MUST include throughput, p50, p95, and p99 latency.
The report MUST include the number of successful and failed operations.
The report MUST identify the workload configuration used.

Each benchmark scenario MUST record:

- Throughput.
- p50 latency.
- p95 latency.
- p99 latency.
- Error rate.
- Active logical shard group count.
- Scaling decisions and outcomes.
- Migration duration where applicable.

#### Scenario: Benchmark captures latency and throughput metrics

- WHEN a YCSB benchmark workload is executed
- THEN the benchmark report MUST include throughput, p50, p95, and p99 latency
- AND the report MUST include the number of successful and failed operations
- AND the report MUST identify the workload configuration used

### Requirement: M2 Baseline Comparison

The final benchmark report MUST compare M5 results with the existing M2 baseline.

#### Scenario: Review benchmark results

- WHEN the final report is reviewed
- THEN it MUST present the measured differences between M2 and M5
- AND explain the workload configuration and measurement limitations.

### Requirement: Reproducible Demonstration

The project MUST document how to start the local environment, run the benchmark scenarios, observe autoscaling, and inspect migration results.

#### Scenario: Repeat local demonstration

- WHEN an operator follows the documented procedure
- THEN the M5 demonstration MUST be reproducible in the supported local environment.
