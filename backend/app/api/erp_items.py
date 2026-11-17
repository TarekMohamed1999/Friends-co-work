"""The ERP item picker for the breakdown editor (M-35, M-39): search existing ERP Items, or check that a typed code exists.

Read only, as the signed-in user (the ERP decides what they may see), rate limited. It returns codes, names, group and unit only."""

from fastapi import APIRouter, Depends, Query

from app.agents.departments.tender.erp_reads import PART_GROUPS, V1, fits_part, part_problem
from app.api.deps import current_session, current_user, err
from app.core.db import get_db
from app.erp import gateway as erp
from app.erp.errors import ErpError
from app.erp.policy import Caller
from app.models import User
from app.services import ratelimit, sessions

router = APIRouter(prefix="/api/v1/erp")
LIST_ITEMS = V1 + "list_item_options"
FIELDS = ("name", "item_name", "item_group", "stock_uom")


async def _gateway(db, s: sessions.Session):
    return erp.ErpGateway(s.sid, Caller.AGENT_TOOL, await erp.current_target(db), read_methods={LIST_ITEMS})


def _clean(r: dict) -> dict:
    return {k: r.get(k) for k in FIELDS}


@router.get("/items")
async def search_items(search: str = Query("", max_length=60), table: str | None = Query(None, pattern="^(material|labor|subcontract|equipment)_items$"), user: User = Depends(current_user), s: sessions.Session = Depends(current_session), db=Depends(get_db)):
    """Items whose code or name contains the text, for the picker."""
    if not search.strip():
        return []
    if not await ratelimit.hit(f"items:{user.id}", 120, 60):
        raise err(429, "TooManyRequests", "Too many searches. Wait a moment")
    try:
        args = {"search": search.strip(), "limit": 20, **({"item_groups": [PART_GROUPS[table]]} if table in PART_GROUPS else {})}
        res = await (await _gateway(db, s)).read_method(LIST_ITEMS, **args)
    except ErpError as e:
        raise err(502 if e.status >= 500 else e.status or 422, e.type, e.message) from None
    return [_clean(r) for r in (res or {}).get("data") or [] if fits_part(r, table)]  # only Items the ERP allows in that part


@router.get("/items/{code}")
async def item(code: str, table: str | None = Query(None, pattern="^(material|labor|subcontract|equipment)_items$"), user: User = Depends(current_user), s: sessions.Session = Depends(current_session), db=Depends(get_db)):
    """One existing ERP Item by its exact code; 404 when there is none (the code field accepts only existing items, M-39)."""
    if not await ratelimit.hit(f"items:{user.id}", 120, 60):
        raise err(429, "TooManyRequests", "Too many searches. Wait a moment")
    try:
        res = await (await _gateway(db, s)).read_method(LIST_ITEMS, search=code[:60], limit=20)
    except ErpError as e:
        raise err(502 if e.status >= 500 else e.status or 422, e.type, e.message) from None
    row = next((r for r in (res or {}).get("data") or [] if r.get("name") == code), None)
    if row is None:
        raise err(404, "NotFound", "No ERP item has this code")
    if table and (why := part_problem(row, table)):
        raise err(422, "WrongItemGroup", why)  # the ERP would refuse it on save
    return _clean(row)
