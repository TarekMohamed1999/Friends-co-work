"""T1 BOQ parser through the real run engine: code only, no model call; asks about a unit and resumes by replaying (M-24)."""

import json
import uuid

import httpx
import pytest
import respx
from openpyxl import Workbook
from sqlalchemy import select

from app.models import Agent, AgentGrant, Run, RunQuestion
from app.services import runs
from tests.helpers import ERP
from tests.test_pause_resume import LLM
from tests.test_runs import _setup

SLUG = "tender.boq_parser"
TEMPLATES = f"{ERP}/api/method/contracting.contracting.api.external.v1.list_work_item_templates"
ROWS = [
    [None, "أولا : أعمال ترابية", None, None],
    [1, "بالمتر المكعب : حفر للاساسات", "م3", 100],
    [2, "ردم بالرمال", "م3", 50],
    [None, "ثانيا : أعمال الخرسانات", None, None],
    [1, "بالمتر المكعب : خرسانة مسلحة مقاومة 300 كجم/سم2", "م3", 10],
    [None, "ب لزوم الاعمدة", "م3", 5],
    [3, "تركيب باب", "مقطوعية", 2],
    [4, "توريد مواسير", "م.ط", 7],
]


def workbook(tmp_path, rows=ROWS, sheets=("BOQ",), header=("م", "بيان الاعمال", "الوحدة", "الكمية", "الفئة")):
    book = Workbook()
    book.remove(book.active)
    for name in sheets:
        ws = book.create_sheet(name)
        ws.append(list(header))
        for r in rows:
            ws.append([*r, 12.5] if len(header) == 5 and r[3] is not None else r)  # a price only on item rows, as in a priced workbook
    path = tmp_path / "boq.xlsx"
    book.save(path)
    return path.read_bytes()


