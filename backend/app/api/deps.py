from datetime import datetime, timezone

import structlog
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_config
from app.core.db import get_db
from app.core.security import tokens_equal
from app.models import Agent, Department, User
from app.services import authz, sessions
from app.services import settings as settings_svc

SAFE = {"GET", "HEAD", "OPTIONS"}


def err(status: int, type_: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"type": type_, "message": message})


async def current_session(request: Request, db: AsyncSession = Depends(get_db)) -> sessions.Session:
    token = request.cookies.get(get_config().session_cookie)
    idle = int(await settings_svc.get(db, "session.idle_hours")) * 3600
    s = await sessions.get(token, idle)
    if s is None:
        raise err(401, "SessionExpired", "Please sign in again")
    if s.erp_epoch != int(await settings_svc.get(db, "erp.epoch")):
        await sessions.delete(s)
        raise err(401, "SessionExpired", "The ERP connection changed. Please sign in again")
    if request.method not in SAFE and not tokens_equal(request.headers.get("X-CW-CSRF", ""), s.csrf):
        raise err(403, "CSRFTokenError", "Missing or invalid CSRF token")
    request.state.session = s
    structlog.contextvars.bind_contextvars(user_id=str(s.user_id))
    return s


async def current_user(s: sessions.Session = Depends(current_session), db: AsyncSession = Depends(get_db)) -> User:
    user = await db.get(User, s.user_id)
    if user is None or not user.is_active:
        await sessions.delete(s)
        raise err(401, "SessionExpired", "Your account is disabled")
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise err(403, "PermissionError", "Administrators only")
    return user


def now() -> datetime:
    return datetime.now(timezone.utc)


async def department_or_404(db: AsyncSession, slug: str) -> Department:
    d = (await db.execute(select(Department).where(Department.slug == slug, Department.is_active.is_(True)))).scalar_one_or_none()
    if d is None:
        raise err(404, "NotFound", "Department not found")
    return d


def require_member(param: str = "slug"):
    """Dependency factory: the signed-in user must be a member of the department in the path."""
    async def dep(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> Department:
        d = await department_or_404(db, request.path_params[param])
        if not await authz.is_member(db, user, d):
            raise err(403, "PermissionError", "You do not have access to this department")
        return d
    return dep


def require_grant(right: str, param: str = "slug"):
    """Dependency factory: the user needs the Run or Approve grant on the agent in the path."""
    async def dep(request: Request, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> Agent:
        a = (await db.execute(select(Agent).where(Agent.slug == request.path_params[param]))).scalar_one_or_none()
        if a is None or not await authz.can(db, user, a, right):
            raise err(403, "PermissionError", "You do not have permission to use this agent")
        return a
    return dep
