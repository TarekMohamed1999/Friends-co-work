"""The Inventory (M-70): upload, typed documents, indexing by the hidden indexer agent with embeddings through the gateway, vector search, permissions."""

import uuid

import httpx
import pytest
import respx
from sqlalchemy import select

from app.models import Agent, Department, DepartmentMember, InventoryChunk, InventoryDocument, InventoryPrice, LlmCall, Run, User
from app.services import inventory as inv
from app.services import runs
from tests.helpers import login
from tests.helpers_inventory import EMB, embeddings_handler, fake_vec
from tests.test_runs import _setup

PRICES = b"Item,Unit,Price\nCement bag,Bag,95\nSand,Ton,300\nPlywood 12mm,Sheet,850\n,Ton,10\nBad row,Ton,abc\n"
PRICES_AR = "البيان,الوحدة,السعر\nأسمنت بورتلاندي,كيس,95\nرمل,طن,300\n".encode()


@pytest.fixture
async def invt(client, dbs, monkeypatch):
    with respx.mock:
        s = await _setup(client, dbs, monkeypatch)
        dept = (await dbs.execute(select(Department).where(Department.slug == "tender"))).scalar_one()
        dbs.add(DepartmentMember(user_id=s["user"].id, department_id=dept.id))
        a = (await dbs.execute(select(Agent).where(Agent.slug == "tender.indexer"))).scalar_one()
        a.is_enabled, a.connection_id, a.model_id = True, s["agent"].connection_id, "a/vision"
        await dbs.commit()
        s["dept"] = dept
        s["emb"] = respx.post(EMB).mock(side_effect=embeddings_handler)
        yield s


async def upload(client, s, name="prices.csv", data=PRICES, doc_type="price_list", **form):
    return await client.post("/api/v1/departments/tender/inventory", headers=s["csrf"], data={"doc_type": doc_type, "title": "Supplier A, Nov 2026", **form},
                             files={"file": (name, data, "application/octet-stream")})


async def index(client, s, name="prices.csv", data=PRICES, doc_type="price_list", **form):
    r = await upload(client, s, name, data, doc_type, **form)
    assert r.status_code == 202, r.text
    (_, (rid, token)), = s["jobs"]
    s["jobs"].clear()
    await runs.execute(uuid.UUID(rid), token)
    return r.json()["id"], rid


def test_a_table_is_chunked_with_its_header_and_text_in_overlapping_pieces():
    rows = [(1, ["Item", "Unit", "Price"]), (2, ["Cement", "Bag", 95]), (3, ["Sand", "Ton", 300])]
    (c,) = inv.sheet_chunks("Prices", rows)
    assert c.startswith("Prices | columns: Item | Unit | Price") and "Cement | Bag | 95" in c
    big = [(i, ["Item " * 20, "Unit", i]) for i in range(2, 80)]
    chunks = inv.sheet_chunks("P", [(1, ["Item", "Unit", "Price"])] + big)
    assert len(chunks) > 1 and all("columns: Item | Unit | Price" in x and len(x) <= inv.CHUNK + 200 for x in chunks)
    long = " ".join(f"جملة رقم {i} عن أعمال الخرسانة." for i in range(200))
    pieces = inv.text_chunks(long)
    assert len(pieces) > 3 and all(len(p) <= inv.CHUNK + 5 for p in pieces)


def test_price_columns_are_found_by_their_words_in_english_and_arabic_and_bad_rows_are_counted():
    en = [(1, ["Item", "Unit", "Price"]), (2, ["Cement", "Bag", 95]), (3, ["", "Ton", 10]), (4, ["Bad", "Ton", "abc"]), (5, ["Zero", "Ton", 0])]
    m = inv.guess_columns(en)
    assert m == {"header_index": 0, "item_col": 0, "unit_col": 1, "rate_col": 2}
    rows, bad = inv.parse_price_rows(en, m)
    assert [r["item_name"] for r in rows] == ["Cement"] and bad == 3
    assert inv.guess_columns([(1, ["البيان", "الوحدة", "السعر"]), (2, ["رمل", "طن", 300])]) == {"header_index": 0, "item_col": 0, "unit_col": 1, "rate_col": 2}
    assert inv.guess_columns([(1, ["a", "b"]), (2, [1, 2])]) is None