@pytest.fixture
async def t1(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        agent = (await dbs.execute(select(Agent).where(Agent.slug == SLUG))).scalar_one()
        agent.is_enabled, agent.connection_id, agent.model_id = True, s["agent"].connection_id, "a/vision"
        dbs.add(AgentGrant(user_id=s["user"].id, agent_id=agent.id, can_run=True, can_approve=False))
        await dbs.commit()
        s["llm"] = respx.post(LLM).mock(return_value=httpx.Response(500))  # must never be called
        s["erp_templates"] = respx.get(TEMPLATES).mock(return_value=httpx.Response(200, json={"message": {"data": [
            {"name": "T1", "uom": "Cubic Meter"}, {"name": "T2", "uom": "Meter - L"}, {"name": "T3", "uom": "Nos"}, {"name": "T4", "uom": "SQ-Meter"}]}}))
        yield s


async def start(client, s, content):
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], files={"file": ("boq.xlsx", content, "application/octet-stream")})
    assert r.status_code == 202, r.text
    (fn, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    assert fn == "execute_run"
    return rid, token


async def finish_with_answers(client, s, rid, token, answers):
    """Run, and answer each question in turn until the run ends."""
    await runs.execute(uuid.UUID(rid), token)
    for value in answers:
        snap = (await client.get(f"/api/v1/runs/{rid}")).json()
        assert snap["status"] == "awaiting_input", snap
        r = await client.post(f"/api/v1/runs/{rid}/answer", headers=s["csrf"], json={"option": value} if value[0] != "~" else {"text": value[1:]})
        assert r.status_code == 202, r.text
        (fn, (_, token2)), = s["jobs"]
        s["jobs"].clear()
        assert fn == "resume_run"
        await runs.resume(uuid.UUID(rid), token2)
    return (await client.get(f"/api/v1/runs/{rid}")).json()


async def test_spreadsheet_is_read_by_code_with_one_question_for_the_unit_with_no_match(client, dbs, t1, tmp_path):
    rid, token = await start(client, t1, workbook(tmp_path))
    await runs.execute(uuid.UUID(rid), token)
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "awaiting_input" and snap["output"] is None
    q = snap["question"]
    assert 'unit "مقطوعية"' in q["question"] and "1 line." in q["question"] and q["allow_free_text"]
    assert {o["value"] for o in q["options"]} <= {"Cubic Meter", "Meter - L", "Nos", "SQ-Meter"} and q["options"]

    r = await client.post(f"/api/v1/runs/{rid}/answer", headers=t1["csrf"], json={"option": "Nos"})
    assert r.status_code == 202
    (fn, (_, token2)), = t1["jobs"]
    assert fn == "resume_run"
    await runs.resume(uuid.UUID(rid), token2)

    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed" and done["cost_usd"] == 0 and done["error"] is None
    out = done["output"]
    assert [x["boq_item_no"] for x in out["lines"]] == ["1.1", "1.2", "2.1", "2.1.ب", "2.3", "2.4"]
    by = {x["boq_item_no"]: x for x in out["lines"]}
    assert by["1.1"]["uom"] == "Cubic Meter" and by["1.1"]["quantity"] == 100.0 and by["1.1"]["evidence"] == {
        "source": "sheet BOQ cell B3", "cell": "B3", "quote": "بالمتر المكعب : حفر للاساسات"}
    assert by["2.4"]["uom"] == "Meter - L" and by["2.3"]["uom"] == "Nos"  # the answer applies to the line
    sub = by["2.1.ب"]
    assert sub["parent_text"].startswith("بالمتر المكعب : خرسانة مسلحة مقاومة 300") and "مقاومة" not in sub["description"] and sub["quantity"] == 5.0
    assert {(u["text"], u["how"]) for u in out["units"]} == {("م3", "matched"), ("مقطوعية", "asked"), ("م.ط", "matched")}
    assert [w["type"] for w in out["warnings"]] == ["price_columns"] and "ignored" in out["warnings"][0]["message"]
    assert out["answer"] == "Read 6 lines in 2 sections from the sheet BOQ." and snap["id"] == rid
    assert "12.5" not in json.dumps(out)  # the price column was never read
    assert not {"rate", "total", "client_rate"} & {k for x in out["lines"] for k in x}
    assert t1["llm"].call_count == 0  # no model for a spreadsheet
    run = (await dbs.execute(select(Run))).scalar_one()
    await dbs.refresh(run)
    assert run.summary.startswith("Read 6 lines") and run.status == "completed"
    q_row = (await dbs.execute(select(RunQuestion))).scalar_one()
    assert q_row.key == "unit:مقطوعيه" and q_row.answer_value == "Nos"


async def test_several_questions_one_after_another_and_a_free_text_answer(client, dbs, t1, tmp_path):
    rows = [[None, "أولا : أعمال", None, None], [1, "بند أول", "مقطوعية", 1], [2, "بند ثان", "حزمة", 3], [3, "بند ثالث", "حزمة", 4]]
    rid, token = await start(client, t1, workbook(tmp_path, rows, header=("م", "بيان الاعمال", "الوحدة", "الكمية")))
    done = await finish_with_answers(client, t1, rid, token, ["Nos", "~Bundle"])
    assert done["status"] == "completed"
    keys = sorted(q["question"].split('"')[1] for q in done["questions"])
    assert keys == ["حزمة", "مقطوعية"] and sum(1 for q in done["questions"] if q["status"] == "answered") == 2  # one question per distinct unit
    uoms = {line["boq_item_no"]: line["uom"] for line in done["output"]["lines"]}
    assert uoms == {"1.1": "Nos", "1.2": "Bundle", "1.3": "Bundle"}  # the one answer serves both lines


async def test_two_boq_sheets_ask_which_one(client, dbs, t1, tmp_path):
    rows = [[None, "أولا : أعمال", None, None], [1, "حفر", "م3", 1]]
    rid, token = await start(client, t1, workbook(tmp_path, rows, sheets=("BOQ", "BOQ (2)"), header=("م", "بيان الاعمال", "الوحدة", "الكمية")))
    done = await finish_with_answers(client, t1, rid, token, ["BOQ (2)"])
    assert done["status"] == "completed" and done["output"]["sheet"] == "BOQ (2)"
    assert any(w["type"] == "sheet" for w in done["output"]["warnings"])


async def post_pdf(client, s, content):
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=s["csrf"], files={"file": ("boq.pdf", content, "application/pdf")})
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    return rid, token


