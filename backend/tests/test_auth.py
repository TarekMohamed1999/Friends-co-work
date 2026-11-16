import httpx
import respx
from sqlalchemy import select

from app.core import redis as cwredis
from app.models import AuditEvent, User

ERP = "http://erp.test"


def mock_erp_login(sid="SID1", email="amr@friends.test", ok=True, enabled=1, lang="ar"):
    if ok:
        respx.post(f"{ERP}/api/method/login").mock(return_value=httpx.Response(
            200, json={"full_name": "Amr"}, headers={"set-cookie": f"sid={sid}; Path=/"}))
    else:
        respx.post(f"{ERP}/api/method/login").mock(return_value=httpx.Response(401, json={"message": "Incorrect"}))
    respx.get(f"{ERP}/api/method/frappe.auth.get_logged_user").mock(return_value=httpx.Response(200, json={"message": email}))
    respx.get(f"{ERP}/api/resource/User/{email}").mock(return_value=httpx.Response(
        200, json={"data": {"full_name": "Amr A", "language": lang, "enabled": enabled}}))
    respx.get(f"{ERP}/api/method/logout").mock(return_value=httpx.Response(200, json={}))


@respx.mock
async def test_login_creates_user_session_and_no_access_state(client, dbs):
    mock_erp_login()
    r = await client.post("/api/v1/auth/login", json={"usr": "amr@friends.test", "pwd": "secret-pw"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["has_access"] is False and body["user"]["language"] == "ar" and body["csrf"]
    cookie = r.cookies.get("cw_session")
    assert cookie and "set-cookie" in r.headers and "httponly" in r.headers["set-cookie"].lower()
    # nothing stored in plaintext: the sid and password are not in Redis or the database
    redis = cwredis.redis()
    raw = b"".join([await redis.get(k) async for k in redis.scan_iter(match="sess:*")])
    assert b"SID1" not in raw and b"secret-pw" not in raw
    assert (await dbs.execute(select(User).where(User.erp_user == "amr@friends.test"))).scalar_one().last_login_at
    assert "login" in [e.event for e in (await dbs.execute(select(AuditEvent))).scalars()]
    assert (await client.get("/api/v1/me")).json()["erp_user"] == "amr@friends.test"


@respx.mock
async def test_wrong_credentials_401_and_audited(client, dbs):
    mock_erp_login(ok=False)
    r = await client.post("/api/v1/auth/login", json={"usr": "x@y.z", "pwd": "bad"})
    assert r.status_code == 401 and r.json()["detail"]["message"] == "Wrong username or password"
    assert "login_failed" in [e.event for e in (await dbs.execute(select(AuditEvent))).scalars()]
    assert (await client.get("/api/v1/me")).status_code == 401


@respx.mock
async def test_sixth_attempt_is_429_even_before_asking_the_erp(client):
    mock_erp_login(ok=False)
    codes = [(await client.post("/api/v1/auth/login", json={"usr": "a@b.c", "pwd": "x"})).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    other_user = await client.post("/api/v1/auth/login", json={"usr": "other@b.c", "pwd": "x"})
    assert other_user.status_code == 429  # same IP is over its limit too


@respx.mock
async def test_csrf_required_on_post_and_logout_revokes(client):
    mock_erp_login()
    csrf = (await client.post("/api/v1/auth/login", json={"usr": "amr@friends.test", "pwd": "p"})).json()["csrf"]
    assert (await client.post("/api/v1/auth/logout")).status_code == 403
    assert (await client.post("/api/v1/auth/logout", headers={"X-CW-CSRF": "wrong"})).status_code == 403
    assert (await client.post("/api/v1/auth/logout", headers={"X-CW-CSRF": csrf})).status_code == 200
    assert (await client.get("/api/v1/me")).status_code == 401


@respx.mock
async def test_disabled_user_cannot_sign_in_and_existing_session_dies(client, dbs):
    mock_erp_login()
    await client.post("/api/v1/auth/login", json={"usr": "amr@friends.test", "pwd": "p"})
    user = (await dbs.execute(select(User))).scalar_one()
    user.is_active = False
    await dbs.commit()
    assert (await client.get("/api/v1/me")).status_code == 401
    await cwredis.redis().flushdb()
    r = await client.post("/api/v1/auth/login", json={"usr": "amr@friends.test", "pwd": "p"})
    assert r.status_code == 403 and r.json()["detail"]["type"] == "AccountDisabled"


@respx.mock
async def test_epoch_change_invalidates_sessions(client, dbs):
    from app.services import settings as svc
    mock_erp_login()
    await client.post("/api/v1/auth/login", json={"usr": "amr@friends.test", "pwd": "p"})
    assert (await client.get("/api/v1/me")).status_code == 200
    await svc.put(dbs, "erp.epoch", 2)
    await dbs.commit()
    assert (await client.get("/api/v1/me")).status_code == 401


async def test_unsigned_request_is_401(client):
    assert (await client.get("/api/v1/me")).status_code == 401
