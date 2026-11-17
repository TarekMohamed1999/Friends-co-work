"""The BOQ lines an agent works on: from a finished T1 run of the same user, or pasted text."""

import uuid

from pydantic import BaseModel

from app.core import db as cwdb
from app.models import Run
from app.services.intake import IntakeError


class SourceLine(BaseModel):
    no: str
    text: str
    parent_text: str = ""
    uom: str | None = None
    qty: float | None = None  # from T1: the quantity, section and part travel with the line so "Add all to Tender" can build its call
    section: str = ""
    part: str = "main"

    @property
    def source(self) -> str:
        return (self.text + " " + self.parent_text).strip()


async def lines_from_run(user_id, run_id: str) -> list[SourceLine]:
    """The lines of a finished T1 run of the same user."""
    try:
        rid = uuid.UUID(run_id.strip())
    except ValueError:
        raise IntakeError("InvalidInput", "The BOQ run id is not valid") from None
    async with cwdb.session_maker()() as db:
        run = await db.get(Run, rid)
    if run is None or run.user_id != user_id or not run.output or "lines" not in run.output:
        raise IntakeError("InvalidInput", "That BOQ run was not found, or it has no lines")
    return [SourceLine(no=str(x["boq_item_no"]), text=x["description"], parent_text=x.get("parent_text") or "", uom=x.get("uom"),
                       qty=x.get("quantity"), section=x.get("section") or "", part=x.get("part") or "main")
            for x in run.output["lines"] if (x.get("description") or "").strip()]


def lines_from_text(text: str) -> list[SourceLine]:
    return [SourceLine(no=str(i), text=t.strip()) for i, t in enumerate((t for t in text.splitlines() if t.strip()), start=1)]
