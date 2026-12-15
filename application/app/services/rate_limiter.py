
from dataclasses import dataclass

from redis.asyncio import Redis


TOKEN_BUCKET_SCRIPT = """
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])

local time = redis.call("TIME")
local now = tonumber(time[1]) + tonumber(time[2]) / 1000000

local bucket = redis.call("HMGET", KEYS[1], "tokens", "updated_at")

local tokens = tonumber(bucket[1])
local updated_at = tonumber(bucket[2])

if tokens == nil then
    tokens = capacity
    updated_at = now
end

local elapsed = math.max(0, now - updated_at)
tokens = math.min(capacity, tokens + elapsed * refill_rate)

local allowed = 0
local retry_after = 0

if tokens >= 1 then
    tokens = tokens - 1
    allowed = 1
else
    retry_after = (1 - tokens) / refill_rate
end

redis.call(
    "HSET",
    KEYS[1],
    "tokens",
    tokens,
    "updated_at",
    now
)

local ttl = math.ceil((capacity / refill_rate) * 2000)
redis.call("PEXPIRE", KEYS[1], ttl)

return {
    allowed,
    math.floor(tokens),
    retry_after
}
"""


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after: float


class TokenBucketRateLimiter:
    def __init__(
        self,
        redis: Redis,
        capacity: int,
        refill_rate: float,
    ) -> None:
        self.redis = redis
        self.capacity = capacity
        self.refill_rate = refill_rate

    async def consume(self, client_id: str) -> RateLimitResult:
        key = f"rate-limit:token-bucket:{client_id}"

        result = await self.redis.eval(
            TOKEN_BUCKET_SCRIPT,
            1,
            key,
            self.capacity,
            self.refill_rate,
        )

        return RateLimitResult(
            allowed=bool(int(result[0])),
            remaining=int(result[1]),
            retry_after=float(result[2]),
        )
