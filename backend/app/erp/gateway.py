"""ERP gateway: every call runs as the signed-in user (their sid). Ported from contracting-hub erp.py.

Reads may be made by any agent tool. Writes need Caller.EXECUTOR (see policy.py).
The sid is never logged or returned; one shared client keeps no cookies.
"""

import json
import logging
import re
import time
from dataclasses import dataclass
from html import unescape
from http.cookiejar import CookieJar
from typing import Any

import httpx

from app.core.config import get_config
from app.erp import policy
from app.erp.errors import ErpError, ErpUnreachable
from app.erp.policy import Caller

for _name in ("httpcore", "hpack"):  # raw headers incl. Set-Cookie: sid=... are logged at DEBUG
    logging.getLogger(_name).setLevel(logging.WARNING)

_TAGS = re.compile(r"<[^>]+>")
_STATUS_BY_TYPE = {
    "SessionExpired": 401, "AuthenticationError": 401, "CSRFTokenError": 401, "PermissionError": 403,
    "DoesNotExistError": 404, "TimestampMismatchError": 409, "ValidationError": 422,
    "MandatoryError": 422, "LinkValidationError": 422,
}
_NET_ERRORS = (httpx.ConnectError, httpx.TimeoutException, httpx.RemoteProtocolError)


class _NoCookies(CookieJar):
    """Shared by every user: it must never remember a cookie, or one user's sid could ride
    along on another user's request. Each call sends its own sid explicitly."""

    def set_cookie(self, cookie):
        pass

    def extract_cookies(self, response, request):
        pass


@dataclass(frozen=True)
class Target:
    base_url: str
    host_header: str | None = None
    verify_tls: bool = True
    epoch: int = 1


_target: Target | None = None
_clients: dict[Target, httpx.AsyncClient] = {}
_cached_at = 0.0
_TTL = 30.0


def set_target(target: Target | None) -> None:
    """Used by the settings service after a change, and by tests."""
    global _target, _cached_at
    _target, _cached_at = target, time.monotonic() if target else 0.0


def bootstrap_target() -> Target:
    cfg = get_config()
    return Target(cfg.bootstrap_erp_url, cfg.bootstrap_erp_host or None)


async def current_target(db=None) -> Target:
    """Settings-table target (cached 30 s), falling back to the bootstrap env values."""
    global _target, _cached_at
    if _target is not None and time.monotonic() - _cached_at < _TTL:
        return _target
    if db is not None:
        from app.services import settings as svc
        url = await svc.get(db, "erp.base_url")
        if url:
            _target = Target(url, await svc.get(db, "erp.host_header"), bool(await svc.get(db, "erp.verify_tls")),
                             int(await svc.get(db, "erp.epoch")))
        else:
            _target = Target(**{**bootstrap_target().__dict__, "epoch": int(await svc.get(db, "erp.epoch"))})
        _cached_at = time.monotonic()
        return _target
    return _target or bootstrap_target()


def _client(t: Target) -> httpx.AsyncClient:
    if t not in _clients:
        headers = {"Accept": "application/json"}
        if t.host_header:
            headers["Host"] = t.host_header
        _clients[t] = httpx.AsyncClient(base_url=t.base_url, headers=headers, timeout=30, verify=t.verify_tls,
                                        cookies=_NoCookies())
    return _clients[t]


async def close() -> None:
    for c in _clients.values():
        await c.aclose()
    _clients.clear()


def _as(sid: str) -> dict[str, str]:
    return {"Cookie": f"sid={sid}"}


def _clean(text: str) -> str:
    return unescape(_TAGS.sub("", text)).strip()


def _message_from(payload: dict) -> str:
    raw = payload.get("_server_messages")
    if raw:
        try:
            texts = [(m.get("message", "") if isinstance(m, dict) else str(m)) for m in (json.loads(x) for x in json.loads(raw))]
            text = " ".join(t for t in texts if t)
            if text:
                return _clean(text)
        except (ValueError, TypeError):
            pass
    for key in ("message", "exception", "exc"):
        v = payload.get(key)
        if isinstance(v, str) and v:
            return _clean(v.split(": ", 1)[-1])
    return "ERP request failed"


def _raise_for(response: httpx.Response) -> None:
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    exc_type = payload.get("exc_type") or ""
    if not exc_type and response.status_code in (401, 403):
        exc_type = "PermissionError" if response.status_code == 403 else "AuthenticationError"
    status = _STATUS_BY_TYPE.get(exc_type, 422 if response.status_code == 417 else 502)
    raise ErpError(exc_type or f"HTTP{response.status_code}", _message_from(payload), status)


def _q(params: dict[str, Any]) -> dict[str, str]:
    return {k: (v if isinstance(v, str) else json.dumps(v)) for k, v in params.items() if v is not None}


