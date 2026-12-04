# Milestone 3 — Replication Verification

## Verification Method

SQLite databases were inspected after the YCSB benchmark.
Leader replication log offsets were compared with follower applied offsets.
Record counts were also compared within each replica group.

## Results

### shard-1

| Metric | Leader | Follower 1 | Follower 2 |
|---|---:|---:|---:|
| Last offset | 40 | 40 | 40 |
| Record states | 40 | 40 | 40 |

Leader replication log events: 40.

### shard-2

| Metric | Leader | Follower 1 | Follower 2 |
|---|---:|---:|---:|
| Last offset | 64 | 64 | 64 |
| Record states | 64 | 64 | 64 |

Leader replication log events: 64.

## Conclusion

Both follower replicas in each logical shard group reached
the latest offset recorded by their leader.

Record-state counts match across all three replicas in each group.
The post-benchmark replication offset verification passed.

This verification compares offsets and record counts;
it does not perform a field-by-field data comparison.
