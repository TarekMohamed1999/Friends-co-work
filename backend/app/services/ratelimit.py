"""Fixed-window counters in Redis, shared by every API instance."""

from app.core.redis import redis


async def hit(key: str, limit: int, window_seconds: int) -> bool:
    """Count one attempt. Returns False when `key` is over its limit."""
    r = redis()
    k = f"rl:{key}"
    n = await r.incr(k)
    if n == 1:
        await r.expire(k, window_seconds)
    return n <= limit
