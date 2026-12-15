# Milestone 5 — YCSB Benchmark Results

**Run date:** 2026-12-11  
**Environment:** Local Docker Compose, Coordinator + one logical shard group (1 Leader, 2 Followers), Prometheus  
**Benchmark:** YCSB 0.17.0 with the existing `CloudCapstoneYcsbClient` binding  
**Purpose:** Evaluate read throughput and latency under gradual concurrency increase, sudden load spike, and sustained high load.

> These are measurements from one local run per scenario. They are useful for demonstrating behavior in this environment, but they are not statistically significant production-performance claims.

## 1. Executive summary

| Scenario            |  Operations | Threads | Throughput (ops/s) | Errors | p50 (ms) | p95 (ms) | p99 (ms) |
| ------------------- | ----------: | ------: | -----------------: | -----: | -------: | -------: | -------: |
| Gradual — 1 thread  |  1,000 READ |       1 |              42.16 |      0 |    22.93 |    29.70 |    35.90 |
| Gradual — 2 threads |  1,000 READ |       2 |              61.76 |      0 |    30.24 |    44.48 |    58.98 |
| Gradual — 4 threads |  1,000 READ |       4 |              65.33 |      0 |    57.15 |    85.06 |   101.76 |
| Gradual — 8 threads |  1,000 READ |       8 |              67.67 |      0 |   110.40 |   169.22 |   220.93 |
| Sudden spike        | 10,000 READ |      16 |              65.20 |      0 |   228.99 |   403.97 |   502.53 |
| Sustained high load | 30,000 READ |      32 |              57.03 |      0 |   506.88 | 1,025.02 | 1,377.28 |

All benchmark READ operations returned `OK`; no YCSB operation errors were recorded.
![alt text](image.png)

![alt text](image-1.png)

## 2. Test configuration

| Parameter                                | Value                                                     |
| ---------------------------------------- | --------------------------------------------------------- |
| YCSB version                             | 0.17.0                                                    |
| Database binding                         | `com.cloudcapstone.ycsb.CloudCapstoneYcsbClient`          |
| Coordinator URL                          | `http://localhost:8000`                                   |
| Table                                    | `ycsb`                                                    |
| Test mode                                | Read-only for gradual RUN, spike, and sustained scenarios |
| Logical shard groups during observed run | 1                                                         |
| Replicas per group                       | 3 (1 Leader + 2 Followers)                                |

The M5 read scenarios reused records already present in the `ycsb` table. A repeated LOAD was intentionally not used for these read tests because the stored keys already existed and duplicate inserts return HTTP 409.

## 3. Initial load used to prepare the dataset

A 1,000-record LOAD was completed before the read scenarios.

| Metric             |      Result |
| ------------------ | ----------: |
| INSERT operations  |       1,000 |
| Successful inserts |       1,000 |
| Errors             |           0 |
| Runtime            |   32,927 ms |
| Throughput         | 30.37 ops/s |
| Average latency    |    32.60 ms |
| p50                |    31.07 ms |
| p95                |    45.28 ms |
| p99                |    53.95 ms |

## 4. Gradual load increase

The read workload used 1,000 operations per run. Client concurrency was increased from 1 to 2, 4, and 8 threads.

