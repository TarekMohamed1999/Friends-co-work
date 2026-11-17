"""Breakdown item name -> an existing ERP Item (ported idea from contracting-hub `intake/item_map.py`).

An item with no match, or no close one, is never invented and never created (M-38): the line gets `item: None` and the Push stays blocked until
the engineer enters an existing code on the screen (M-39). Matching is by code, then exact name, then a close name; a close (not exact) match
is shown as a hint to check."""

import difflib

from app.agents.departments.tender.erp_reads import search_items
from app.agents.departments.tender.text import normalise_text

CLOSE = 0.86  # a name this similar counts as the item; below it, no item found


class ItemMatch:
    def __init__(self, code: str | None, name: str | None, how: str, score: float = 0.0):
        self.code, self.name, self.how, self.score = code, name, how, score  # how: code | exact | close | none


def pick(wanted: str, rows: list[dict]) -> ItemMatch:
    """The best row for `wanted` among rows from `list_item_options`."""
    w = normalise_text(wanted)
    if not w or not rows:
        return ItemMatch(None, None, "none")
    for r in rows:
        if normalise_text(r.get("name")) == w:
            return ItemMatch(r["name"], r.get("item_name"), "code", 1.0)
    best = max(rows, key=lambda r: difflib.SequenceMatcher(None, w, normalise_text(r.get("item_name"))).ratio())
    score = difflib.SequenceMatcher(None, w, normalise_text(best.get("item_name"))).ratio()
    if score >= 0.999:
        return ItemMatch(best["name"], best.get("item_name"), "exact", score)
    if score >= CLOSE:
        return ItemMatch(best["name"], best.get("item_name"), "close", score)
    return ItemMatch(None, None, "none", score)


async def map_item(erp, wanted: str, cache: dict) -> ItemMatch:
    """Look the name up in the ERP (one search per distinct name, cached for the run)."""
    key = normalise_text(wanted)
    if key not in cache:
        rows = await search_items(erp, wanted.strip()[:60])
        m = pick(wanted, rows)
        cache[key] = {"code": m.code, "name": m.name, "how": m.how, "score": m.score}
    c = cache[key]
    return ItemMatch(c["code"], c["name"], c["how"], c["score"])