async def test_upload_index_and_list_a_price_list_with_embeddings_through_the_gateway(client, dbs, invt):
    doc_id, rid = await index(client, invt)
    doc = await dbs.get(InventoryDocument, uuid.UUID(doc_id))
    await dbs.refresh(doc)
    assert doc.status == "ready" and doc.chunk_count == 1 and doc.price_rows == 3 and doc.index_model == "openai/text-embedding-3-small"
    prices = (await dbs.execute(select(InventoryPrice).where(InventoryPrice.document_id == doc.id))).scalars().all()
    assert sorted(p.item_name for p in prices) == ["Cement bag", "Plywood 12mm", "Sand"]
    assert [len(p.embedding or []) for p in prices] == [1536, 1536, 1536]
    assert (doc.meta or {}).get("bad_rows") == 2
    calls = (await dbs.execute(select(LlmCall).where(LlmCall.run_id == uuid.UUID(rid)))).scalars().all()
    assert len(calls) == 2 and all(c.model_id == "openai/text-embedding-3-small" for c in calls)  # the passages, then the price rows: through the gateway, recorded
    assert "1536 numbers" in str(calls[0].response_body["data"])  # the vectors themselves are not kept in the call log
    run = await dbs.get(Run, uuid.UUID(rid))
    await dbs.refresh(run)
    assert run.status == "completed" and run.cost_usd > 0
    lst = (await client.get("/api/v1/departments/tender/inventory")).json()
    assert lst["counts"] == {"price_list": 1} and lst["documents"][0]["status"] == "ready" and lst["documents"][0]["price_rows"] == 3
    det = (await client.get(f"/api/v1/inventory/{doc_id}")).json()
    assert det["price_preview"][0]["item"] and "columns: Item | Unit | Price" in det["preview"][0]


async def test_an_arabic_price_list_is_read_too(client, dbs, invt):
    doc_id, _ = await index(client, invt, "قائمة.csv", PRICES_AR)
    rows = (await dbs.execute(select(InventoryPrice).where(InventoryPrice.document_id == uuid.UUID(doc_id)))).scalars().all()
    assert sorted(r.item_name for r in rows) == ["أسمنت بورتلاندي", "رمل"]


async def test_a_pdf_with_no_text_is_marked_not_indexed_with_a_plain_reason(client, dbs, invt, tmp_path):
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(100, 100)
    p = tmp_path / "scan.pdf"
    w.write(p)
    doc_id, _ = await index(client, invt, "scan.pdf", p.read_bytes(), "specification")
    doc = await dbs.get(InventoryDocument, uuid.UUID(doc_id))
    await dbs.refresh(doc)
    assert doc.status == "failed" and "scan" in doc.error


async def test_a_scanned_pdf_is_read_page_by_page_by_a_vision_model_then_indexed(client, dbs, invt, tmp_path):
    import json

    from pypdf import PdfWriter

    from tests.test_runs import LLM, completion
    w = PdfWriter()
    w.add_blank_page(100, 100)
    w.add_blank_page(100, 100)
    p = tmp_path / "scan.pdf"
    w.write(p)
    pages = iter(["Concrete C30 | m3 | 3549 EGP. Quotation valid for thirty days from the date shown on the page.", "Terms of payment: thirty days after delivery of the materials to site."])
    llm = respx.post(LLM).mock(side_effect=lambda req: completion({"content": json.dumps({"text": next(pages)})}))
    doc_id, _ = await index(client, invt, "scan.pdf", p.read_bytes(), "specification")
    doc = await dbs.get(InventoryDocument, uuid.UUID(doc_id))
    await dbs.refresh(doc)
    assert doc.status == "ready" and doc.chunk_count >= 1 and llm.call_count == 2  # one call per page, with the image
    assert "image_url" in llm.calls[0].request.content.decode()


