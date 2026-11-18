"""The consistency reviewer: an internal agent that checks the breakdown agent's output across similar BOQ items (spec docs/agents/tender-breakdown-consistency.md, M-69).

Similar items (same work, another grade or size) should come out with near-similar breakdowns. The reviewer groups the proposed items of a run by similarity (code), asks the
model once per group what differs without a reason in the BOQ texts, and applies the fixes it proposes after checking them in code: a fix may only refer to lines that exist, copy
a sibling's line as it is (so no item is invented), and keep quantities within bounds. The item keeps its original breakdown (`breakdown_before`) and a list of every change with
its reason (`consistency`), so the engineer sees what was done and can undo it. It writes nothing to the ERP and never changes an item's style."""

import copy
import difflib
from typing import Literal

from pydantic import BaseModel

from app.agents.context import AgentContext
from app.agents.departments.tender import breakdown as bd
from app.agents.departments.tender.item_summariser import recheck
from app.agents.departments.tender.text import normalise_text
from app.core import db as cwdb
from app.services import audit

SIMILAR = 0.55  # two BOQ texts at least this alike are similar work
MAX_CLUSTER = 8
MAX_CLUSTERS = 25
MAX_CHANGES = 6  # per item
QTY_MIN, QTY_MAX = 0.2, 5.0  # a changed quantity stays within this factor of the old one


class Fix(BaseModel):
    action: Literal["add_from", "set_qty", "replace_with", "remove"]
    item: int  # the item to change: its number in the group
    line: int | None = None  # its line number, for set_qty, replace_with and remove
    from_item: int | None = None  # the sibling to copy from, for add_from and replace_with
    from_line: int | None = None
    qty: float | None = None
    basis: str = ""  # the new basis of a changed quantity, in the line's unit (prompt t2-8)
    reason: str


class Review(BaseModel):
    consistent: bool
    note: str = ""
    fixes: list[Fix] = []


# ---- grouping (code) --------------------------------------------------------------------------------------------------------------------------------

def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, normalise_text(a)[:400], normalise_text(b)[:400]).ratio()


def clusters(items: list[dict]) -> list[list[str]]:
    """Groups of similar proposed items. `items`: {no, text, style, uom}. Same style, compatible unit, text similarity >= SIMILAR; groups of 2 to MAX_CLUSTER, at most MAX_CLUSTERS."""
    parent = {x["no"]: x["no"] for x in items}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if a["style"] != b["style"] or (a["uom"] and b["uom"] and a["uom"] != b["uom"]):
                continue
            if similarity(a["text"], b["text"]) >= SIMILAR:
                parent[find(a["no"])] = find(b["no"])
    groups: dict[str, list[str]] = {}
    for x in items:
        groups.setdefault(find(x["no"]), []).append(x["no"])
    return [g[:MAX_CLUSTER] for g in groups.values() if len(g) >= 2][:MAX_CLUSTERS]


# ---- applying fixes (code) --------------------------------------------------------------------------------------------------------------------------

def _line(b: dict, n: int) -> dict | None:
    return b[n - 1] if 1 <= n <= len(b) else None


def _same(a: dict, b: dict) -> bool:
    return a["table"] == b["table"] and ((a.get("item") and a.get("item") == b.get("item")) or (a.get("item_label") or "").strip().lower() == (b.get("item_label") or "").strip().lower())


