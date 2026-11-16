"""`cw` command line: seed, create-admin, rotate-key (later)."""

import asyncio
import sys

from sqlalchemy import select

from app.core.db import dispose, session_maker
from app.models import User
from app.services import audit, seed


async def _seed():
    async with session_maker()() as db:
        print("seeded:", await seed.run(db))


async def _create_admin(erp_user: str):
    async with session_maker()() as db:
        user = (await db.execute(select(User).where(User.erp_user == erp_user))).scalar_one_or_none()
        if user is None:
            user = User(erp_user=erp_user, full_name=erp_user)
            db.add(user)
        user.is_admin, user.is_active = True, True
        await db.flush()
        audit.record(db, "user_changed", object_type="user", object_id=user.id, after={"is_admin": True, "via": "cli"})
        await db.commit()
        print(f"{erp_user} is now an admin")


async def _run(coro):
    try:
        await coro
    finally:
        await dispose()


def main(argv=None):
    argv = argv or sys.argv[1:]
    cmd = argv[0] if argv else ""
    if cmd == "seed":
        asyncio.run(_run(_seed()))
    elif cmd == "create-admin" and len(argv) == 2:
        asyncio.run(_run(_create_admin(argv[1])))
    else:
        print("usage: python -m app.cli seed | create-admin <erp user>")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
