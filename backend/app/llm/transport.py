"""The transport every model call goes through: enforces zero retention, applies the run cap and records each call."""

import asyncio
import json
import time
from datetime import date
from decimal import Decimal

import httpx
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import db as cwdb
from app.llm import context as llm_context
from app.llm.context import BudgetExceeded
from app.models import LlmCall, ModelCatalog, Run, UsageDaily
from app.services import budgets


class ZdrNotAttested(Exception):
    pass


def enforce_openrouter(body: dict) -> dict:
    prov = body.setdefault("provider", {})
    prov["zdr"] = True
    prov["data_collection"] = "deny"
    body["usage"] = {"include": True}
    assert body["provider"]["zdr"] is True and body["provider"]["data_collection"] == "deny" and body["usage"]["include"]
    return body


async def _catalog_cost(db, connection_id, model_id, in_tok: int, out_tok: int, cached: int) -> Decimal:
    row = (await db.execute(select(ModelCatalog).where(ModelCatalog.connection_id == connection_id, ModelCatalog.model_id == model_id))).scalar_one_or_none()
    if row is None or row.price_in_per_mtok is None or row.price_out_per_mtok is None:
        return Decimal(0)
    cached_price = row.price_cached_in_per_mtok if row.price_cached_in_per_mtok is not None else row.price_in_per_mtok
    fresh = max(in_tok - cached, 0)
    return (Decimal(fresh) * row.price_in_per_mtok + Decimal(cached) * cached_price + Decimal(out_tok) * row.price_out_per_mtok) / Decimal(1_000_000)


class GatewayTransport(httpx.AsyncBaseTransport):
    def __init__(self, kind: str, zdr_attested: bool, inner: httpx.AsyncBaseTransport | None = None, call_timeout: float = 120):
        self.kind, self.zdr_attested, self.call_timeout = kind, zdr_attested, call_timeout
        self.inner = inner or httpx.AsyncHTTPTransport()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        ctx = llm_context.current()  # raises without a run context
        body = json.loads(request.content or b"{}")
        if self.kind == "openrouter":
            body = enforce_openrouter(body)
        elif not self.zdr_attested:
            raise ZdrNotAttested("This connection has no zero-retention attestation")
        await budgets.check(ctx)  # month-to-date limits of the agent, department and user, before anything is sent
        if ctx.turn_cost_usd >= ctx.run_cost_cap_usd:
            raise BudgetExceeded(f"The cost cap for this run (${ctx.run_cost_cap_usd}) was reached")
        content = json.dumps(body).encode()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in ("content-length",)}
        sent = httpx.Request(request.method, request.url, headers=headers, content=content)
        t0 = time.monotonic()

        async def fetch():
            resp = await self.inner.handle_async_request(sent)
            data = await resp.aread()
            await resp.aclose()
            return resp, data

        # a hard deadline for the whole call: httpx timeouts restart whenever the provider sends keep-alive bytes
        response, raw = await asyncio.wait_for(fetch(), self.call_timeout)
        latency = int((time.monotonic() - t0) * 1000)
        await self._record(ctx, body, raw, response.status_code, latency)
        await budgets.check(ctx, before_call=False)  # this call may have crossed the alert line
        out_headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "content-encoding", "transfer-encoding")}
        return httpx.Response(response.status_code, headers=out_headers, content=raw, request=request)

    async def _record(self, ctx, body: dict, raw: bytes, status: int, latency: int) -> None:
        try:
            data = json.loads(raw)
        except ValueError:
            data = {"raw": raw[:2000].decode("utf-8", "replace")}
        if isinstance(data, dict) and isinstance(data.get("data"), list) and data["data"] and isinstance(data["data"][0], dict) and "embedding" in data["data"][0]:
            data = {**{k: v for k, v in data.items() if k != "data"}, "data": f"{len(data['data'])} embeddings of {len(data['data'][0]['embedding'])} numbers"}  # the vectors are not stored in the call log
        usage = (data.get("usage") or {}) if isinstance(data, dict) else {}
        in_tok, out_tok = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        cached = int(((usage.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)
        model = body.get("model", "")
        choices = data.get("choices") if isinstance(data, dict) else None
        finish = choices[0].get("finish_reason") if choices else None
        async with cwdb.session_maker()() as db:
            if usage.get("cost") is not None:
                cost, source = Decimal(str(usage["cost"])), "provider"
            else:
                cost, source = await _catalog_cost(db, ctx.connection_id, model, in_tok, out_tok, cached), "catalog"
            ctx.calls += 1
            ctx.turn_cost_usd += cost
            seq = ctx.calls
            db.add(LlmCall(
                run_id=ctx.run_id, seq=seq, connection_id=ctx.connection_id, model_id=model,
                provider=data.get("provider") if isinstance(data, dict) else None,
                request_body=body, response_body=data if isinstance(data, dict) else None,
                input_tokens=in_tok, output_tokens=out_tok, cached_tokens=cached, cost_usd=cost, cost_source=source,
                latency_ms=latency, http_status=status, finish_reason=finish,
                zdr_enforced=self.kind == "openrouter" or self.zdr_attested,
                generation_id=data.get("id") if isinstance(data, dict) else None,
            ))
            await db.execute(update(Run).where(Run.id == ctx.run_id).values(
                cost_usd=Run.cost_usd + cost, input_tokens=Run.input_tokens + in_tok, output_tokens=Run.output_tokens + out_tok, model_id=model))
            stmt = pg_insert(UsageDaily).values(
                day=date.today(), department_id=ctx.department_id, agent_id=ctx.agent_id, user_id=ctx.user_id,
                connection_id=ctx.connection_id, model_id=model, calls=1, input_tokens=in_tok, output_tokens=out_tok, cost_usd=cost)
            await db.execute(stmt.on_conflict_do_update(constraint="uq_usage_daily", set_={
                "calls": UsageDaily.calls + 1, "input_tokens": UsageDaily.input_tokens + in_tok,
                "output_tokens": UsageDaily.output_tokens + out_tok, "cost_usd": UsageDaily.cost_usd + cost}))
            await db.commit()
