"""M-77, FR-LRN-01: what engineers do is recorded as learning events (write-only; nothing reads them yet)."""

import uuid

import httpx
import respx
from sqlalchemy import select

from app.models import LearningEvent
from app.services import learning, runs
from tests.helpers import ERP
from tests.test_breakdown_engineer import LINES, MIXED, run_to_end, style_model, t2  # noqa: F401  (t2 is a fixture)
from tests.test_pause_resume import LLM
from tests.test_proposals import make_proposal
from tests.test_push import CREATE, DRAFT, pushrun  # noqa: F401
from tests.test_runs import setup  # noqa: F401


def tpl(no="1", title="دهان", approved=False, breakdown=None, style="self"):
    return {"boq_item_no": no, "source_text": f"بند {title}", "template_name": title, "approved": approved, "style": style, "breakdown": breakdown or []}


def ln(table, label, qty, item=None, **kw):
    return {"table": table, "item": item, "item_label": label, "qty_per_unit": qty, "unit": kw.pop("unit", ""), "basis": "b", "suggestion": kw.pop("suggestion", None), **kw}


def events(dbs):
    return dbs.execute(select(LearningEvent).order_by(LearningEvent.created_at, LearningEvent.kind))


def test_the_diff_names_added_removed_changed_lines_titles_approvals_and_chosen_items():
    old = {"templates": [tpl(breakdown=[ln("material_items", "Paint", 0.25), ln("labor_items", "Painter", 0.5), ln("equipment_items", "Ladder", 1)])]}
    sug = {"item": "PAINT-1", "item_label": "Plastic paint"}
    old["templates"][0]["breakdown"][0]["suggestion"] = sug
    new = {"templates": [tpl(title="دهان واجهات", approved=True, breakdown=[ln("material_items", "Plastic paint", 0.3, item="PAINT-1"), ln("labor_items", "Painter", 0.5),
                                                                          ln("subcontract_items", "Scaffold sub", 1)])]}
    (d,) = learning.diff_outputs(old, new)
    assert d["item_no"] == "1" and d["approved"] == (False, True)
    assert d["edit"]["title"] == {"from": "دهان", "to": "دهان واجهات"}
    assert [x["item_label"] for x in d["edit"]["removed"]] == ["Ladder"] and [x["item_label"] for x in d["edit"]["added"]] == ["Scaffold sub"]
    assert d["edit"]["changed"][0]["fields"]["qty_per_unit"] == {"from": 0.25, "to": 0.3}  # paired by part and position when the name changed
    assert d["chosen"] == [{"table": "material_items", "name": "Paint", "item": "PAINT-1", "item_label": "Plastic paint", "was": None, "accepted_suggestion": True}]
    assert learning.diff_outputs(new, new) == [] and learning.diff_outputs(None, new) == []  # no change, or nothing before: no event


def test_a_diff_never_carries_prices_or_other_fields_of_a_line():
    old = {"templates": [tpl(breakdown=[ln("material_items", "Paint", 1)])]}
    gone = {"templates": [tpl(breakdown=[])]}
    gone_line = learning.diff_outputs({"templates": [tpl(breakdown=[{**ln("material_items", "Paint", 1), "rate": 99, "supplier": "ACME"}])]}, gone)[0]["edit"]["removed"][0]
    assert set(gone_line) == set(learning.LINE_FIELDS) and learning.diff_outputs(old, gone)


async def test_an_edit_of_a_result_records_the_diff_the_approval_and_the_chosen_item(client, dbs, t2):  # noqa: F811
    done = await run_to_end(client, t2, [LINES[3]])
    rid, out = done["id"], done["output"]
    assert (await events(dbs)).scalars().all() == []  # the agent's own work records nothing here
    for b in out["templates"][0]["breakdown"]:
        if b["item"] is None:
            b["item"] = "PAINT-1"
    out["templates"][0]["approved"] = True
    assert (await client.patch(f"/api/v1/runs/{rid}/output", headers=t2["csrf"], json={"output": out})).status_code == 200
    evs = (await events(dbs)).scalars().all()
    kinds = sorted(e.kind for e in evs)
    assert kinds == ["approve", "edit", "item_chosen"], kinds
    chosen = next(e for e in evs if e.kind == "item_chosen")
    assert chosen.key.startswith("material_items|") and chosen.data["item"] == "PAINT-1" and chosen.item_no == "1" and str(chosen.run_id) == rid
    assert chosen.agent_slug == "tender.breakdown_engineer" and chosen.department_id is not None and chosen.user_id is not None
    edit = next(e for e in evs if e.kind == "edit")
    assert edit.data["changed"] and "rate" not in str(edit.data)


