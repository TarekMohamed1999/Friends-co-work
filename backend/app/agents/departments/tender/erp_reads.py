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


async def search_items(erp, text: str, limit: int = 10) -> list[dict]:
    """Candidate ERP Items for a name: code, item_name, item_group, stock_uom."""
    res = await erp.read_method(V1 + "list_item_options", search=text, limit=limit)
    return (res or {}).get("data") or []
