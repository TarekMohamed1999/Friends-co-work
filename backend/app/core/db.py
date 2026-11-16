from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_config

_engine = None
_maker = None


def engine():
    global _engine, _maker
    if _engine is None:
        _engine = create_async_engine(get_config().database_url, pool_size=5, max_overflow=5, pool_pre_ping=True)
        _maker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def session_maker() -> async_sessionmaker[AsyncSession]:
    engine()
    return _maker


async def get_db() -> AsyncIterator[AsyncSession]:
    async with session_maker()() as s:
        yield s


async def dispose() -> None:
    global _engine, _maker
    if _engine is not None:
        await _engine.dispose()
        _engine = _maker = None