async def test_nothing_is_recorded_for_a_save_without_changes(client, dbs, t2):  # noqa: F811
    done = await run_to_end(client, t2, [LINES[3]])
    assert (await client.patch(f"/api/v1/runs/{done['id']}/output", headers=t2["csrf"], json={"output": done["output"]})).status_code == 200
    assert (await events(dbs)).scalars().all() == []


async def test_the_style_answer_is_recorded_once_per_item_even_when_the_run_replays(client, dbs, t2):  # noqa: F811
    respx.post(LLM).mock(side_effect=style_model(t2["seen"], MIXED))
    first = await run_to_end(client, t2, [LINES[3]], style=None)
    rid = first["id"]
    await client.post(f"/api/v1/runs/{rid}/answer", headers=t2["csrf"], json={"option": "subcontract_all"})
    (_, (_, tok)), = t2["jobs"]
    await runs.resume(uuid.UUID(rid), tok)
    await runs.resume(uuid.UUID(rid), tok)  # a replay asks the same keyed question and gets the stored answer
    evs = [e for e in (await events(dbs)).scalars().all() if e.kind == "style_answer"]
    assert len(evs) == 1 and evs[0].item_no == "1" and evs[0].data["style"] == "subcontract" and evs[0].data["for_all"] is True and evs[0].key


async def test_a_rejection_records_the_note(client, dbs, setup):  # noqa: F811
    pid, run_id = await make_proposal(dbs, setup)
    assert (await client.post(f"/api/v1/proposals/{pid}/reject", headers=setup["csrf"], json={"note": "wrong item"})).status_code == 200
    (e,) = (await events(dbs)).scalars().all()
    assert e.kind == "reject" and e.run_id == run_id and e.data["note"] == "wrong item" and e.data["doctype"] == "ToDo"


async def test_a_push_records_the_approved_templates_with_their_final_breakdown_once(client, dbs, pushrun):  # noqa: F811
    respx.post(CREATE).mock(return_value=httpx.Response(200, json={"message": {"name": "WIT-1"}}))
    respx.post(DRAFT).mock(return_value=httpx.Response(200, json={"message": {"name": "WIT-2"}}))
    url = f"/api/v1/runs/{pushrun['run']}/push"
    body = {"numbers": ["1", "2"], "approved": False, "confirmed": True}
    assert (await client.post(url, headers=pushrun["csrf"], json=body)).status_code == 200
    evs = [e for e in (await events(dbs)).scalars().all() if e.kind == "push"]
    assert sorted(e.item_no for e in evs) == ["1", "2"]
    one = next(e for e in evs if e.item_no == "1")
    assert one.data["template"] == "WIT-1" and one.data["breakdown"] == [{"table": "material_items", "item": "ITEM-1", "item_label": "Sand", "qty_per_unit": 2.5, "unit": None, "basis": None}]
    await client.post(url, headers=pushrun["csrf"], json=body)  # nothing new to push; no duplicate events
    assert len([e for e in (await events(dbs)).scalars().all() if e.kind == "push"]) == 2


async def test_a_failure_to_record_never_breaks_the_engineers_action(client, dbs, t2, monkeypatch):  # noqa: F811
    done = await run_to_end(client, t2, [LINES[3]])
    out = done["output"]
    for b in out["templates"][0]["breakdown"]:
        if b["item"] is None:
            b["item"] = "PAINT-1"  # a blocked template cannot stay approved, so unblock it first
    out["templates"][0]["approved"] = True

    def boom(*a, **k):
        raise RuntimeError("no events today")
    monkeypatch.setattr(learning, "_event", boom)
    assert (await client.patch(f"/api/v1/runs/{done['id']}/output", headers=t2["csrf"], json={"output": out})).status_code == 200  # the save succeeded
    assert (await client.get(f"/api/v1/runs/{done['id']}")).json()["output"]["templates"][0]["approved"] is True
    assert (await events(dbs)).scalars().all() == []