async def test_a_pdf_with_text_is_read_by_code_like_a_spreadsheet(client, dbs, t1):
    from pathlib import Path
    rid, token = await post_pdf(client, t1, (Path(__file__).parent / "data" / "boq_ar.pdf").read_bytes())
    done = await finish_with_answers(client, t1, rid, token, ["Nos"])  # the unit مقطوعية has no match, as in the spreadsheet
    assert done["status"] == "completed" and done["cost_usd"] == 0
    out = done["output"]
    assert [(x["boq_item_no"], x["quantity"], x["page"]) for x in out["lines"]] == [
        ("1.1", 100.0, 1), ("1.2", 50.0, 1), ("2.1", 10.0, 1), ("2.1.ب", 5.0, 1), ("2.3", 2.0, 1), ("2.4", 7.0, 1)]
    by = {x["boq_item_no"]: x for x in out["lines"]}
    assert by["1.1"]["evidence"]["source"] == "page 1" and by["1.1"]["uom"] == "Cubic Meter" and by["2.4"]["uom"] == "Meter - L"
    assert out["answer"] == "Read 6 lines in 2 sections from the PDF." and t1["llm"].call_count == 0


async def test_a_pdf_with_no_text_says_it_is_a_scan(client, dbs, t1):
    import io

    from pypdf import PdfWriter
    pdf = PdfWriter()
    pdf.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    pdf.write(buf)
    rid, token = await post_pdf(client, t1, buf.getvalue())
    await runs.execute(uuid.UUID(rid), token)
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "failed" and "no text layer" in snap["error"]["message"]


async def test_an_unreadable_workbook_fails_with_a_plain_message(client, dbs, t1, tmp_path):
    book = Workbook()
    book.active.append(["nothing", "here"])
    path = tmp_path / "x.xlsx"
    book.save(path)
    rid, token = await start(client, t1, path.read_bytes())
    await runs.execute(uuid.UUID(rid), token)
    snap = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert snap["status"] == "failed" and "No sheet with a BOQ header" in snap["error"]["message"] and snap["error"]["type"] == "file"


async def test_if_the_erp_unit_list_cannot_be_read_the_run_goes_on_and_says_so(client, dbs, t1, tmp_path):
    t1["erp_templates"].mock(return_value=httpx.Response(500, json={"exception": "boom"}))
    rows = [[None, "أولا : أعمال", None, None], [1, "حفر", "م3", 1]]
    rid, token = await start(client, t1, workbook(tmp_path, rows, header=("م", "بيان الاعمال", "الوحدة", "الكمية")))
    await runs.execute(uuid.UUID(rid), token)
    done = (await client.get(f"/api/v1/runs/{rid}")).json()
    assert done["status"] == "completed" and done["output"]["lines"][0]["uom"] == "Cubic Meter"  # first synonym, the ERP checks it later
    assert [w["type"] for w in done["output"]["warnings"]] == ["units_unverified"]


async def test_a_paused_step_is_not_shown_as_failed_and_the_file_is_not_flattened_for_a_model(client, dbs, t1, tmp_path):
    from app.models import RunStep
    rows = [[None, "أولا : أعمال", None, None], [1, "بند", "حزمة", 1]]
    rid, token = await start(client, t1, workbook(tmp_path, rows, header=("م", "بيان الاعمال", "الوحدة", "الكمية")))
    await runs.execute(uuid.UUID(rid), token)
    steps = (await dbs.execute(select(RunStep).where(RunStep.run_id == uuid.UUID(rid)).order_by(RunStep.seq))).scalars().all()
    assert [(s.label, s.state) for s in steps] == [("Reading the BOQ", "done")]  # no "Reading the uploaded file": nothing goes to a model