async def test_vector_search_is_by_meaning_inside_the_department_and_skips_disabled_documents(client, dbs, invt):
    doc_id, _ = await index(client, invt, "spec.csv", b"Topic,Note\nConcrete foundations,use 300 kg cement per cubic meter\nPaint facade,three coats plastic paint\n", doc_type="specification")
    other = (await dbs.execute(select(Department).where(Department.slug == "finance"))).scalar_one()
    stray = InventoryDocument(department_id=other.id, doc_type="other", title="other dept", status="ready")
    dbs.add(stray)
    await dbs.flush()
    dbs.add(InventoryChunk(document_id=stray.id, seq=1, text="concrete foundations cement", embedding=fake_vec("concrete foundations cement"), model="m"))
    await dbs.commit()
    hits = await inv.search_chunks(dbs, invt["dept"].id, fake_vec("concrete foundations cement"), limit=5)
    assert hits and "Concrete foundations" in hits[0]["text"] and all(h["title"] != "other dept" for h in hits)  # another department's documents are not found
    assert hits[0]["score"] > 0.3 and hits[0]["doc_type"] == "specification"
    assert await inv.search_chunks(dbs, invt["dept"].id, fake_vec("concrete"), doc_types=["price_list"]) == []  # filtered by type
    await client.patch(f"/api/v1/inventory/{doc_id}", headers=invt["csrf"], json={"enabled": False})
    assert await inv.search_chunks(dbs, invt["dept"].id, fake_vec("concrete foundations cement")) == []  # a disabled document is not found


async def test_only_the_uploader_or_an_admin_changes_or_deletes_and_other_departments_see_nothing(client, dbs, invt):
    doc_id, _ = await index(client, invt)
    # a colleague of the same department may read but not delete
    colleague = User(erp_user="c@friends.test", full_name="Colleague")
    dbs.add(colleague)
    await dbs.flush()
    dbs.add(DepartmentMember(user_id=colleague.id, department_id=invt["dept"].id))
    await dbs.commit()
    await login(client, dbs, "c@friends.test")
    csrf = (await client.get("/api/v1/me")).json().get("csrf") if False else None  # noqa: F841
    assert (await client.get(f"/api/v1/inventory/{doc_id}")).status_code == 200
    me = await login(client, dbs, "c@friends.test")
    assert (await client.delete(f"/api/v1/inventory/{doc_id}", headers=me)).status_code == 403
    assert (await client.patch(f"/api/v1/inventory/{doc_id}", headers=me, json={"enabled": False})).status_code == 403
    # a user of no department
    outsider = User(erp_user="o@friends.test", full_name="Outsider")
    dbs.add(outsider)
    await dbs.commit()
    out = await login(client, dbs, "o@friends.test")
    assert (await client.get(f"/api/v1/inventory/{doc_id}")).status_code == 404 and (await client.get("/api/v1/departments/tender/inventory")).status_code == 403
    assert (await client.delete(f"/api/v1/inventory/{doc_id}", headers=out)).status_code == 404
    # the uploader deletes: the document, its passages and rows are gone
    mine = await login(client, dbs, "worker@friends.test")
    assert (await client.delete(f"/api/v1/inventory/{doc_id}", headers=mine)).status_code == 200
    assert (await dbs.execute(select(InventoryChunk))).scalars().all() == [] and (await dbs.execute(select(InventoryPrice))).scalars().all() == []


async def test_upload_needs_a_type_a_file_and_a_switched_on_indexer(client, dbs, invt):
    assert (await upload(client, invt, doc_type="nonsense")).status_code == 422
    assert (await upload(client, invt, doc_type="approved_breakdown")).status_code == 422  # only an approved push makes those
    a = (await dbs.execute(select(Agent).where(Agent.slug == "tender.indexer"))).scalar_one()
    a.is_enabled = False
    await dbs.commit()
    r = await upload(client, invt)
    assert r.status_code == 409 and r.json()["detail"]["type"] == "InventoryOff"
    assert (await dbs.execute(select(InventoryDocument))).scalars().all() == []  # nothing is left behind


async def test_the_indexer_has_no_card_and_cannot_be_started_by_a_user(client, dbs, invt):
    page = (await client.get("/api/v1/departments/tender")).json()
    assert "tender.indexer" not in [a["slug"] for a in page["agents"]]
    r = await client.post("/api/v1/agents/tender.indexer/runs", headers=invt["csrf"], data={"document_id": str(uuid.uuid4())})
    assert r.status_code in (403, 404)
