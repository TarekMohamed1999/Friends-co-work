"""Recording what engineers do, so the platform can learn from it later (M-77, FR-LRN-01).

This step only **writes** `learning_events`; nothing reads them yet (reuse, mining and rules come in later steps). Rules that hold here:
- `record*` never raises and never touches the caller's transaction on failure (it runs in a savepoint): learning is a convenience, the engineer's action already succeeded.
- Events carry item text, parts, units, quantities and the chosen ERP item only: never prices, suppliers, documents or dates of purchases (M-57).
- Recording is for the department's engineers' own work on their own runs; the event keeps the run, the user and the agent.
"""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db as cwdb
from app.models import LearningEvent, ProposedAction, Run

log = logging.getLogger("cw.learning")

LINE_FIELDS = ("table", "item", "item_label", "qty_per_unit", "unit", "basis")
KINDS = ("edit", "approve", "reject", "item_chosen", "style_answer", "push")


def norm(value: str | None) -> str:
    from app.agents.departments.tender.text import normalise_text
    return normalise_text(value)


def _line(ln: dict) -> dict:
    return {k: ln.get(k) for k in LINE_FIELDS}


def _label(ln: dict) -> str:
    return norm(ln.get("item_label") or ln.get("item") or "")


def _items(output: dict | None) -> dict[str, dict]:
    """The proposed templates of an output by BOQ item number (lines of the pipeline output that carry a breakdown count too)."""
    out = output or {}
    found: dict[str, dict] = {}
    for key in ("lines", "templates"):
        for t in out.get(key) or []:
            if isinstance(t, dict) and t.get("boq_item_no") and (key == "templates" or t.get("breakdown") is not None):
                found[str(t["boq_item_no"])] = t
    return found


def _pair(old: list[dict], new: list[dict]) -> tuple[list[tuple[dict, dict]], list[dict], list[dict]]:
    """Match old and new breakdown lines: first by part and name, then what is left by part and position. Returns (pairs, removed, added)."""
    new_left = list(range(len(new)))
    old_left = list(range(len(old)))
    pairs: list[tuple[int, int]] = []
    for i in list(old_left):
        for j in new_left:
            if old[i].get("table") == new[j].get("table") and _label(old[i]) == _label(new[j]):
                pairs.append((i, j))
                old_left.remove(i)
                new_left.remove(j)
                break
    for i in list(old_left):
        for j in new_left:
            if old[i].get("table") == new[j].get("table"):
                pairs.append((i, j))
                old_left.remove(i)
                new_left.remove(j)
                break
    return [(old[i], new[j]) for i, j in pairs], [old[i] for i in old_left], [new[j] for j in new_left]


def diff_outputs(old: dict | None, new: dict | None) -> list[dict]:
    """What the engineer changed between two outputs, per BOQ item: {item_no, edit | None, approved: (from, to) | None, chosen: [...]}.
    `edit` = {title, added, removed, changed}; `chosen` = ERP items set on a line, with whether the agent had suggested that very item."""
    before, after = _items(old), _items(new)
    out: list[dict] = []
    for no, t in after.items():
        o = before.get(no)
        if o is None:
            continue
        edit: dict = {}
        if (o.get("template_name") or "") != (t.get("template_name") or ""):
            edit["title"] = {"from": o.get("template_name"), "to": t.get("template_name")}
        if o.get("style") != t.get("style") and (o.get("style") or t.get("style")):
            edit["style"] = {"from": o.get("style"), "to": t.get("style")}
        pairs, removed, added = _pair(list(o.get("breakdown") or []), list(t.get("breakdown") or []))
        changed, chosen = [], []
        for ol, nl in pairs:
            fields = {f: {"from": ol.get(f), "to": nl.get(f)} for f in ("item", "qty_per_unit", "unit") if ol.get(f) != nl.get(f)}
            if fields:
                changed.append({"table": nl.get("table"), "item_label": nl.get("item_label") or ol.get("item_label"), "fields": fields})
            if nl.get("item") and ol.get("item") != nl.get("item"):
                sug = (ol.get("suggestion") or {}).get("item")
                chosen.append({"table": nl.get("table"), "name": ol.get("item_label") or nl.get("item_label"), "item": nl.get("item"), "item_label": nl.get("item_label"),
                               "was": ol.get("item"), "accepted_suggestion": bool(sug and sug == nl.get("item"))})
        if removed:
            edit["removed"] = [_line(x) for x in removed]
        if added:
            edit["added"] = [_line(x) for x in added]
        if changed:
            edit["changed"] = changed
        approved = (bool(o.get("approved")), bool(t.get("approved"))) if bool(o.get("approved")) != bool(t.get("approved")) else None
        if edit or approved or chosen:
            out.append({"item_no": no, "text": t.get("source_text") or t.get("description") or "", "style": t.get("style") or "", "edit": edit or None, "approved": approved, "chosen": chosen})
    return out