class ErpGateway:
    """Bound to one user's sid and one caller kind."""

    def __init__(self, sid: str, caller: Caller, target: Target | None = None,
                 read_methods: set[str] | frozenset[str] = frozenset(),
                 write_methods: set[str] | frozenset[str] = frozenset()):
        self._sid, self.caller = sid, caller
        self._target = target or _target or bootstrap_target()
        self._read_allow, self._write_allow = read_methods, write_methods

    async def _send(self, http_method: str, path: str, **kw) -> Any:
        try:
            r = await _client(self._target).request(http_method, path, headers=_as(self._sid), **kw)
        except _NET_ERRORS:
            raise ErpUnreachable() from None
        if r.status_code != 200:
            _raise_for(r)
        return r.json()

    # ---- reads (GET only) -------------------------------------------------
    async def get_list(self, doctype: str, fields=None, filters=None, order_by=None, limit: int = 20):
        policy.check_read("get_list")
        data = await self._send("GET", f"/api/resource/{doctype}", params=_q(
            {"fields": fields or ["name"], "filters": filters, "order_by": order_by, "limit_page_length": limit}))
        return data.get("data", [])

    async def get_doc(self, doctype: str, name: str):
        policy.check_read("get_doc")
        return (await self._send("GET", f"/api/resource/{doctype}/{name}")).get("data")

    async def get_count(self, doctype: str, filters=None) -> int:
        policy.check_read("get_count")
        data = await self._send("GET", "/api/method/frappe.client.get_count", params=_q({"doctype": doctype, "filters": filters}))
        return data.get("message", 0)

    async def get_value(self, doctype: str, fieldname: str, filters=None):
        policy.check_read("get_value")
        data = await self._send("GET", "/api/method/frappe.client.get_value",
                                params=_q({"doctype": doctype, "fieldname": fieldname, "filters": filters}))
        return data.get("message")

    async def get_meta(self, doctype: str):
        policy.check_read("get_meta")
        return (await self._send("GET", "/api/method/frappe.desk.form.load.getdoctype", params={"doctype": doctype})).get("docs")

    async def read_method(self, method: str, **params):
        """GET an allowlisted read method, e.g. contracting.api.external.v1.* (Sprints 2-3)."""
        policy.check_read(method, self._read_allow)
        return (await self._send("GET", f"/api/method/{method}", params=_q(params))).get("message")

    # ---- writes (executor only) ------------------------------------------
    async def insert_draft(self, doc: dict):
        policy.check_write(self.caller, "insert_draft", doc, self._write_allow)
        return (await self._send("POST", f"/api/resource/{doc['doctype']}", json=doc)).get("data")

    async def update_draft(self, doctype: str, name: str, fields: dict, base_modified: str | None):
        policy.check_write(self.caller, "update_draft", fields, self._write_allow)
        current = (await self._send("GET", f"/api/resource/{doctype}/{name}")).get("data") or {}
        if current.get("docstatus") not in (0, None):
            raise ErpError("ChangedSinceProposal", "The document is no longer a draft", 409)
        if base_modified and str(current.get("modified")) != str(base_modified):
            raise ErpError("TimestampMismatchError", "The document changed since the proposal was made", 409)
        return (await self._send("PUT", f"/api/resource/{doctype}/{name}", json=fields)).get("data")

    async def call_method(self, method: str, **args):
        policy.check_write(self.caller, method, args, self._write_allow)
        return (await self._send("POST", f"/api/method/{method}", json=args)).get("message")


# ---- authentication (used by the API, not by agents) ---------------------------
async def login(usr: str, pwd: str, target: Target | None = None) -> tuple[str, str]:
    """Returns (sid, full_name). The password is used once and not kept."""
    t = target or _target or bootstrap_target()
    try:
        r = await _client(t).post("/api/method/login", data={"usr": usr, "pwd": pwd})
    except _NET_ERRORS:
        raise ErpUnreachable() from None
    if r.status_code != 200:
        raise ErpError("AuthenticationError", "Wrong username or password", 401)  # same message whether or not the account exists
    sid = r.cookies.get("sid")
    if not sid or sid == "Guest":
        raise ErpError("AuthenticationError", "Wrong username or password", 401)
    return sid, r.json().get("full_name") or usr


async def session_info(sid: str, target: Target | None = None) -> dict:
    """user, full name and language for a fresh sid."""
    t = target or _target or bootstrap_target()
    gw = ErpGateway(sid, Caller.AUTH, t)
    user = await gw._send("GET", "/api/method/frappe.auth.get_logged_user")
    email = user.get("message")
    doc = (await gw._send("GET", f"/api/resource/User/{email}")).get("data", {})
    return {"user": email, "full_name": doc.get("full_name") or email, "language": doc.get("language") or "en",
            "enabled": bool(doc.get("enabled", 1))}


async def logout(sid: str, target: Target | None = None) -> None:
    t = target or _target or bootstrap_target()
    try:
        await _client(t).get("/api/method/logout", headers=_as(sid))
    except httpx.HTTPError:
        pass  # our session is dropped either way
