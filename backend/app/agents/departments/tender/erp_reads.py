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
