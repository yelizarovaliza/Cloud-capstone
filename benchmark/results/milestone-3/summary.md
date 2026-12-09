# Milestone 3 — YCSB Benchmark Results

## Configuration

- YCSB: 0.17.0
- Workload: workloadM3.properties
- Record count: 100
- Operation count: 100
- Threads: 1
- Read proportion: 95%
- Insert proportion: 5%
- Replication factor: 3
- Write quorum: 1
- Read quorum: 3
- Physical replicas: 6
- Logical shard groups: 2

## Load Phase

- Runtime: 35180 ms
- Throughput: 2.842524 ops/sec
- INSERT operations: 100
- Average latency: 349285.12 us
- Min latency: 172672 us
- Max latency: 498431 us
- p95: 430847 us
- p99: 482559 us
- Successful INSERT: 100

## Transaction Phase

- Runtime: 57361 ms
- Throughput: 1.743345 ops/sec

### READ

- Operations: 96
- Average latency: 576209.33 us
- Min latency: 407296 us
- Max latency: 833535 us
- p95: 721407 us
- p99: 791551 us
- Successful READ: 96

### INSERT

- Operations: 4
- Average latency: 446400 us
- Min latency: 430336 us
- Max latency: 483839 us
- p95: 483839 us
- p99: 483839 us
- Successful INSERT: 4

## Notes

- All benchmark operations completed successfully.
- No operation errors were reported.
- Results represent one benchmark run per phase.
