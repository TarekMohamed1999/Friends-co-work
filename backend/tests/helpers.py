import httpx
import respx
from sqlalchemy import select

from app.models import User

ERP = "http://erp.test"


def mock_erp_user(email: str, lang: str = "en"):
    """Register ERP responses for logging in as `email` (call inside @respx.mock)."""
    respx.post(f"{ERP}/api/method/login").mock(return_value=httpx.Response(
        200, json={"full_name": email}, headers={"set-cookie": f"sid=SID-{email}; Path=/"}))
    respx.get(f"{ERP}/api/method/frappe.auth.get_logged_user").mock(return_value=httpx.Response(200, json={"message": email}))
    respx.get(f"{ERP}/api/resource/User/{email}").mock(return_value=httpx.Response(
        200, json={"data": {"full_name": email.split("@")[0].title(), "language": lang, "enabled": 1}}))
    respx.get(f"{ERP}/api/method/logout").mock(return_value=httpx.Response(200, json={}))


async def login(client, dbs, email: str, admin: bool = False) -> dict:
    """Sign in as `email` (new client cookie jar per call is not needed: one user per client)."""
    mock_erp_user(email)
    r = await client.post("/api/v1/auth/login", json={"usr": email, "pwd": "pw"})
    assert r.status_code == 200, r.text
    if admin:
        u = (await dbs.execute(select(User).where(User.erp_user == email))).scalar_one()
        u.is_admin = True
        await dbs.commit()
    return {"X-CW-CSRF": r.json()["csrf"]}


async def make_run_fixture(dbs, kind: str = "openrouter", attested: bool = True):
    """A user, department, agent, connection and queued run, for tests that need a run context."""
    from datetime import datetime, timezone
    from decimal import Decimal

    from app.core.security import encrypt
    from app.llm.context import CallContext
    from app.models import Agent, Department, ModelConnection, Run

    u = User(erp_user="runner@friends.test", full_name="Runner")
    d = Department(slug="platform", name_en="Platform", name_ar="المنصة")
    dbs.add_all([u, d]); await dbs.flush()
    a = Agent(slug="platform.document_check", department_id=d.id, name_en="x", name_ar="x", is_enabled=True)
    c = ModelConnection(name="or", kind=kind, base_url="https://openrouter.test/api/v1", api_key_enc=encrypt("sk-test-1234"),
                        key_last4="1234", zdr_attested_at=datetime.now(timezone.utc) if attested else None)
    dbs.add_all([a, c]); await dbs.flush()
    r = Run(agent_id=a.id, department_id=d.id, user_id=u.id)
    dbs.add(r); await dbs.commit()
    ctx = CallContext(run_id=r.id, agent_id=a.id, user_id=u.id, department_id=d.id, connection_id=c.id, run_cost_cap_usd=Decimal("0.50"))
    return u, d, a, c, r, ctx
