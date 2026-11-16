from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import respx
from sqlalchemy import select

from app.models import AuditEvent, Feedback, LlmCall, ProposedAction, Run, RunFile, RunPlanItem, ToolCall
from app.services import retention
from tests.helpers import login, make_run_fixture


async def old_run(dbs, days):
    """A run `days` old with payload in every place a payload can live, plus a file on disk."""
    u, d, a, conn, run, ctx = await make_run_fixture(dbs)
    run.created_at = datetime.now(timezone.utc) - timedelta(days=days)
    run.input_fields, run.output, run.summary, run.cost_usd, run.status = {"q": "secret"}, {"answer": "secret"}, "secret", Decimal("0.01"), "completed"
    dbs.add_all([
        LlmCall(run_id=run.id, seq=1, model_id="m", request_body={"messages": "secret"}, response_body={"x": "secret"}, cost_usd=Decimal("0.01"), zdr_enforced=True),
        ToolCall(run_id=run.id, tool_name="t", kind="read", args={"a": "secret"}, result={"r": "secret"}),
        RunPlanItem(run_id=run.id, seq=1, title="secret", note="secret"),
        ProposedAction(run_id=run.id, user_id=u.id, agent_id=a.id, action="insert_draft", target_doctype="ToDo", payload={"d": "secret"},
                       status="pending", expires_at=datetime.now(timezone.utc) + timedelta(days=1)),
    ])
    await dbs.commit()
    return u, run.id


async def test_purge_nulls_payload_and_keeps_metadata(dbs, tmp_path):
    u, rid = await old_run(dbs, 10)
    f = tmp_path / "doc.csv"
    f.write_text("secret")
    dbs.add(RunFile(run_id=rid, filename="doc.csv", mime="text/csv", size_bytes=6, sha256="x", storage_path=str(f)))
    dbs.add(Feedback(run_id=rid, user_id=u.id, verdict="incorrect"))
    await dbs.commit()

    counts = await retention.purge(dbs)
    dbs.expire_all()

    run = await dbs.get(Run, rid)
    assert run.input_fields is None and run.output is None and run.summary == ""
    assert run.cost_usd == Decimal("0.010000") and run.status == "completed"  # metadata stays
    call = (await dbs.execute(select(LlmCall))).scalar_one()
    assert call.request_body is None and call.response_body is None and call.zdr_enforced and call.cost_usd == Decimal("0.010000")
    tc = (await dbs.execute(select(ToolCall))).scalar_one()
    assert tc.args is None and tc.result is None
    assert (await dbs.execute(select(RunPlanItem))).scalar_one().title == ""
    assert (await dbs.execute(select(ProposedAction))).scalar_one().payload is None
    rf = (await dbs.execute(select(RunFile))).scalar_one()
    assert rf.purged_at is not None and rf.filename is None and not f.exists()
    assert (await dbs.execute(select(Feedback))).scalar_one().verdict == "incorrect"
    ev = (await dbs.execute(select(AuditEvent).where(AuditEvent.event == "purge_completed"))).scalar_one()
    assert ev.after["files"] == 1 and counts["runs"] == 1


async def test_purge_leaves_recent_runs_alone(dbs):
    _, rid = await old_run(dbs, 1)
    await retention.purge(dbs)
    dbs.expire_all()
    assert (await dbs.get(Run, rid)).output == {"answer": "secret"}
    assert (await dbs.execute(select(LlmCall))).scalar_one().request_body is not None


async def test_runs_past_the_metadata_window_are_deleted(dbs):
    _, rid = await old_run(dbs, 400)
    await retention.purge(dbs)
    dbs.expire_all()
    assert await dbs.get(Run, rid) is None
    assert (await dbs.execute(select(ProposedAction))).first() is None


@respx.mock
async def test_audit_endpoints_are_admin_only_and_show_ai_calls(client, dbs):
    u, rid = await old_run(dbs, 0)
    h = await login(client, dbs, "worker@friends.test")
    for path in ("/audit/runs", f"/audit/runs/{rid}/calls", "/audit/events", "/quality"):
        assert (await client.get(f"/api/v1/admin{path}")).status_code == 403
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as adm:
        await login(adm, dbs, "boss@friends.test", admin=True)
        runs = (await adm.get("/api/v1/admin/audit/runs?agent=platform.document_check")).json()
        assert runs[0]["id"] == str(rid) and runs[0]["zdr_enforced"] is True
        calls = (await adm.get(f"/api/v1/admin/audit/runs/{rid}/calls")).json()
        assert calls[0]["request"] == {"messages": "secret"} and calls[0]["purged"] is False
        await retention.purge(dbs, datetime.now(timezone.utc) + timedelta(days=30))
        assert (await adm.get(f"/api/v1/admin/audit/runs/{rid}/calls")).json()[0]["purged"] is True
        events = (await adm.get("/api/v1/admin/audit/events?event=purge_completed")).json()
        assert len(events) == 1 and events[0]["after"]["llm_calls"] == 1
        assert (await adm.get("/api/v1/admin/audit/runs/not-a-uuid/calls")).status_code == 404


@respx.mock
async def test_feedback_feeds_the_quality_report(client, dbs):
    u, rid = await old_run(dbs, 0)
    # the runner is the fixture's user: sign in as them by erp_user
    h = await login(client, dbs, "runner@friends.test")
    assert (await client.post(f"/api/v1/runs/{rid}/feedback", headers=h, json={"verdict": "nonsense"})).status_code == 422
    assert (await client.post(f"/api/v1/runs/{rid}/feedback", headers=h, json={"verdict": "hallucination", "note": "invented a quantity", "call_seq": 1})).status_code == 201
    assert (await client.post(f"/api/v1/runs/{rid}/feedback", headers=h, json={"verdict": "correct", "call_seq": 9})).status_code == 404
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as other:
        o = await login(other, dbs, "other@friends.test")
        assert (await other.post(f"/api/v1/runs/{rid}/feedback", headers=o, json={"verdict": "correct"})).status_code == 404
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client._transport.app), base_url="http://cw.test") as adm:
        await login(adm, dbs, "boss@friends.test", admin=True)
        (row,) = (await adm.get("/api/v1/admin/quality")).json()["rows"]
        assert row["agent"] == "platform.document_check" and row["runs"] == 1 and row["flagged"] == 1 and row["flag_rate"] == 1.0
        listed = (await adm.get("/api/v1/admin/audit/runs")).json()[0]
        assert listed["feedback"] == ["hallucination"]
