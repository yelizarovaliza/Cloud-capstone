
import hashlib
import json
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from redis import Redis
from redis.exceptions import RedisError

from app.observability.metrics import (
    CACHE_ERRORS,
    CACHE_HITS,
    CACHE_MISSES,
    CACHE_OPERATIONS,
)
from app.schemas.record_response import Record


@dataclass
class CacheStats:
    """In-process cache statistics."""

    hits: int = 0
    misses: int = 0
    errors: int = 0
    writes: int = 0
    invalidations: int = 0
    read_time_ms: float = 0.0


class RecordCache:
    """Redis cache for Coordinator record reads."""

    def __init__(
        self,
        redis: Redis,
        ttl_seconds: int = 60,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Cache TTL must be a positive integer.")

        self.redis = redis
        self.ttl_seconds = ttl_seconds
        self.stats = CacheStats()

    @staticmethod
    def _key(table_name: str, partition_key: str) -> str:
        identity = json.dumps(
            [table_name, partition_key],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return f"record-cache:{digest}"

    def get(
        self,
        table_name: str,
        partition_key: str,
    ) -> Record | None:
        started_at = perf_counter()

        try:
            cached_value = self.redis.get(
                self._key(table_name, partition_key)
            )

            if cached_value is None:
                self.stats.misses += 1
                CACHE_MISSES.inc()
                return None

            record = Record.model_validate_json(cached_value)
            self.stats.hits += 1
            CACHE_HITS.inc()
            return record

        except (RedisError, ValueError, TypeError):
            self.stats.errors += 1
            CACHE_ERRORS.inc()
            return None

        finally:
            self.stats.read_time_ms += (
                perf_counter() - started_at
            ) * 1000

    def set(self, record: Record) -> None:
        try:
            self.redis.set(
                self._key(
                    record.table_name,
                    record.partition_key,
                ),
                record.model_dump_json(by_alias=True),
                ex=self.ttl_seconds,
            )
            self.stats.writes += 1
            CACHE_OPERATIONS.labels(operation="write").inc()

        except RedisError:
            self.stats.errors += 1
            CACHE_ERRORS.inc()

    def invalidate(
        self,
        table_name: str,
        partition_key: str,
    ) -> None:
        try:
            self.redis.delete(
                self._key(table_name, partition_key)
            )
            self.stats.invalidations += 1
            CACHE_OPERATIONS.labels(operation="invalidation").inc()

        except RedisError:
            self.stats.errors += 1
            CACHE_ERRORS.inc()

    def get_stats(self) -> dict[str, Any]:
        total_reads = self.stats.hits + self.stats.misses
        hit_rate = (
            self.stats.hits / total_reads
            if total_reads
            else 0.0
        )

        return {
            "hits": self.stats.hits,
            "misses": self.stats.misses,
            "errors": self.stats.errors,
            "writes": self.stats.writes,
            "invalidations": self.stats.invalidations,
            "hitRate": round(hit_rate, 4),
            "averageReadTimeMs": round(
                self.stats.read_time_ms / total_reads,
                3,
            ) if total_reads else 0.0,
        }
