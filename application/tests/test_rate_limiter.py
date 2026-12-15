
import asyncio
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
import app.api.dependencies.rate_limit as rate_limit_module
from app.core.config import settings
from app.main import app
from app.services.rate_limiter import TokenBucketRateLimiter


class FakeRedis:
    """In-memory Redis substitute for isolated rate-limit tests."""

    def __init__(self):
        self.buckets = {}
        self.eval_calls = 0

    async def ping(self):
        return True

    async def aclose(self):
        return None

    async def eval(self, script, number_of_keys, key, capacity, refill_rate):
        self.eval_calls += 1

        capacity = int(capacity)
        refill_rate = float(refill_rate)
        now = time.monotonic()

        tokens, updated_at = self.buckets.get(
            key,
            (float(capacity), now),
        )

        elapsed = max(0.0, now - updated_at)
        tokens = min(capacity, tokens + elapsed * refill_rate)

        allowed = tokens >= 1

        if allowed:
            tokens -= 1
            retry_after = 0.0
        else:
            retry_after = (1 - tokens) / refill_rate

        self.buckets[key] = (tokens, now)

        return [
            int(allowed),
            int(tokens),
            retry_after,
        ]


def test_token_bucket_allows_requests_until_capacity_is_exhausted():
    async def run_test():
        redis = FakeRedis()
        limiter = TokenBucketRateLimiter(
            redis=redis,
            capacity=2,
            refill_rate=0.01,
        )

        first = await limiter.consume("client-1")
        second = await limiter.consume("client-1")
        third = await limiter.consume("client-1")

        assert first.allowed is True
        assert first.remaining == 1
        assert second.allowed is True
        assert second.remaining == 0
        assert third.allowed is False
        assert third.remaining == 0
        assert third.retry_after > 0

    asyncio.run(run_test())


def test_limiter_instances_share_the_same_redis_bucket():
    async def run_test():
        redis = FakeRedis()

        first_limiter = TokenBucketRateLimiter(
            redis=redis,
            capacity=2,
            refill_rate=0.01,
        )
        second_limiter = TokenBucketRateLimiter(
            redis=redis,
            capacity=2,
            refill_rate=0.01,
        )

        first = await first_limiter.consume("shared-client")
        second = await second_limiter.consume("shared-client")
        third = await first_limiter.consume("shared-client")

        assert first.allowed is True
        assert second.allowed is True
        assert third.allowed is False
        assert redis.eval_calls == 3

    asyncio.run(run_test())


@pytest.fixture
def rate_limited_client(monkeypatch):
    redis = FakeRedis()

    test_settings = replace(
        settings,
        rate_limit_enabled=True,
        rate_limit_capacity=2,
        rate_limit_refill_rate=0.01,
    )

    monkeypatch.setattr(main_module, "settings", test_settings)
    monkeypatch.setattr(rate_limit_module, "settings", test_settings)

    monkeypatch.setattr(
        main_module.Redis,
        "from_url",
        lambda *args, **kwargs: redis,
    )

    with TestClient(app) as client:
        yield client, redis


def test_public_api_returns_429_and_rate_limit_headers(
    rate_limited_client,
):
    client, redis = rate_limited_client

    first = client.get("/v1/tables/Unknown")
    second = client.get("/v1/tables/Unknown")
    third = client.get("/v1/tables/Unknown")

    assert first.status_code == 404
    assert first.headers["X-RateLimit-Limit"] == "2"
    assert first.headers["X-RateLimit-Remaining"] == "1"

    assert second.status_code == 404
    assert second.headers["X-RateLimit-Limit"] == "2"
    assert second.headers["X-RateLimit-Remaining"] == "0"

    assert third.status_code == 429
    assert third.headers["Retry-After"]
    assert int(third.headers["Retry-After"]) >= 1
    assert third.headers["X-RateLimit-Limit"] == "2"
    assert third.headers["X-RateLimit-Remaining"] == "0"

    assert redis.eval_calls == 3


def test_internal_shard_routes_are_not_rate_limited(
    rate_limited_client,
):
    client, redis = rate_limited_client

    response = client.get(
        "/v1/internal/shards/unknown-shard/replicas"
    )

    assert response.status_code == 404
    assert "X-RateLimit-Limit" not in response.headers
    assert "X-RateLimit-Remaining" not in response.headers
    assert "Retry-After" not in response.headers
    assert redis.eval_calls == 0
