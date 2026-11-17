"""Data that no user may see (M-57): the purchase and contract prices behind a pricing result. Stored per run under a key, read only by server code
(the recompute after a basis change), never by an API, an event or an export. Purged with the other payloads."""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RunPrivate


async def put(db: AsyncSession, run_id: uuid.UUID, key: str, data) -> None:
    await db.execute(delete(RunPrivate).where(RunPrivate.run_id == run_id, RunPrivate.key == key))
    db.add(RunPrivate(run_id=run_id, key=key, data=data))
    await db.flush()


async def get(db: AsyncSession, run_id: uuid.UUID, key: str):
    row = (await db.execute(select(RunPrivate).where(RunPrivate.run_id == run_id, RunPrivate.key == key))).scalar_one_or_none()
    return row.data if row is not None else None
