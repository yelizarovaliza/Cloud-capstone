
from fastapi import HTTPException, Request, Response, status
from redis.exceptions import RedisError

from app.core.config import settings
from app.services.rate_limiter import TokenBucketRateLimiter


async def enforce_rate_limit(
    request: Request,
    response: Response,
) -> None:
    """Enforce a shared per-client token bucket quota."""

    if not settings.rate_limit_enabled:
        return

    redis_client = getattr(request.app.state, "redis", None)

    if redis_client is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rate limiting service is unavailable.",
        )

    client_host = (
        request.client.host
        if request.client is not None
        else "unknown"
    )

    limiter = TokenBucketRateLimiter(
        redis=redis_client,
        capacity=settings.rate_limit_capacity,
        refill_rate=settings.rate_limit_refill_rate,
    )

    try:
        result = await limiter.consume(client_host)
    except RedisError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Rate limiting service is unavailable.",
        ) from exc

    response.headers["X-RateLimit-Limit"] = str(
        settings.rate_limit_capacity
    )
    response.headers["X-RateLimit-Remaining"] = str(
        result.remaining
    )

    if not result.allowed:
        retry_after = max(1, int(result.retry_after + 0.999))

        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="API request quota exceeded.",
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(
                    settings.rate_limit_capacity
                ),
                "X-RateLimit-Remaining": "0",
            },
        )
