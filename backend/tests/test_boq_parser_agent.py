"""T1 BOQ parser through the real run engine: code only, no model call; asks about a unit and resumes by replaying (M-24)."""

import json
import uuid

import httpx
import pytest
import respx
from openpyxl import Workbook
from sqlalchemy import select

from app.models import Agent, AgentGrant, Run, RunPlanItem, RunQuestion
from app.services import runs
from tests.helpers import ERP
from tests.test_pause_resume import LLM
from tests.test_runs import _setup, completion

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
    paused = (await dbs.execute(select(RunPlanItem).order_by(RunPlanItem.seq))).scalars().all()  # the to-do list is there while the run waits (FR-AGT-10)
    assert [p.state for p in paused] == ["done", "doing", "todo", "todo"] and paused[1].title == "Match the units to ERP units"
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
    dbs.expire_all()
    plan = (await dbs.execute(select(RunPlanItem).order_by(RunPlanItem.seq))).scalars().all()
    assert len(plan) == 4 and {p.state for p in plan} == {"done"}  # one list, not reseeded by the replay, closed when the output is ready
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
    # each to-do item is a step, so progress names the stage; the one the run waits at ends normally, not failed; no "Reading the uploaded file"
    assert [(s.label, s.state) for s in steps] == [("Open the file and find the BOQ rows", "done"), ("Match the units to ERP units", "done")]


# ---- scanned pages and images: a fake model transcribes, code checks ---------------------------------------------------------------------------

def scanned_pdf(pages: int = 1, text_first: bool = False) -> bytes:
    """tests/data/boq_ar.pdf printed to an image-only PDF (a scan); with text_first, page 1 keeps its text layer and page 2 is the scan."""
    import io
    from pathlib import Path

    import pypdfium2 as pdfium
    src = Path(__file__).parent / "data" / "boq_ar.pdf"
    page = pdfium.PdfDocument(str(src))[0]
    img = page.render(scale=1.2).to_pil().convert("RGB")
    out = io.BytesIO()
    img.save(out, "PDF", save_all=True, append_images=[img] * (pages - 1))
    return out.getvalue()


def scan_page(rows, readable=True):
    return {"readable": readable, "rows": rows}


def srow(kind="line", item_no=None, description="", unit=None, qty=None, quote=None, confidence=0.95):
    return {"kind": kind, "item_no": item_no, "description": description, "unit": unit, "quantity_text": qty, "quote": quote, "confidence": confidence}


GOOD_PAGE = scan_page([
    srow("section", description="أولا : أعمال ترابية"),
    srow(item_no="1", description="بالمتر المكعب : حفر للاساسات", unit="م3", qty="1,200", quote="م3 1,200"),
    srow(item_no="2", description="ردم بالرمال", unit="م3", qty="50", quote="م3 50", confidence=0.4),  # not sure of the digits
    srow(item_no="3", description="نقل ناتج الحفر", unit="م3", qty="٣٠٠", quote="م3 ٣٠٥"),  # the digits are not in its quote
])


def fake_vision(pages_json, seen=None):
    def respond(request):
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        return completion({"content": json.dumps(pages_json)})
    return respond


async def test_a_scanned_pdf_is_read_by_the_model_and_doubtful_quantities_are_flagged(client, dbs, t1):
    seen: list = []
    t1["llm"].mock(side_effect=fake_vision(GOOD_PAGE, seen))
    rid, token = await post_pdf(client, t1, scanned_pdf())
    done = await finish_with_answers(client, t1, rid, token, [])
    assert done["status"] == "completed", done
    out = done["output"]
    by = {x["boq_item_no"]: x for x in out["lines"]}
    assert [x["boq_item_no"] for x in out["lines"]] == ["1.1", "1.2", "1.3"]
    assert by["1.1"]["quantity"] == 1200.0 and by["1.1"]["needs_check"] is False and by["1.1"]["page"] == 1
    assert by["1.1"]["evidence"] == {"source": "page 1", "cell": "page 1", "quote": "م3 1,200"}
    assert by["1.2"]["needs_check"] is True and "low confidence" in " ".join(by["1.2"]["problems"])
    assert by["1.3"]["needs_check"] is True and "not found in the quoted text" in " ".join(by["1.3"]["problems"])
    assert {w["type"] for w in out["warnings"]} >= {"scan_read", "scan_check"}
    assert len(seen) == 1 and "image_url" in json.dumps(seen[0])  # one page, one call, with the image


