# Milestone 2 vs Milestone 3 — Benchmark Comparison

## 1. Purpose

This document compares the YCSB benchmark results of Milestone 2 (baseline) and Milestone 3 (replicated architecture).

Both milestones used the same workload configuration based on YCSB Workload D:

- 100 initial records
- 100 transaction operations
- 1 client thread
- 95% read operations
- 5% insert operations
- Same coordinator URL and table configuration

The M3 implementation uses three replicas per logical shard group, asynchronous follower synchronization, and quorum reads.

## 2. Load Phase Comparison

| Metric                 |   Milestone 2 |   Milestone 3 |
| ---------------------- | ------------: | ------------: |
| Runtime                |     30,758 ms |     35,180 ms |
| Throughput             | 3.251 ops/sec | 2.843 ops/sec |
| INSERT operations      |           100 |           100 |
| Average INSERT latency |    304,968 µs |    349,285 µs |
| Minimum INSERT latency |    167,424 µs |    172,672 µs |
| Maximum INSERT latency |    626,687 µs |    498,431 µs |
| p95 INSERT latency     |    453,631 µs |    430,847 µs |
| p99 INSERT latency     |    485,631 µs |    482,559 µs |

## 3. Transaction Phase Comparison

| Metric                 |   Milestone 2 |   Milestone 3 |
| ---------------------- | ------------: | ------------: |
| Runtime                |     38,076 ms |     57,361 ms |
| Throughput             | 2.626 ops/sec | 1.743 ops/sec |
| READ operations        |            94 |            96 |
| Average READ latency   |    379,407 µs |    576,209 µs |
| Minimum READ latency   |    244,096 µs |    407,296 µs |
| Maximum READ latency   |    479,999 µs |    833,535 µs |
| p95 READ latency       |    456,447 µs |    721,407 µs |
| p99 READ latency       |    462,335 µs |    791,551 µs |
| INSERT operations      |             6 |             4 |
| Average INSERT latency |    363,861 µs |    446,400 µs |
| Minimum INSERT latency |    279,296 µs |    430,336 µs |
| Maximum INSERT latency |    436,223 µs |    483,839 µs |
| p95 INSERT latency     |    436,223 µs |    483,839 µs |
| p99 INSERT latency     |    436,223 µs |    483,839 µs |

## 4. Observations

- M2 achieved higher throughput in both benchmark phases.
- M3 showed higher average INSERT latency during the load phase.
- M3 transaction throughput was lower, while average READ latency was higher.
- These differences are consistent with the additional work introduced by replication and quorum-based reads, although this benchmark alone cannot isolate the cost of each architectural feature.
- The transaction operation distribution differed slightly between runs: M2 executed 94 reads and 6 inserts, while M3 executed 96 reads and 4 inserts.

## 5. Replication Verification

After the M3 benchmark, SQLite database inspection confirmed that both followers in each logical shard group had reached the latest replication offset recorded by their leader.

- `shard-1`: leader offset 40; both followers applied offset 40.
- `shard-2`: leader offset 64; both followers applied offset 64.
- Record-state counts matched across replicas within each group.

This verifies replication progress and matching record-state counts. It does not establish field-by-field equality of all records.

## 6. Limitations

- Each phase was executed once per milestone.
- The benchmark was conducted in a local development environment.
- The transaction operation distribution was randomized and therefore not identical between runs.
- The results are indicative measurements, not statistically significant performance conclusions.
- The benchmark does not represent production AWS performance.

## 7. Conclusion

The M2 baseline achieved better measured throughput and lower average transaction read latency than M3 in these runs.

M3 introduces replication and quorum-read behavior, which adds coordination and network overhead. The benchmark demonstrates this performance trade-off in the tested local environment.

The M3 replication verification also confirms that follower replicas reached their leaders' latest recorded offsets after the benchmark.

Further repeated benchmark runs with controlled operation distributions would be needed for a statistically reliable comparison.
