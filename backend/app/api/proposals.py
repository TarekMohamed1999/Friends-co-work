from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_session, current_user, err
from app.core.db import get_db
from app.erp import gateway as erp
from app.models import Agent, ProposedAction, User
from app.services import learning, proposals, sessions

router = APIRouter(prefix="/api/v1")


class RejectBody(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


def _raise(e: proposals.ProposalError):
    return err(e.status, e.type, e.message)


@router.get("/proposals")
async def list_proposals(status: str | None = None, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    q = (select(ProposedAction, Agent.slug).join(Agent, Agent.id == ProposedAction.agent_id)
         .where(ProposedAction.user_id == user.id).order_by(ProposedAction.created_at.desc()).limit(100))
    if status:
        q = q.where(ProposedAction.status == status)
    base = (await erp.current_target(db)).base_url
    out = []
    for p, slug in (await db.execute(q)).all():
        link = proposals.erp_link(base, p.result_doctype, p.result_name) if p.result_name and p.result_doctype else None
        out.append(proposals.view(p, slug, link))
    return out


@router.post("/proposals/{proposal_id}/approve")
async def approve(proposal_id: str, user: User = Depends(current_user), s: sessions.Session = Depends(current_session),
                  db: AsyncSession = Depends(get_db)):
    try:
        p, link = await proposals.approve(db, user, s.sid, proposal_id)
    except proposals.ProposalError as e:
        raise _raise(e) from None
    if await learning.record_approvals(db, user.id, p.run_id, [p], "approve"):  # M-77 (write-only)
        await db.commit()
    return proposals.view(p, link=link)


class EditBody(BaseModel):
    fields: dict[str, str] = Field(min_length=1, max_length=10)


@router.patch("/proposals/{proposal_id}")
async def edit(proposal_id: str, body: EditBody, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    """Change the declared editable fields of a pending proposal before approving it (FR-AGT-08)."""
    try:
        p = await proposals.edit(db, user, proposal_id, body.fields)
    except proposals.ProposalError as e:
        raise _raise(e) from None
    return proposals.view(p)


@router.post("/proposals/{proposal_id}/reject")
async def reject(proposal_id: str, body: RejectBody, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    try:
        p = await proposals.reject(db, user, proposal_id, body.note)
    except proposals.ProposalError as e:
        raise _raise(e) from None
    if await learning.record_rejection(db, user.id, p, body.note):  # M-77 (write-only)
        await db.commit()
    return proposals.view(p)
