import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

from app.agents import registry
from app.api import (
    admin_agents,
    admin_audit,
    admin_connections,
    admin_departments,
    admin_settings,
    admin_usage,
    admin_users,
    agents,
    auth,
    chat,
    erp_items,
    health,
    inventory,
    me,
    proposals,
    runs,
)
from app.core import db, queue, redis
from app.core import logging as cwlog
from app.erp import gateway
from app.erp.errors import ErpError


@asynccontextmanager
async def lifespan(app: FastAPI):
    cwlog.setup()
    async with db.session_maker()() as session:  # code-defined agents appear in the agents table
        await registry.sync(session)
        await session.commit()
    yield
    await queue.close()
    await gateway.close()
    await redis.close()
    await db.dispose()


app = FastAPI(title="Friends Co-worker", lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(me.router)
app.include_router(agents.router)
app.include_router(runs.router)
app.include_router(chat.router)
app.include_router(inventory.router)
app.include_router(proposals.router)
app.include_router(erp_items.router)
app.include_router(admin_agents.router)
app.include_router(admin_connections.router)
app.include_router(admin_users.router)
app.include_router(admin_departments.router)
app.include_router(admin_settings.router)
app.include_router(admin_usage.router)
app.include_router(admin_audit.router)


@app.middleware("http")
async def request_id(request: Request, call_next):
    """One id per request in every log line and in the response, so a user can quote it to the admin."""
    rid = uuid.uuid4().hex[:16]
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=rid)
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


@app.exception_handler(ErpError)
async def erp_error(_: Request, e: ErpError):
    return JSONResponse(status_code=e.status, content={"detail": e.as_dict()})


# ---- the built web app, with a fallback so deep links (/d/tender, /admin/users) open the app ----
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@app.get("/{path:path}", include_in_schema=False)
async def web_app(path: str):
    if path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": {"type": "NotFound", "message": "Not found"}})
    if not (DIST / "index.html").exists():
        return JSONResponse(status_code=503, content={"detail": {"type": "NotBuilt", "message": "The web app is not built yet"}})
    target = (DIST / path).resolve()
    if path and target.is_file() and DIST.resolve() in target.parents:
        return FileResponse(target, headers={"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None)
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
