import pytest
from redis.exceptions import RedisError

from app.schemas.record_response import Record
from app.services.cache_service import RecordCache
from app.services.record_service import RecordService


class FakeRedis:
    """Minimal synchronous Redis substitute for cache tests."""

    def __init__(self):
        self.values = {}
        self.expirations = {}
        self.fail = False

    def get(self, key):
        if self.fail:
            raise RedisError("Redis unavailable")
        return self.values.get(key)

    def set(self, key, value, ex=None):
        if self.fail:
            raise RedisError("Redis unavailable")
        self.values[key] = value
        self.expirations[key] = ex
        return True

    def delete(self, key):
        if self.fail:
            raise RedisError("Redis unavailable")
        return int(self.values.pop(key, None) is not None)


class FakeRecordBackend:
    def __init__(self):
        self.records = {}
        self.read_calls = 0

    def create(self, table_name, partition_key, value):
        record = Record(
            tableName=table_name,
            partitionKey=partition_key,
            value=value,
        )
        self.records[(table_name, partition_key)] = record
        return record

    def read(self, table_name, partition_key):
        self.read_calls += 1
        return self.records.get((table_name, partition_key))

    def exists(self, table_name, partition_key):
        return (table_name, partition_key) in self.records

    def delete(self, table_name, partition_key):
        return self.records.pop(
            (table_name, partition_key),
            None,
        ) is not None


def make_record(value=None):
    return Record(
        tableName="Users",
        partitionKey="user-1",
        value=value or {"email": "user@example.com"},
    )


def test_cache_returns_miss_when_key_does_not_exist():
    cache = RecordCache(FakeRedis())

    assert cache.get("Users", "user-1") is None
    assert cache.get_stats()["misses"] == 1


def test_cache_stores_and_returns_record():
    redis = FakeRedis()
    cache = RecordCache(redis)
    record = make_record()

    cache.set(record)

    cached = cache.get("Users", "user-1")

    assert cached == record
    assert cache.get_stats()["writes"] == 1
    assert cache.get_stats()["hits"] == 1


def test_cache_uses_configured_ttl():
    redis = FakeRedis()
    cache = RecordCache(redis, ttl_seconds=120)
    record = make_record()

    cache.set(record)

    key = cache._key("Users", "user-1")
    assert redis.expirations[key] == 120


def test_cache_invalidation_removes_record():
    redis = FakeRedis()
    cache = RecordCache(redis)
    cache.set(make_record())

    cache.invalidate("Users", "user-1")

    assert cache.get("Users", "user-1") is None
    assert cache.get_stats()["invalidations"] == 1


def test_cache_uses_distinct_keys_for_different_records():
    redis = FakeRedis()
    cache = RecordCache(redis)

    cache.set(make_record())
    cache.set(
        Record(
            tableName="Users",
            partitionKey="user-2",
            value={"email": "other@example.com"},
        )
    )

    assert cache.get("Users", "user-1").value["email"] == (
        "user@example.com"
    )
    assert cache.get("Users", "user-2").value["email"] == (
        "other@example.com"
    )


def test_cache_fails_open_when_redis_is_unavailable():
    redis = FakeRedis()
    cache = RecordCache(redis)
    redis.fail = True

    assert cache.get("Users", "user-1") is None
    assert cache.get_stats()["errors"] == 1


def test_record_service_reads_from_cache_after_first_read():
    backend = FakeRecordBackend()
    redis = FakeRedis()
    cache = RecordCache(redis)
    service = RecordService(backend, cache)

    backend.create(
        "Users",
        "user-1",
        {"email": "user@example.com"},
    )

    first = service.read("Users", "user-1")
    second = service.read("Users", "user-1")

    assert first == second
    assert backend.read_calls == 1
    assert cache.get_stats()["misses"] == 1
    assert cache.get_stats()["hits"] == 1


def test_record_service_invalidates_cache_after_create():
    backend = FakeRecordBackend()
    redis = FakeRedis()
    cache = RecordCache(redis)
    service = RecordService(backend, cache)

    backend.create(
        "Users",
        "user-1",
        {"email": "old@example.com"},
    )
    service.read("Users", "user-1")

    service.create(
        "Users",
        "user-1",
        {"email": "new@example.com"},
    )

    assert service.read("Users", "user-1").value == {
        "email": "new@example.com"
    }
    assert backend.read_calls == 2


def test_record_service_invalidates_cache_after_delete():
    backend = FakeRecordBackend()
    redis = FakeRedis()
    cache = RecordCache(redis)
    service = RecordService(backend, cache)

    service.create(
        "Users",
        "user-1",
        {"email": "user@example.com"},
    )
    service.read("Users", "user-1")

    assert service.delete("Users", "user-1") is True
    assert service.read("Users", "user-1") is None
    assert backend.read_calls == 2


def test_cache_rejects_non_positive_ttl():
    with pytest.raises(ValueError, match="TTL"):
        RecordCache(FakeRedis(), ttl_seconds=0)