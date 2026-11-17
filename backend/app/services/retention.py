"""The daily purge (doc 03 C15): payload columns and uploaded files after `retention.payload_days`, whole run
records after `retention.metadata_days`. Cost, status, verdicts and audit events outlive the payload so reports stay true."""

import logging
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LlmCall, Message, ProposedAction, Run, RunFile, RunMessage, RunOutput, RunPlanItem, RunPrivate, RunQuestion, ToolCall, UsageDaily
from app.services import audit
from app.services import settings as settings_svc

log = logging.getLogger("cw.retention")


async def _count(db: AsyncSession, stmt) -> int:
    return (await db.execute(stmt)).rowcount or 0


async def purge(db: AsyncSession, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    payload_days = int(await settings_svc.get(db, "retention.payload_days"))
    metadata_days = int(await settings_svc.get(db, "retention.metadata_days"))
    cut, meta_cut = now - timedelta(days=payload_days), now - timedelta(days=metadata_days)
    counts: dict[str, int] = {}

    old_runs = select(Run.id).where(Run.created_at < cut)
    counts["runs"] = await _count(db, update(Run).where(Run.created_at < cut, (Run.input_fields.is_not(None)) | (Run.output.is_not(None)) | (Run.state.is_not(None)))
                                  .values(input_fields=None, output=None, state=None, summary=""))
    counts["run_private"] = await _count(db, delete(RunPrivate).where(RunPrivate.run_id.in_(old_runs)))
    counts["llm_calls"] = await _count(db, update(LlmCall).where(LlmCall.run_id.in_(old_runs), (LlmCall.request_body.is_not(None)) | (LlmCall.response_body.is_not(None)))
                                       .values(request_body=None, response_body=None))
    counts["tool_calls"] = await _count(db, update(ToolCall).where(ToolCall.run_id.in_(old_runs), (ToolCall.args.is_not(None)) | (ToolCall.result.is_not(None)))
                                        .values(args=None, result=None))
    counts["plan_items"] = await _count(db, update(RunPlanItem).where(RunPlanItem.run_id.in_(old_runs), RunPlanItem.title != "").values(title="", note=None))
    counts["proposals"] = await _count(db, update(ProposedAction).where(ProposedAction.run_id.in_(old_runs), ProposedAction.payload.is_not(None)).values(payload=None))
    counts["messages"] = await _count(db, update(Message).where(Message.run_id.in_(old_runs), Message.content.is_not(None)).values(content=None))

    counts["questions"] = await _count(db, update(RunQuestion).where(RunQuestion.run_id.in_(old_runs), RunQuestion.question != "")
                                       .values(question="", options=None, answer=None, answer_value=None))
    counts["run_messages"] = await _count(db, update(RunMessage).where(RunMessage.run_id.in_(old_runs), RunMessage.content.is_not(None)).values(content=None))
    counts["run_outputs"] = await _count(db, update(RunOutput).where(RunOutput.run_id.in_(old_runs), RunOutput.output.is_not(None)).values(output=None))

    files = (await db.execute(select(RunFile).where(RunFile.run_id.in_(old_runs), RunFile.purged_at.is_(None)))).scalars().all()
    folders = set()
    for f in files:
        if f.storage_path:
            Path(f.storage_path).unlink(missing_ok=True)
            folders.add(Path(f.storage_path).parent)
        f.filename, f.storage_path, f.purged_at = None, None, now
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
    counts["files"] = len(files)

    # whole records past the metadata window
    gone = select(Run.id).where(Run.created_at < meta_cut)
    await db.execute(update(Run).where(Run.parent_run_id.in_(gone)).values(parent_run_id=None))
    await db.execute(update(Message).where(Message.run_id.in_(gone)).values(run_id=None))
    await db.execute(delete(ProposedAction).where(ProposedAction.run_id.in_(gone)))
    counts["runs_deleted"] = await _count(db, delete(Run).where(Run.created_at < meta_cut))
    counts["usage_rows_deleted"] = await _count(db, delete(UsageDaily).where(UsageDaily.day < meta_cut.date()))

    audit.record(db, "purge_completed", None, "system", None, after=counts)
    await db.commit()
    log.info("retention purge: %s", counts)
    return counts