def apply_fixes(group: list[dict], review: Review) -> tuple[dict[str, dict], list[str]]:
    """Apply the verified fixes to copies of the group's items. Returns {item no: {"breakdown", "changes"}} for the items that changed, and notes for fixes that were refused."""
    work = {i: copy.deepcopy(x["breakdown"]) for i, x in enumerate(group, start=1)}
    changes: dict[int, list[dict]] = {}
    refused: list[str] = []
    nos = {i: x["boq_item_no"] for i, x in enumerate(group, start=1)}

    def refuse(f: Fix, why: str):
        refused.append(f"{f.action} on item {nos.get(f.item, f.item)}: {why}")

    for f in review.fixes:
        if f.item not in work:
            refuse(f, "no such item")
            continue
        if len(changes.get(f.item, [])) >= MAX_CHANGES:
            refuse(f, "too many changes for one item")
            continue
        target = work[f.item]
        reason = (f.reason or "").strip()[:200]
        note = {"action": f.action, "reason": reason}
        if f.action == "add_from" or f.action == "replace_with":
            if f.from_item not in work or f.from_item == f.item:
                refuse(f, "no such sibling")
                continue
            src = _line(group[f.from_item - 1]["breakdown"], f.from_line or 0)
            if src is None:
                refuse(f, "no such sibling line")
                continue
            new = copy.deepcopy(src)
            new["source"] = f"made consistent (from item {nos[f.from_item]})"
            if f.action == "add_from":
                if any(_same(new, t) for t in target):
                    refuse(f, "the item already has it")
                    continue
                target.append(new)
                note.update(table=new["table"], item_label=new.get("item_label"), to=new.get("qty_per_unit"))
            else:
                old = _line(target, f.line or 0)
                if old is None or old["table"] != new["table"]:
                    refuse(f, "no such line, or another part")
                    continue
                new["qty_per_unit"] = f.qty if f.qty and QTY_MIN * old["qty_per_unit"] <= f.qty <= QTY_MAX * old["qty_per_unit"] else old["qty_per_unit"]
                if new["qty_per_unit"] == f.qty and (f.basis or "").strip():
                    new["basis"] = f.basis.strip()[:200]
                note.update(table=new["table"], item_label=new.get("item_label"), **{"from": old.get("item_label"), "to": new.get("item_label")})
                target[(f.line or 1) - 1] = new
        elif f.action == "set_qty":
            old = _line(target, f.line or 0)
            if old is None or not f.qty or f.qty <= 0 or not (QTY_MIN * old["qty_per_unit"] <= f.qty <= QTY_MAX * old["qty_per_unit"]):
                refuse(f, "no such line, or the quantity is out of bounds")
                continue
            note.update(table=old["table"], item_label=old.get("item_label"), **{"from": old["qty_per_unit"], "to": f.qty})
            old["qty_per_unit"] = f.qty
            if (f.basis or "").strip():
                old["basis"] = f.basis.strip()[:200]
            old["source"] = old.get("source", "") if "made consistent" in old.get("source", "") else f"{old.get('source', '')} · quantity made consistent".strip(" ·")
        else:  # remove
            old = _line(target, f.line or 0)
            if old is None or len(target) <= 1:
                refuse(f, "no such line, or it is the only one")
                continue
            note.update(table=old["table"], item_label=old.get("item_label"), **{"from": old.get("qty_per_unit"), "to": None})
            target.pop((f.line or 1) - 1)
        changes.setdefault(f.item, []).append(note)
    return {nos[i]: {"breakdown": work[i], "changes": ch} for i, ch in changes.items()}, refused


# ---- the reviewer -----------------------------------------------------------------------------------------------------------------------------------

class ConsistencyReviewer:
    async def run(self, ctx: AgentContext, done: dict[str, dict], texts: dict[str, str], on_progress=None) -> int:
        """Check and fix the proposals in `done` ({item no: TitleLine dict}) in place; returns how many items were adjusted. A group already reviewed (memo) is not asked again."""
        items = [{"no": no, "text": texts.get(no, d.get("source_text", "")), "style": d.get("style") or "", "uom": d.get("uom")}
                 for no, d in done.items() if d.get("decision") == "new" and d.get("breakdown")]
        reviewed: dict = ctx.recall("cons_done") or {}
        stats = {"groups": 0, "items": 0, "adjusted": 0, "changes": 0, "refused": 0}
        for nos in clusters(items):
            key = "+".join(nos)
            if key in reviewed:
                continue
            group = [done[n] for n in nos]
            stats["groups"] += 1
            stats["items"] += len(nos)
            res = await ctx.run_json(bd.CONSISTENCY_RULES, bd.consistency_prompt([(texts.get(n, ""), done[n].get("uom"), done[n].get("style"), done[n]["breakdown"]) for n in nos]), Review)
            changed, refused = apply_fixes(group, res)
            stats["refused"] += len(refused)
            for no, c in changed.items():
                d = done[no]
                d["breakdown_before"] = d.get("breakdown_before") or copy.deepcopy(d["breakdown"])
                d["breakdown"] = c["breakdown"]
                d["consistency"] = {"cluster": nos, "changes": c["changes"], "note": (res.note or "").strip()[:300], "refused": refused}
                done[no] = recheck(d)
                stats["adjusted"] += 1
                stats["changes"] += len(c["changes"])
            reviewed[key] = True
            ctx.remember("cons_done", reviewed)
            ctx.remember("done_items", done)
            if on_progress:
                await on_progress()
        if stats["groups"]:
            async with cwdb.session_maker()() as db:  # counts only
                audit.record(db, "consistency_check", ctx.user_id, "run", ctx.run_id, after=stats)
                await db.commit()
        return stats["adjusted"]
