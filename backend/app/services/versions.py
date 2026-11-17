"""Output versions of a run (FR-AGT-12/13, doc 05 D19). Every output is a row in `run_outputs`; `runs.output` mirrors the latest.
An older version stays readable. When a newer one replaces it, the old version's open proposals are withdrawn (`superseded`)."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ProposedAction, Run, RunMessage, RunOutput


async def latest(db: AsyncSession, run_id) -> int:
    return (await db.execute(select(func.max(RunOutput.version)).where(RunOutput.run_id == run_id))).scalar_one() or 0


async def add(db: AsyncSession, run: Run, output: dict | None, reason: str) -> int:
    """Store `output` as the next version and make it the run's current output."""
    version = await latest(db, run.id) + 1
    if version > 1 and reason == "first":
        reason = "correction"
    db.add(RunOutput(run_id=run.id, version=version, output=output, reason=reason))
    run.output = output
    return version


async def supersede(db: AsyncSession, proposal_ids: list[uuid.UUID]) -> int:
    """Withdraw proposals of a replaced version; their payload is dropped, they can no longer be approved."""
    if not proposal_ids:
        return 0
    res = await db.execute(update(ProposedAction).where(ProposedAction.id.in_(proposal_ids), ProposedAction.status == "pending")
                           .values(status="superseded", payload=None, decided_at=datetime.now(timezone.utc)))
    return res.rowcount or 0


async def mark_message(db: AsyncSession, run_id, version: int) -> None:
    """The correction that led to `version` remembers it."""
    m = (await db.execute(select(RunMessage).where(RunMessage.run_id == run_id, RunMessage.kind == "correction", RunMessage.output_version.is_(None))
                          .order_by(RunMessage.created_at.desc()).limit(1))).scalar_one_or_none()
    if m is not None:
        m.output_version = version


async def listing(db: AsyncSession, run_id) -> list[dict]:
    rows = (await db.execute(select(RunOutput).where(RunOutput.run_id == run_id).order_by(RunOutput.version))).scalars().all()
    return [{"version": r.version, "reason": r.reason, "created_at": r.created_at.isoformat()} for r in rows]


async def get(db: AsyncSession, run_id, version: int) -> RunOutput | None:
    return (await db.execute(select(RunOutput).where(RunOutput.run_id == run_id, RunOutput.version == version))).scalar_one_or_none()


async def edit(db: AsyncSession, run: Run, output: dict) -> int:
    """The owner's own edit of the output: a new version; open proposals of the old one are withdrawn."""
    old = list((await db.execute(select(ProposedAction.id).where(ProposedAction.run_id == run.id, ProposedAction.status == "pending"))).scalars())
    version = await add(db, run, output, "edit")
    await supersede(db, old)
    return version