| Threads | Runtime (ms) | Throughput (ops/s) | Average (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Errors |
| ------: | -----------: | -----------------: | -----------: | -------: | -------: | -------: | -----: |
|       1 |       23,717 |              42.16 |        23.42 |    22.93 |    29.70 |    35.90 |      0 |
|       2 |       16,191 |              61.76 |        31.78 |    30.24 |    44.48 |    58.98 |      0 |
|       4 |       15,308 |              65.33 |        59.98 |    57.15 |    85.06 |   101.76 |      0 |
|       8 |       14,778 |              67.67 |       114.82 |   110.40 |   169.22 |   220.93 |      0 |

**Observation:** Throughput increased from 42.16 to 67.67 ops/s, but gains became small after 2 threads. Tail latency continued to rise as concurrency increased. At 8 threads, p99 reached 220.93 ms.

## 5. Sudden load spike

A 10,000-operation read workload was executed with 16 threads.

| Metric           |                Result |
| ---------------- | --------------------: |
| Operations       |           10,000 READ |
| Threads          |                    16 |
| Runtime          | 153,380 ms (153.38 s) |
| Throughput       |           65.20 ops/s |
| Average latency  |             242.66 ms |
| Minimum latency  |              16.05 ms |
| Maximum latency  |             904.70 ms |
| p50              |             228.99 ms |
| p95              |             403.97 ms |
| p99              |             502.53 ms |
| Successful reads |                10,000 |
| Errors           |                     0 |

**Observation:** The system completed all reads successfully. The measured p99 remained below 1 second in the final YCSB summary.

## 6. Sustained high load

A 30,000-operation read workload was executed with 32 threads.

| Metric           |                Result |
| ---------------- | --------------------: |
| Operations       |           30,000 READ |
| Threads          |                    32 |
| Runtime          | 525,993 ms (525.99 s) |
| Throughput       |           57.03 ops/s |
| Average latency  |             555.38 ms |
| Minimum latency  |              37.95 ms |
| Maximum latency  |           2,488.32 ms |
| p50              |             506.88 ms |
| p95              |           1,025.02 ms |
| p99              |           1,377.28 ms |
| Successful reads |                30,000 |
| Errors           |                     0 |

**Observation:** All reads succeeded, but latency increased substantially under sustained concurrency. The final p99 was approximately 1.38 seconds, above the configured 1,000 ms scale-up threshold.

## 7. Prometheus and scaling observations

The following observations were collected from Prometheus after the sustained run.

### 7.1 Coordinator p99

Prometheus query:

```promql
histogram_quantile(
  0.99,
  sum by (le, service) (
    rate(http_request_duration_seconds_bucket{job="coordinator"}[5m])
  )
)
```

Across the queried interval (`2026-12-11 04:55–05:05 UTC`), the Coordinator p99 samples increased from approximately **82.7 ms** to **2,255.8 ms**. The rolling p99 exceeded the configured 1,000 ms scale-up threshold during the latter part of the interval.

### 7.2 Shard group topology

Prometheus range query for `active_shard_group_count{job="coordinator"}` showed the value remained **1** throughout the checked interval.

Lifecycle gauges showed:

| State        | Observed group count |
| ------------ | -------------------: |
| ACTIVE       |                    1 |
| PROVISIONING |                    0 |
| INITIALIZING |                    0 |
| REBALANCING  |                    0 |
| DRAINING     |                    0 |
| UNAVAILABLE  |                    0 |

`shard_migration_failures_total{job="coordinator"}` was **0**.

The Coordinator `/health` endpoint also reported:

- `committedShardGroups`: 1
- `readyShardGroups`: 1
- `replicaCount`: 3
- group lifecycle: `ACTIVE`
- group readiness: `true`

### 7.3 Autoscaling conclusion

**No scale-out was observed during the sustained test.** The active group count stayed at one even though Coordinator p99 exceeded the scale-up threshold.

Repository code review on branch `milestone-5` found that `application/app/main.py` starts the shard-readiness background worker, but does not create or schedule an `AutoscalingService` evaluator. The `evaluate_scale_up()` method exists and is covered by unit tests, but the application startup path does not invoke it periodically. This explains why the measured latency did not result in automatic provisioning in this run.

The current `evaluate_scale_down()` implementation evaluates eligibility and returns a boolean; the reviewed implementation does not itself call the evacuation workflow. Treat automatic scale-down execution as not demonstrated until that wiring is verified and tested.

## 8. Provisioning and migration duration

No provisioning or migration occurred during the benchmark interval:

| Operation                      | Result                          |
| ------------------------------ | ------------------------------- |
| Scale-up provisioning duration | N/A — no scale-up was triggered |
| Shard migration duration       | N/A — no migration was started  |
| Migration failures             | 0                               |

Do not report a duration of zero: the operations were not executed, so their duration was not measured.

## 9. Comparison with the M2 baseline

The available M2 baseline was a smaller YCSB run (100 records and 100 operations, one thread). M5 used a 1,000-record dataset and larger read workloads with up to 32 threads. The figures therefore provide context, not a controlled apples-to-apples performance comparison.

| Milestone / scenario |                    Operations | Threads | Throughput (ops/s) | Average latency (ms) | p95 (ms) | p99 (ms) |
| -------------------- | ----------------------------: | ------: | -----------------: | -------------------: | -------: | -------: |
| M2 LOAD baseline     |                    100 INSERT |       1 |               3.25 |                    — |        — |        — |
| M2 RUN baseline      | 100 mixed (94 READ, 6 INSERT) |       1 |               2.63 |          READ 379.41 |   456.45 |   462.34 |
| M5 gradual           |                    1,000 READ |       1 |              42.16 |                23.42 |    29.70 |    35.90 |
| M5 gradual           |                    1,000 READ |       8 |              67.67 |               114.82 |   169.22 |   220.93 |
| M5 sudden spike      |                   10,000 READ |      16 |              65.20 |               242.66 |   403.97 |   502.53 |
| M5 sustained         |                   30,000 READ |      32 |              57.03 |               555.38 | 1,025.02 | 1,377.28 |

**Interpretation:** The M5 read scenarios report substantially higher observed throughput and lower latency than the small M2 mixed-workload baseline. However, workload size, operation mix, concurrency, dataset size, and runtime environment differ, so this must not be presented as a measured M2-to-M5 speedup. The M5 results primarily characterize concurrency and latency behavior under the three M5 scenarios.

## 10. Overall findings

1. All three M5 read scenarios completed without YCSB operation errors.
2. Throughput increased with gradual concurrency but began to plateau around 65–68 ops/s.
3. Latency rose with concurrency; sustained high load produced p99 of 1,377.28 ms.
4. Prometheus independently showed Coordinator p99 above the 1,000 ms scale-up threshold.
5. The number of active shard groups remained one; no provisioning or migration was observed.
6. The benchmark therefore demonstrates workload behavior and monitoring, but **does not demonstrate successful automatic scale-out**.
7. The next implementation/verification item is to wire a periodic autoscaling evaluator into the Coordinator lifecycle, then rerun the sustained scenario and capture the resulting provisioning and migration evidence.

## 12. Limitations

- Each M5 scenario was executed once; no repeated-run averages or confidence intervals are available.
- Results are from a local Docker environment, not AWS deployment.
- The benchmark is read-heavy and does not evaluate write-heavy behavior under M5.
- The gradual scenario changes YCSB client thread count between runs; it is a concurrency ramp, not a time-continuous autoscaling ramp.
- Scale-out, provisioning duration, migration duration, and scale-down were not demonstrated by this benchmark run.
- The Prometheus p99 is a rolling five-minute estimate, while YCSB latency percentiles are computed over the complete client run. They are related but not identical measurements.
