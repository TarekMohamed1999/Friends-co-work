"""Breakdown item name -> an existing ERP Item (ported idea from contracting-hub `intake/item_map.py`).

An item with no identical match is never guessed and never created (M-38): the line gets `item: None` and the Push stays blocked until the engineer
picks one of the nearest existing items, or enters an existing code, on the screen (M-39). Only a code or an identical name is taken automatically."""

import difflib
import re

from app.agents.departments.tender.erp_reads import search_items
from app.agents.departments.tender.text import normalise_text

CLOSE = 0.86  # a name this similar counts as the item; below it, no item found


class ItemMatch:
    def __init__(self, code: str | None, name: str | None, how: str, score: float = 0.0, options: list[dict] | None = None):
        self.code, self.name, self.how, self.score = code, name, how, score  # how: code | exact | close | none
        self.options = options or []  # the nearest existing items, offered to the engineer when nothing matched (never chosen for them)


def _words(text: str) -> set[str]:
    return {w for w in normalise_text(text).split() if len(w) >= 3}


def _contains(wanted: str, name: str) -> bool:
    """Every word of the wanted name is a word of the item name ("مياه" in "Water - مياه"): a close match to check, not an exact one."""
    w = _words(wanted)
    return bool(w) and w <= _words(name)


def closeness(wanted: str, name: str) -> float:
    """How close an ERP item name is to the wanted name, 0..1: the text ratio, and at least 0.9 when every word of the wanted name is in the item name."""
    ratio = difflib.SequenceMatcher(None, normalise_text(wanted), normalise_text(name)).ratio()
    return max(ratio, 0.9) if _contains(wanted, name) else ratio


def pick(wanted: str, rows: list[dict]) -> ItemMatch:
    """The best row for `wanted` among rows from `list_item_options`."""
    w = normalise_text(wanted)
    if not w or not rows:
        return ItemMatch(None, None, "none")
    for r in rows:
        if normalise_text(r.get("name")) == w:
            return ItemMatch(r["name"], r.get("item_name"), "code", 1.0)
    def score_of(r: dict) -> float:
        return closeness(wanted, r.get("item_name") or "")

    ranked = sorted(rows, key=score_of, reverse=True)
    best, score = ranked[0], score_of(ranked[0])
    if score >= 0.999:
        return ItemMatch(best["name"], best.get("item_name"), "exact", score)
    # A close name is not the item: "Water" is a word of "Chemical Water Treatment Kit". Only an identical name is taken for the engineer; a close
    # one is offered first among the options, to be clicked (M-38: no match means no item).
    return ItemMatch(None, None, "none", score, [{"item": r["name"], "item_label": r.get("item_name") or r["name"]} for r in ranked[:3]])


async def map_item(erp, wanted: str, cache: dict, table: str | None = None) -> ItemMatch:
    """Look the name up in the ERP (one search per distinct name and part, cached for the run). With `table` only Items the ERP allows in that part count."""
    key = f"{table or ''}|{normalise_text(wanted)}"
    if key not in cache:
        rows = await search_items(erp, wanted.strip()[:60], table=table)
        if not rows:  # "Cement - أسمنت": the ERP searches the text as one piece, so try its parts, then its longest words
            parts = [p.strip() for p in re.split(r"\s[-/–]\s|/|،|,|\(|\)", wanted) if len(p.strip()) >= 3]
            words = sorted({w for p in parts for w in p.split() if len(w) >= 3}, key=len, reverse=True)
            seen: dict[str, dict] = {}
            for q in (parts + words)[:4]:
                for r in await search_items(erp, q[:60], limit=8, table=table):
                    seen.setdefault(r["name"], r)
            rows = list(seen.values())
        m = pick(wanted, rows)
        cache[key] = {"code": m.code, "name": m.name, "how": m.how, "score": m.score, "options": m.options}
    c = cache[key]
    return ItemMatch(c["code"], c["name"], c["how"], c["score"], c.get("options"))
