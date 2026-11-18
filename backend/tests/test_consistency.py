"""The consistency reviewer (M-69): similar proposed items get near-similar breakdowns; fixes are verified in code, listed on the item, and undoable (the original is kept)."""

import json
import re
import uuid

import respx
from sqlalchemy import select

from app.agents.departments.tender import breakdown as bd
from app.agents.departments.tender import consistency as cs
from app.models import AuditEvent
from app.services import runs
from tests.test_breakdown_engineer import fake_model, run_to_end, style_model, suggestion_rows, t2  # noqa: F401  (t2 is a fixture)
from tests.test_pause_resume import LLM
from tests.test_runs import completion


def line(table, label, qty, item=None):
    return {"table": table, "item": item, "item_label": label, "qty_per_unit": qty, "source": "model knowledge – check"}


def it(no, bd_, text="خرسانة عادية للأساسات", style="self", uom="Cubic Meter"):
    return {"boq_item_no": no, "source_text": text, "template_name": f"t{no}", "description": "", "uom": uom, "category": None, "numbers": [], "problems": [], "hints": [], "blocked": False,
            "duplicates": [], "decision": "new", "existing_template": None, "approved": False, "style": style, "breakdown": bd_}


def test_similar_items_group_but_not_across_style_unit_or_singletons():
    items = [{"no": "1", "text": "خرسانة عادية للأساسات بمقاومة 250", "style": "self", "uom": "Cubic Meter"},
             {"no": "2", "text": "خرسانة عادية للأساسات بمقاومة 300", "style": "self", "uom": "Cubic Meter"},
             {"no": "3", "text": "خرسانة عادية للأساسات بمقاومة 350", "style": "subcontract", "uom": "Cubic Meter"},   # another style: intentionally different
             {"no": "4", "text": "خرسانة عادية للأساسات بمقاومة 400", "style": "self", "uom": "SQ-Meter"},          # another unit
             {"no": "5", "text": "توريد وتركيب باب خشب", "style": "self", "uom": "Nos"}]
    assert cs.clusters(items) == [["1", "2"]]


def test_the_group_size_and_number_of_groups_are_capped():
    many = [{"no": str(i), "text": "خرسانة عادية للأساسات", "style": "self", "uom": None} for i in range(20)]
    assert [len(g) for g in cs.clusters(many)] == [cs.MAX_CLUSTER]
    pairs = [{"no": f"{k}-{j}", "text": f"عمل رقم {k} " * 3 + "x" * k, "style": "self", "uom": None} for k in range(40) for j in range(2)]
    assert len(cs.clusters(pairs)) <= cs.MAX_CLUSTERS


def test_fixes_refer_to_real_lines_and_copy_a_sibling_line_unchanged():
    a = it("1", [line("material_items", "Cement", 0.4, "CEM-1"), line("equipment_items", "Vibrator", 0.1, "EQ-1")])
    b = it("2", [line("material_items", "Cement", 0.5, "CEM-1")])
    review = cs.Review(consistent=False, note="n", fixes=[
        cs.Fix(action="add_from", item=2, from_item=1, from_line=2, reason="the sibling has a vibrator"),
        cs.Fix(action="add_from", item=2, from_item=1, from_line=9, reason="no such line"),                 # refused
        cs.Fix(action="set_qty", item=2, line=1, qty=50, reason="out of bounds"),                              # refused: 100x
        cs.Fix(action="set_qty", item=2, line=1, qty=0.45, reason="scale with the mix"),
        cs.Fix(action="remove", item=7, line=1, reason="no such item")])                                       # refused
    changed, refused = cs.apply_fixes([a, b], review)
    assert set(changed) == {"2"} and len(refused) == 3
    new = changed["2"]["breakdown"]
    assert new[1]["item"] == "EQ-1" and new[1]["item_label"] == "Vibrator" and new[1]["source"] == "made consistent (from item 1)"  # copied as it is, no invented item
    assert new[0]["qty_per_unit"] == 0.45 and [c["action"] for c in changed["2"]["changes"]] == ["add_from", "set_qty"]
    assert b["breakdown"][0]["qty_per_unit"] == 0.5  # the input was not modified


def test_an_item_already_there_is_not_added_twice_and_the_last_line_is_never_removed():
    a = it("1", [line("material_items", "Cement", 0.4, "CEM-1")])
    b = it("2", [line("material_items", "Cement", 0.5, "CEM-1")])
    changed, refused = cs.apply_fixes([a, b], cs.Review(consistent=False, fixes=[cs.Fix(action="add_from", item=2, from_item=1, from_line=1, reason="x"), cs.Fix(action="remove", item=2, line=1, reason="y")]))
    assert changed == {} and len(refused) == 2


def test_at_most_six_changes_per_item():
    a = it("1", [line("material_items", f"M{i}", 1, f"I{i}") for i in range(10)])
    b = it("2", [line("labor_items", "Mason", 1, "L1")])
    fixes = [cs.Fix(action="add_from", item=2, from_item=1, from_line=i, reason="r") for i in range(1, 11)]
    changed, refused = cs.apply_fixes([a, b], cs.Review(consistent=False, fixes=fixes))
    assert len(changed["2"]["changes"]) == cs.MAX_CHANGES and len(refused) == 4


SIMILAR_LINES = ["دهان واجهات خارجية بالبوية البلاستيك ثلاثة أوجه", "دهان واجهات خارجية بالبوية البلاستيك وجهين"]  # no template in the library matches them: both are proposed