def _event(run: Run | None, user_id, agent_slug, kind: str, item_no, key, data) -> LearningEvent:
    return LearningEvent(department_id=run.department_id if run else None, run_id=run.id if run else None, user_id=user_id, agent_slug=agent_slug,
                         item_no=item_no, kind=kind, key=key or None, data=data)


async def _save(db: AsyncSession, events: list[LearningEvent]) -> int:
    """Add the events inside a savepoint so a failure leaves the caller's work alone."""
    if not events:
        return 0
    try:
        async with db.begin_nested():
            db.add_all(events)
        return len(events)
    except Exception:  # noqa: BLE001 - never break the engineer's action
        log.warning("learning events not recorded", exc_info=True)
        return 0


async def _slug(db: AsyncSession, run: Run) -> str | None:
    from app.models import Agent
    agent = await db.get(Agent, run.agent_id)
    return agent.slug if agent else None


async def record_output_edit(db: AsyncSession, run: Run, user_id, old: dict | None, new: dict | None) -> int:
    """After the engineer saved a changed output: one `edit` event per item whose lines or title changed (as a diff), one `approve` per newly approved item, one `item_chosen` per
    ERP item they set on a line (the key is "<part>|<name the agent suggested>", the same key the item retrieval uses). Unapproving is recorded as `edit` data only."""
    try:
        diffs = diff_outputs(old, new)
        slug = await _slug(db, run)
        events: list[LearningEvent] = []
        for d in diffs:
            key = norm(d["text"])
            if d["edit"]:
                events.append(_event(run, run.user_id, slug, "edit", d["item_no"], key, {"style": d["style"], **d["edit"]}))
            if d["approved"]:
                events.append(_event(run, run.user_id, slug, "approve" if d["approved"][1] else "edit", d["item_no"], key, {"approved": d["approved"][1], "style": d["style"]}))
            for c in d["chosen"]:
                events.append(_event(run, run.user_id, slug, "item_chosen", d["item_no"], f"{c['table']}|{norm(c['name'])}",
                                     {"part": c["table"], "name": c["name"], "item": c["item"], "item_label": c["item_label"], "was": c["was"],
                                      "accepted_suggestion": c["accepted_suggestion"], "boq_text": d["text"][:300]}))
        return await _save(db, events)
    except Exception:  # noqa: BLE001
        log.warning("learning diff failed", exc_info=True)
        return 0


async def record_rejection(db: AsyncSession, user_id, p: ProposedAction, note: str | None) -> int:
    run = await db.get(Run, p.run_id)
    preview = p.preview or {}
    return await _save(db, [_event(run, user_id, await _slug(db, run) if run else None, "reject", preview.get("key"), norm(preview.get("title") or p.target_name),
                                   {"doctype": p.target_doctype, "target": p.target_name, "title": preview.get("title"), "note": (note or "")[:300] or None})])


async def record_approvals(db: AsyncSession, user_id, run_id, proposals_: list[ProposedAction], kind: str = "push") -> int:
    """After proposals were executed with the engineer's approval: one event each (once per run and item)."""
    run = await db.get(Run, run_id)
    if run is None:
        return 0
    slug = await _slug(db, run)
    done = set((await db.execute(select(LearningEvent.item_no).where(LearningEvent.run_id == run_id, LearningEvent.kind == kind))).scalars())
    items = _items(run.output)
    events = []
    for p in proposals_:
        no = (p.preview or {}).get("key")
        if p.status != "executed" or no in done:
            continue
        tl = items.get(str(no)) or {}
        events.append(_event(run, user_id, slug, kind, no, norm(tl.get("source_text") or (p.preview or {}).get("title") or p.target_name),
                             {"target": p.target_name, "template": p.result_name, "style": tl.get("style") or "", "breakdown": [_line(x) for x in tl.get("breakdown") or []]}))
        done.add(no)
    return await _save(db, events)


async def record_pushed(db: AsyncSession, user, run_id: uuid.UUID) -> int:
    """After a push or an add: the executed proposals of the package, with the final breakdown the engineer approved."""
    props = list((await db.execute(select(ProposedAction).where(ProposedAction.package_run_id == run_id, ProposedAction.status == "executed"))).scalars())
    return await record_approvals(db, user.id, run_id, props, "push")


async def record_in_run(run_id, user_id, agent_slug: str | None, kind: str, item_no: str | None, key: str, data: dict, once: bool = True) -> int:
    """From inside an agent run (own session): used for the style answer. `once` skips the event when the run already has one of this kind for this item, because a replayed
    run asks the same keyed question again and gets the stored answer."""
    try:
        async with cwdb.session_maker()() as db:
            run = await db.get(Run, run_id)
            if run is None:
                return 0
            if once and (await db.execute(select(LearningEvent.id).where(LearningEvent.run_id == run_id, LearningEvent.kind == kind, LearningEvent.item_no == item_no).limit(1))).first():
                return 0
            n = await _save(db, [_event(run, user_id, agent_slug, kind, item_no, key, data)])
            await db.commit()
            return n
    except Exception:  # noqa: BLE001
        log.warning("learning event (run) not recorded", exc_info=True)
        return 0
