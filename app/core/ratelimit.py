"""Fixed-window per-user rate limiter backed by Redis."""

import time

from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger(__name__)


async def enforce_rate_limit(key: str, limit: int | None = None, window_s: int = 60) -> None:
    limit = limit or get_settings().rate_limit_per_minute
    bucket = int(time.time() // window_s)
    redis_key = f"rl:{key}:{bucket}"
    try:
        redis = get_redis()
        count = await redis.incr(redis_key)
        if count == 1:
            await redis.expire(redis_key, window_s + 1)
    except Exception as exc:  # Redis down: fail open, but log it.
        log.warning("rate_limit_unavailable", error=str(exc))
        return
    if count > limit:
        retry_after = window_s - int(time.time() % window_s)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