async def test_the_page_is_remembered_so_a_question_does_not_pay_twice(client, dbs, t1):
    page = scan_page([srow(item_no="1", description="تركيب باب", unit="مقطوعية", qty="2", quote="2")])
    llm = t1["llm"].mock(side_effect=fake_vision(page))
    rid, token = await post_pdf(client, t1, scanned_pdf())
    done = await finish_with_answers(client, t1, rid, token, ["Nos"])  # the unit has no ERP match: one question, then the run replays
    assert done["status"] == "completed" and llm.call_count == 1


async def test_a_page_the_model_cannot_read_is_listed_and_the_rest_is_kept(client, dbs, t1):
    pages = iter([GOOD_PAGE, scan_page([], readable=False)])
    t1["llm"].mock(side_effect=lambda req: completion({"content": json.dumps(next(pages))}))
    rid, token = await post_pdf(client, t1, scanned_pdf(pages=2))
    done = await finish_with_answers(client, t1, rid, token, [])
    assert done["status"] == "completed" and len(done["output"]["lines"]) == 3
    assert any(w["type"] == "pages_not_read" and "2" in w["message"] for w in done["output"]["warnings"])


async def test_an_image_is_read_like_a_scanned_page(client, dbs, t1):
    import io

    from PIL import Image
    t1["llm"].mock(side_effect=fake_vision(GOOD_PAGE))
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(buf, "PNG")
    r = await client.post(f"/api/v1/agents/{SLUG}/runs", headers=t1["csrf"], files={"file": ("page.png", buf.getvalue(), "image/png")})
    assert r.status_code == 202, r.text
    (_, (rid, token)), = t1["jobs"]
    t1["jobs"].clear()
    done = await finish_with_answers(client, t1, rid, token, [])
    assert done["status"] == "completed", done["error"]
    assert [x["quantity"] for x in done["output"]["lines"]] == [1200.0, 50.0, 300.0]
    assert done["output"]["sheet"] == "scan" and done["output"]["lines"][0]["evidence"]["source"] == "page 1"


async def test_with_the_ocr_reader_the_ocr_server_reads_the_page_and_the_model_gets_only_text(client, dbs, t1):
    from app.services import settings as settings_svc
    await settings_svc.put(dbs, "scan.reader", "ocr_service", None)
    await settings_svc.put(dbs, "scan.ocr_url", "http://ocr.test:8080", None)
    await dbs.commit()
    ocr = respx.post("http://ocr.test:8080/v1/chat/completions").mock(return_value=httpx.Response(200, json={"choices": [{"message": {
        "content": "<table><tr><td>1</td><td>حفر للاساسات</td><td>م3</td><td>1,200</td></tr></table>"}}]}))
    seen: list = []
    t1["llm"].mock(side_effect=fake_vision(GOOD_PAGE, seen))
    rid, token = await post_pdf(client, t1, scanned_pdf())
    done = await finish_with_answers(client, t1, rid, token, [])
    assert done["status"] == "completed" and ocr.call_count == 1
    assert "image_url" not in json.dumps(seen[0]) and "<table>" in json.dumps(seen[0], ensure_ascii=False)  # the model saw the OCR text, not the image
    assert any("OCR model" in w["message"] for w in done["output"]["warnings"])


def test_scan_settings_are_validated():
    from app.services import settings as svc
    assert svc.validate("scan.reader", "ocr_service") == "ocr_service"
    for key, bad in (("scan.reader", "magic"), ("scan.ocr_url", "ocr.local:8080"), ("scan.min_confidence", 0), ("scan.min_confidence", 1.5)):
        with pytest.raises(svc.SettingError):
            svc.validate(key, bad)
    assert svc.validate("scan.ocr_url", None) is None and svc.validate("scan.min_confidence", 0.7) == 0.7


async def test_the_page_count_is_shown_while_scanned_pages_are_still_being_read(client, dbs, t1, monkeypatch):
    from app.agents.context import AgentContext
    seen = []
    orig = AgentContext.publish_partial

    async def spy(self, output):
        seen.append(output["answer"])
        await orig(self, output)
    monkeypatch.setattr(AgentContext, "publish_partial", spy)
    pages = iter([GOOD_PAGE, GOOD_PAGE])
    t1["llm"].mock(side_effect=lambda req: completion({"content": json.dumps(next(pages))}))
    rid, token = await post_pdf(client, t1, scanned_pdf(pages=2))
    done = await finish_with_answers(client, t1, rid, token, [])
    assert done["status"] == "completed" and seen == ["Reading pages: 1 of 2 done."]  # the last page is the final result, not a partial