async def test_through_t2_the_second_item_gets_what_its_sibling_has_the_original_is_kept_and_the_change_is_listed(client, dbs, t2):  # noqa: F811
    calls = {"suggest": 0, "review": 0}

    def model(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        rows = [int(r) for r in re.findall(r"### row (\d+)", text)]
        if "## Breakdown rules" in text:
            calls["suggest"] += 1
            first = calls["suggest"] == 1
            lines = [{"table": "material_items", "item_name": "Plastic paint", "qty_per_unit": 1}] + ([{"table": "equipment_items", "item_name": "Scaffolding", "qty_per_unit": 0.1}] if first else [])
            return completion({"content": json.dumps(suggestion_rows(rows, lines))})
        if "## Consistency of similar items" in text:
            calls["review"] += 1
            fixes = [{"action": "add_from", "item": 2, "from_item": 1, "from_line": 2, "reason": "الأخ الأول يستخدم سقالات"}]
            return completion({"content": json.dumps({"consistent": False, "note": "added the missing equipment", "fixes": fixes})})
        return fake_model(t2["seen"])(request)
    respx.post(LLM).mock(side_effect=model)
    done = await run_to_end(client, t2, SIMILAR_LINES, style="self")
    assert done["status"] == "completed", done
    by = {t["boq_item_no"]: t for t in done["output"]["templates"]}
    assert calls["review"] == 1  # one call for the one group
    assert by["1"]["consistency"] is None and by["1"]["breakdown_before"] is None  # the reference item is untouched
    second = by["2"]
    assert [b["item_label"] for b in second["breakdown"]] == ["Plastic paint", "Scaffolding"] and second["breakdown"][1]["source"] == "made consistent (from item 1)"
    assert [b["item_label"] for b in second["breakdown_before"]] == ["Plastic paint"]  # the original is kept for Undo
    assert second["consistency"]["cluster"] == ["1", "2"] and second["consistency"]["changes"][0]["action"] == "add_from" and second["consistency"]["changes"][0]["reason"]
    assert t2["posts"].call_count == 0  # no ERP write
    events = (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "consistency_check"))).scalars().all()
    assert len(events) == 1 and events[0].after["adjusted"] == 1 and "Scaffolding" not in json.dumps(events[0].after)  # counts only


async def test_a_consistent_group_changes_nothing_and_unrelated_items_are_not_reviewed(client, dbs, t2):  # noqa: F811
    seen = []

    def model(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        if "## Consistency of similar items" in text:
            seen.append("review")
            return completion({"content": json.dumps({"consistent": True, "note": "", "fixes": []})})
        return style_model(t2["seen"], [{"table": "material_items", "item_name": "Plastic paint", "qty_per_unit": 1}])(request)
    respx.post(LLM).mock(side_effect=model)
    out = (await run_to_end(client, t2, SIMILAR_LINES, style="self"))["output"]
    assert seen == ["review"] and all(t["consistency"] is None for t in out["templates"])
    seen.clear()
    out = (await run_to_end(client, t2, ["دهان واجهات خارجية بالبوية البلاستيك ثلاثة أوجه", "توريد وتركيب باب خشب مقاس 1.00×2.20 م"], style="self"))["output"]
    assert seen == []  # no similar items, no extra model call


async def test_a_replay_after_a_question_does_not_review_again(client, dbs, t2):  # noqa: F811
    n = {"review": 0}

    def model(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        if "## Consistency of similar items" in text:
            n["review"] += 1
            return completion({"content": json.dumps({"consistent": True, "note": "", "fixes": []})})
        return style_model(t2["seen"], [{"table": "material_items", "item_name": "Plastic paint", "qty_per_unit": 1}])(request)
    respx.post(LLM).mock(side_effect=model)
    first = await run_to_end(client, t2, SIMILAR_LINES, style=None)
    rid = first["id"]
    for value in ("self", "self"):
        await client.post(f"/api/v1/runs/{rid}/answer", headers=t2["csrf"], json={"option": value})
        (_, (_, tok)), = t2["jobs"]
        t2["jobs"].clear()
        await runs.resume(uuid.UUID(rid), tok)
    assert (await client.get(f"/api/v1/runs/{rid}")).json()["status"] == "completed" and n["review"] == 1


def test_the_reviewer_sees_unit_and_basis_and_a_changed_quantity_gets_its_new_basis():
    a = it("1", [line("material_items", "Cement", 7, "CEM-1") | {"unit": "bag", "basis": "350 kg/m3 / 50 kg"}])
    b = it("2", [line("material_items", "Cement", 6, "CEM-1") | {"unit": "bag", "basis": "300 kg/m3 / 50 kg"}])
    p = bd.consistency_prompt([(a["source_text"], a["uom"], "self", a["breakdown"]), (b["source_text"], b["uom"], "self", b["breakdown"])])
    assert "Cement x 7 bag (basis: 350 kg/m3 / 50 kg)" in p and "convert before you judge" in bd.CONSISTENCY_RULES
    fix = cs.Fix(action="set_qty", item=2, line=1, qty=7, basis="350 kg/m3 / 50 kg = 7 bags", reason="same mix")
    changed, _ = cs.apply_fixes([a, b], cs.Review(consistent=False, fixes=[fix]))
    assert changed["2"]["breakdown"][0]["basis"] == "350 kg/m3 / 50 kg = 7 bags"
    assert b["breakdown"][0]["basis"] == "300 kg/m3 / 50 kg"  # the original is kept for Undo
