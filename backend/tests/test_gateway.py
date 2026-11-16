import httpx
import pytest
import respx

from app.erp import gateway
from app.erp.errors import ErpError, ErpUnreachable, PolicyError
from app.erp.gateway import ErpGateway, Target
from app.erp.policy import Caller

T = Target("http://erp.test", "site1.local")
BASE = "http://erp.test"


@pytest.fixture(autouse=True)
def _reset():
    gateway.set_target(T)
    yield
    gateway._clients.clear()


@respx.mock
async def test_reads_use_get_only_and_the_users_sid():
    route = respx.get(f"{BASE}/api/resource/Project").mock(return_value=httpx.Response(200, json={"data": [{"name": "P1"}]}))
    gw = ErpGateway("SID-A", Caller.AGENT_TOOL, T)
    assert await gw.get_list("Project", limit=5) == [{"name": "P1"}]
    req = route.calls.last.request
    assert req.headers["cookie"] == "sid=SID-A" and req.headers["host"] == "site1.local"
    assert all(c.request.method == "GET" for c in respx.calls)


@respx.mock
async def test_shared_client_never_leaks_a_sid_between_users():
    respx.get(f"{BASE}/api/resource/Project").mock(return_value=httpx.Response(
        200, json={"data": []}, headers={"set-cookie": "sid=LEAK; Path=/"}))
    await ErpGateway("SID-A", Caller.AGENT_TOOL, T).get_list("Project")
    await ErpGateway("SID-B", Caller.AGENT_TOOL, T).get_list("Project")
    assert respx.calls[1].request.headers["cookie"] == "sid=SID-B"


@respx.mock
async def test_agent_tool_write_is_refused_with_zero_requests():
    gw = ErpGateway("S", Caller.AGENT_TOOL, T)
    for coro in (gw.insert_draft({"doctype": "ToDo"}), gw.update_draft("ToDo", "x", {"a": 1}, None), gw.call_method("insert_draft")):
        with pytest.raises(PolicyError):
            await coro
    assert len(respx.calls) == 0


@respx.mock
async def test_executor_inserts_draft_and_blocks_submitted_payload():
    route = respx.post(f"{BASE}/api/resource/ToDo").mock(return_value=httpx.Response(200, json={"data": {"name": "TD-1"}}))
    gw = ErpGateway("S", Caller.EXECUTOR, T)
    assert (await gw.insert_draft({"doctype": "ToDo", "description": "x"}))["name"] == "TD-1"
    with pytest.raises(PolicyError):
        await gw.insert_draft({"doctype": "Sales Invoice", "docstatus": 1})
    assert route.call_count == 1


@respx.mock
async def test_update_draft_drift_and_submitted_checks():
    respx.get(f"{BASE}/api/resource/ToDo/x").mock(return_value=httpx.Response(200, json={"data": {"docstatus": 0, "modified": "2026-01-02"}}))
    put = respx.put(f"{BASE}/api/resource/ToDo/x").mock(return_value=httpx.Response(200, json={"data": {"name": "x"}}))
    gw = ErpGateway("S", Caller.EXECUTOR, T)
    with pytest.raises(ErpError) as e:
        await gw.update_draft("ToDo", "x", {"status": "Closed"}, base_modified="2026-01-01")
    assert e.value.status == 409 and put.call_count == 0
    await gw.update_draft("ToDo", "x", {"status": "Closed"}, base_modified="2026-01-02")
    assert put.call_count == 1
    respx.get(f"{BASE}/api/resource/ToDo/y").mock(return_value=httpx.Response(200, json={"data": {"docstatus": 1}}))
    with pytest.raises(ErpError):
        await gw.update_draft("ToDo", "y", {}, None)


@respx.mock
async def test_error_mapping_and_unreachable():
    respx.get(f"{BASE}/api/resource/A").mock(return_value=httpx.Response(
        403, json={"exc_type": "PermissionError", "_server_messages": '["{\\"message\\": \\"<b>No</b> permission\\"}"]'}))
    with pytest.raises(ErpError) as e:
        await ErpGateway("S", Caller.AGENT_TOOL, T).get_list("A")
    assert (e.value.type, e.value.status, e.value.message) == ("PermissionError", 403, "No permission")
    respx.get(f"{BASE}/api/resource/B").mock(side_effect=httpx.ConnectError("x"))
    with pytest.raises(ErpUnreachable):
        await ErpGateway("S", Caller.AGENT_TOOL, T).get_list("B")


@respx.mock
async def test_login_hides_whether_account_exists_and_keeps_no_cookie():
    respx.post(f"{BASE}/api/method/login").mock(return_value=httpx.Response(401, json={"message": "Incorrect password"}))
    with pytest.raises(ErpError) as e:
        await gateway.login("a@b.c", "bad", T)
    assert e.value.message == "Wrong username or password" and e.value.status == 401
    respx.post(f"{BASE}/api/method/login").mock(return_value=httpx.Response(
        200, json={"full_name": "A B"}, headers={"set-cookie": "sid=GOOD; Path=/"}))
    assert await gateway.login("a@b.c", "ok", T) == ("GOOD", "A B")
