# ADV-2: Redis Record Cache

## Overview

ADV-2 implements a Redis-based read cache in the Coordinator to reduce
record retrieval latency and improve throughput.

## Architecture

- Cache location: Coordinator.
- Storage: Redis.
- Default TTL: 60 seconds.
- Cache key: SHA-256 hash of table name and partition key.
- Serialization: Pydantic JSON.

## Cache behavior

1. On read, Coordinator checks Redis first.
2. On cache hit, the cached record is returned.
3. On cache miss, Coordinator reads from the Shard.
4. Successfully retrieved records are stored in Redis.
5. Create and delete operations invalidate the corresponding cache entry.

## Reliability

- Redis errors do not prevent record operations from continuing.
- Invalid cached records are treated as cache misses.
- Cache can be disabled through CACHE_ENABLED.
- TTL limits the lifetime of cached records.

## Monitoring

Prometheus metrics:

- record_cache_hits_total
- record_cache_misses_total
- record_cache_errors_total
- record_cache_operations_total

Cache statistics are also maintained in-process by RecordCache.get_stats().

## Benchmark

Workload: YCSB read-only, 10,000 operations.

| Metric               | Cache OFF | Cache ON |
| -------------------- | --------: | -------: |
| Throughput (ops/sec) |     25.36 |   138.41 |
| Average latency (ms) |     39.33 |     7.17 |
| P95 latency (ms)     |     70.66 |    28.32 |
| P99 latency (ms)     |     93.89 |    39.01 |
| Operations           |    10,000 |   10,000 |

Throughput increased approximately 5.46 times with caching enabled.

Average latency decreased by approximately 81.8%.

P95 latency decreased by approximately 59.9%.

P99 latency decreased by approximately 58.5%.

Note: These results represent one run per configuration.
Additional repetitions are recommended for more reliable comparison.

## Conclusion

The Redis cache significantly improved read-only benchmark performance.
The implementation also provides TTL expiration, write invalidation,
failure tolerance, and Prometheus monitoring.
