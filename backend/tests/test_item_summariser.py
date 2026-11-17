"""T3: title rules (ported checks) and the agent through the engine with a fake model."""

import json
import re
import uuid

import httpx
import pytest
import respx
from sqlalchemy import select

from app.agents.departments.tender import title_rules as r
from app.models import Agent, AgentGrant, Run
from app.services import runs
from tests.helpers import ERP
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion

SLUG = "tender.item_summariser"
TEMPLATES = f"{ERP}/api/method/contracting.contracting.api.external.v1.list_work_item_templates"
L1 = "بالمتر المكعب : توريد وعمل خرسانة مسلحة لزوم الأسقف بمتوسط تسليح 110 كجم/م3"
T1 = "توريد وعمل خرسانة مسلحة لزوم الأسقف بمتوسط تسليح 110 كجم/م3"
L2 = "توريد وتركيب باب خشب مقاس 1.00×2.20 م"
T2 = "توريد وتركيب باب خشب مقاس 1.00×2.20 م"
L3 = "حفر للاساسات 100 م3"


def test_numbers_are_compared_across_digit_styles():
    assert r.numbers("خرسانة ٣٠٠ كجم/سم٢ و 2,5 و ٢.٥") == {"300", "2", "2.5"}
    assert r.title_digits("سمك ٢٫٥ سم") == "سمك 2.5 سم"


def test_hard_checks_block_what_the_rules_forbid():
    assert r.check(T1, L1) == []
    assert any("numbers not in the BOQ text: 400" in p for p in r.check(T1 + " 400", L1))
    assert any("longer than 120" in p for p in r.check("خرسانة " * 20, "خرسانة"))
    assert any("boilerplate" in p for p in r.check("حسب الرسومات خرسانة", "حسب الرسومات خرسانة"))
    assert r.check("", L1) == ["empty title"]
    assert r.check_description("وصف 55", L1) == ["description numbers not in the BOQ text: 55"]


def test_hints_and_near_duplicates_and_rules_file():
    assert any("project-specific" in h for h in r.hints("باب لزوم غرف الإدارة", "باب", "باب لزوم غرف الإدارة"))
    assert r.near_duplicates(T1, [T1, "شيء آخر تماما"]) == [T1]
    assert r.near_duplicates(T1, [T1.replace("110", "120")]) == []  # another number is another item
    text = r.rules_text()
    assert "## 2a. General, not project-specific" in text and "## 6." not in text and "created when missing" not in text
    assert r.unit_from_text(L1) == "Cubic Meter" and r.unit_from_text("باب") is None


@pytest.fixture
async def t3(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled, agent.connection_id, agent.model_id = True, s["agent"].connection_id, "a/vision"
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=True))
        await dbs.commit()
        s["templates"] = [{"name": "T-1", "template_name": T1, "uom": "Cubic Meter", "category": "Concrete"}, {"name": "T-2", "template_name": "حفر", "uom": "Each", "category": None}]
        respx.get(TEMPLATES).mock(side_effect=lambda req: httpx.Response(200, json={"message": {"data": s["templates"]}}))
        yield s


def draft(row, title, desc=None, uom=None, cat=None):
    return {"row": row, "template_name": title, "description": desc or title, "uom": uom, "category": cat}


def fake_model(seen: list):
    """Row 1 is right at once; row 2 invents a number until it is told the reason; row 3 never gets it right."""
    def respond(request):
        text = json.dumps(json.loads(request.content)["messages"], ensure_ascii=False)
        sections = re.split(r"### row (\d+)", text)[1:]
        out = []
        for row, body in zip(sections[::2], sections[1::2]):
            row = int(row)
            seen.append((row, "Fix:" in body))
            if row == 1:
                out.append(draft(1, T1, uom="Cubic Meter", cat="Concrete"))
            elif row == 2:
                out.append(draft(2, T2 if "Fix:" in body else T2 + " سمك 4 سم", uom="Each"))
            else:
                out.append(draft(3, "حفر للاساسات 999 م3"))
        return completion({"content": json.dumps({"lines": out})})
    return respond


async def start(client, s, lines):
    r_ = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], data={"lines": "\n".join(lines)})
    assert r_.status_code == 202, r_.text
    (fn, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    return rid, token


async def test_titles_are_checked_retried_and_blocked_and_a_duplicate_is_asked_once(client, dbs, t3):
    seen: list = []
    llm = respx.post(LLM).mock(side_effect=fake_model(seen))
    rid, token = await start(client, t3, [L1, L2, L3])
    await runs.execute(uuid.UUID(rid), token)

    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "awaiting_input"  # the first title is nearly identical to an existing template
    assert "nearly identical" in snap["question"]["question"] and snap["question"]["options"][0]["value"] == f"reuse:{T1}"
    calls_before = llm.call_count

    await client.post(f"/api/v1/runs/{rid}/answer", headers=t3["csrf"], json={"option": f"reuse:{T1}"})
    (_, (_, token2)), = t3["jobs"]
    t3["jobs"].clear()
    await runs.resume(uuid.UUID(rid), token2)
    assert llm.call_count == calls_before  # the replay did not pay for the model again

    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed" and done["error"] is None, done
    by = {x["boq_item_no"]: x for x in done["output"]["lines"]}
    assert by["1"]["decision"] == "reuse" and by["1"]["existing_template"] == T1 and not by["1"]["blocked"] and by["1"]["uom"] == "Cubic Meter"
    assert by["1"]["category"] == "Concrete" and by["1"]["numbers"] == ["110", "3"]
    assert by["2"]["template_name"] == T2 and by["2"]["problems"] == [] and not by["2"]["blocked"] and by["2"]["approved"] is False
    assert by["3"]["blocked"] and any("999" in p for p in by["3"]["problems"])
    assert (2, True) in seen and (3, True) in seen  # the retry named the failed checks
    assert "1 cannot" in done["output"]["answer"]
    assert done["cost_usd"] > 0 and (await dbs.execute(select(Run))).scalar_one().status == "completed"


async def test_it_needs_input_and_has_no_write_tools(client, dbs, t3):
    r_ = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=t3["csrf"], data={})
    rid = r_.json()["id"]
    (_, (_, token)), = t3["jobs"]
    await runs.execute(uuid.UUID(rid), token)
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "failed" and "paste" in snap["error"]["message"].lower()


async def test_an_edit_runs_the_hard_checks_again(client, dbs, t3):
    respx.post(LLM).mock(side_effect=fake_model([]))
    t3["templates"].clear()
    rid, token = await start(client, t3, [L1, L2, L3])
    await runs.execute(uuid.UUID(rid), token)
    out = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]
    assert [x["blocked"] for x in out["lines"]] == [False, False, True]
    out["lines"][0]["approved"] = True
    out["lines"][2]["template_name"] = "حفر للاساسات 100 م3"  # the engineer fixed the number
    out["lines"][2]["description"] = "حفر للاساسات 100 م3"
    out["lines"][2]["approved"] = True
    r = await client.patch(f"/api/v1/runs/{rid}/output", headers=t3["csrf"], json={"output": out})
    assert r.status_code == 200 and r.json()["version"] == 2
    new = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["lines"]
    assert [x["blocked"] for x in new] == [False, False, False] and new[2]["problems"] == [] and [x["approved"] for x in new] == [True, False, True]
    out["lines"][0]["template_name"] += " 77"
    await client.patch(f"/api/v1/runs/{rid}/output", headers=t3["csrf"], json={"output": out})
    last = (await client.get(f"/api/v1/runs/{rid}")).json()["output"]["lines"][0]
    assert last["blocked"] and last["approved"] is False
