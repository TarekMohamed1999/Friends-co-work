"""Sign in with ERPNext credentials (flow 5.1). The password passes through once and is never stored."""

import hashlib

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_session, current_user, err, now
from app.core.config import get_config
from app.core.db import get_db
from app.erp import gateway
from app.erp.errors import ErpError
from app.models import AgentGrant, DepartmentMember, User
from app.services import audit, proposals, sessions
from app.services import settings as settings_svc
from app.services.ratelimit import hit

router = APIRouter(prefix="/api/v1")
LANGUAGES = ("en", "ar")


class LoginBody(BaseModel):
    usr: str
    pwd: str


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _me(db: AsyncSession, user: User) -> dict:
    members = (await db.execute(select(DepartmentMember).where(DepartmentMember.user_id == user.id))).scalars().all()
    grants = (await db.execute(select(AgentGrant).where(AgentGrant.user_id == user.id))).scalars().all()
    return {
        "id": str(user.id), "erp_user": user.erp_user, "full_name": user.full_name, "language": user.language,
        "is_admin": user.is_admin, "has_access": bool(user.is_admin or members or grants),
        "pending_proposals": await proposals.pending_count(db, user),
    }


@router.post("/auth/login")
async def login(body: LoginBody, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    cfg, ip = get_config(), _ip(request)
    who = hashlib.sha256(body.usr.strip().lower().encode()).hexdigest()[:24]
    ok_ip = await hit(f"login:ip:{ip}", cfg.login_attempts, cfg.login_window_seconds)
    ok_user = await hit(f"login:user:{who}", cfg.login_attempts, cfg.login_window_seconds)
    if not (ok_ip and ok_user):
        raise err(429, "RateLimited", "Too many sign-in attempts. Try again in a few minutes.")
    target = await gateway.current_target(db)
    try:
        sid, full_name = await gateway.login(body.usr.strip(), body.pwd, target)
        info = await gateway.session_info(sid, target)
    except ErpError as e:
        if e.status == 401:
            audit.record(db, "login_failed", object_type="user", object_id=who, ip=ip)
            await db.commit()
        raise err(e.status, e.type, e.message) from None
    erp_user = info["user"]
    user = (await db.execute(select(User).where(User.erp_user == erp_user))).scalar_one_or_none()
    if user is None:
        user = User(erp_user=erp_user, is_active=True, is_admin=False, language="")
        db.add(user)
        await db.flush()  # the audit rows below reference it
    if not user.is_active:
        await gateway.logout(sid, target)
        audit.record(db, "login_failed", user.id, "user", user.id, after={"reason": "disabled"}, ip=ip)
        await db.commit()
        raise err(403, "AccountDisabled", "Your account is disabled. Contact the administrator.")
    user.full_name = info["full_name"] or full_name
    if not user.language or user.language not in LANGUAGES:
        user.language = info["language"] if info["language"] in LANGUAGES else "en"
    user.last_login_at = now()
    await db.flush()
    audit.record(db, "login", user.id, "user", user.id, ip=ip)
    idle = int(await settings_svc.get(db, "session.idle_hours")) * 3600
    s = await sessions.create(str(user.id), erp_user, sid, target.epoch, idle)
    await db.commit()
    response.set_cookie(cfg.session_cookie, s.token, httponly=True, secure=cfg.cookie_secure, samesite="lax", path="/")
    return {"csrf": s.csrf, "user": await _me(db, user)}


@router.post("/auth/logout")
async def logout(response: Response, s: sessions.Session = Depends(current_session), db: AsyncSession = Depends(get_db)):
    await gateway.logout(s.sid, await gateway.current_target(db))
    await sessions.delete(s)
    audit.record(db, "logout", s.user_id)
    await db.commit()
    response.delete_cookie(get_config().session_cookie, path="/")
    return {"ok": True}


@router.get("/me")
async def me(user: User = Depends(current_user), s: sessions.Session = Depends(current_session), db: AsyncSession = Depends(get_db)):
    return {**await _me(db, user), "csrf": s.csrf}
