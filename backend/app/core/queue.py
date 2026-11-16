"""arq queue access for the API. Tests replace `enqueue`."""

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import get_config

_pool: ArqRedis | None = None


async def enqueue(function: str, *args) -> None:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(get_config().redis_url))
    await _pool.enqueue_job(function, *args)


async def close() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None
