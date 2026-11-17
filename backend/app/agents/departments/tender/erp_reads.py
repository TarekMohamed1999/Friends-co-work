"""Allowlisted ERP reads shared by the Tender agents (doc 05 C26)."""

from app.erp.errors import ErpError

V1 = "contracting.contracting.api.external.v1."
TEMPLATE_PAGE = 100  # the ERP's largest page
MAX_TEMPLATE_PAGES = 30


async def read_templates(erp) -> list[dict]:
    """Every Work Item Template: name, template_name, description, uom, category (paged, up to 3,000). Raises ErpError."""
    rows: list[dict] = []
    for page in range(MAX_TEMPLATE_PAGES):
        res = await erp.read_method(V1 + "list_work_item_templates", limit=TEMPLATE_PAGE, start=page * TEMPLATE_PAGE)
        got = (res or {}).get("data") or []
        rows.extend(got)
        if len(got) < TEMPLATE_PAGE:
            break
    return rows


def is_session_error(e: ErpError) -> bool:
    return e.type in ("SessionExpired", "AuthenticationError")


TEMPLATE_DOCTYPE = "Work Item Template V2"
PARTS = ("material_items", "labor_items", "subcontract_items", "equipment_items")


async def read_template_breakdown(erp, name: str) -> list[dict]:
    """A template's breakdown as `[{table, item, qty_per_unit}]` (rates are not read: templates carry none that matters, M-29)."""
    doc = await erp.get_doc(TEMPLATE_DOCTYPE, name) or {}
    return [{"table": t, "item": r.get("item"), "qty_per_unit": float(r.get("qty_per_unit") or 0)} for t in PARTS for r in (doc.get(t) or []) if r.get("item")]


async def item_names(erp, codes: list[str]) -> dict[str, str]:
    """Item code -> item name for display (existing ERP Items only; an unknown code is simply absent)."""
    out: dict[str, str] = {}
    for i in range(0, len(codes), 50):
        rows = await erp.get_list("Item", fields=["name", "item_name"], filters=[["name", "in", codes[i:i + 50]]], limit=50)
        out.update({r["name"]: r.get("item_name") or r["name"] for r in rows})
    return out


# The ERP's own rule for a Work Item Template's breakdown lines (Work Item Template V2: the item queries in its form and the check on save):
# materials are stock items; the other three parts take only Items of one Item Group.
PART_GROUPS = {"labor_items": "Labor", "subcontract_items": "Subcontractors Items", "equipment_items": "Equipment"}
PART_RULE = {"material_items": "a stock item (a material)", "labor_items": "an Item in the 'Labor' Item Group",
             "subcontract_items": "an Item in the 'Subcontractors Items' Item Group", "equipment_items": "an Item in the 'Equipment' Item Group"}


def fits_part(row: dict, table: str | None) -> bool:
    """Whether an Item row from the ERP may be used in this part of a breakdown. An unknown part, or a row with no group or stock flag, is not judged here."""
    if table == "material_items":
        return bool(row.get("is_stock_item", True))
    if table in PART_GROUPS:
        return row.get("item_group") == PART_GROUPS[table]
    return True


def part_problem(row: dict, table: str) -> str | None:
    """Why this Item cannot be used in this part, in words for the engineer; None when it can."""
    if fits_part(row, table):
        return None
    name = row.get("item_name") or row.get("name")
    return f"{name} is in Item Group '{row.get('item_group')}'; this part needs {PART_RULE[table]}" if table in PART_GROUPS else f"{name} is not a stock item; materials must be stock items"


async def search_items(erp, text: str, limit: int = 10, table: str | None = None) -> list[dict]:
    """Candidate ERP Items for a name: code, item_name, item_group, stock_uom, is_stock_item. With `table` only Items the ERP allows in that part."""
    args = {"search": text, "limit": limit}
    if table in PART_GROUPS:
        args["item_groups"] = [PART_GROUPS[table]]
    res = await erp.read_method(V1 + "list_item_options", **args)
    return [r for r in (res or {}).get("data") or [] if fits_part(r, table)]
