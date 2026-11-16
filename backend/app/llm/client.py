"""The only place an OpenAI client is built (a test enforces this). Every call passes through GatewayTransport."""

import httpx
from agents import OpenAIChatCompletionsModel, set_tracing_disabled
from openai import AsyncOpenAI

from app.core.security import decrypt
from app.llm.transport import GatewayTransport
from app.models import ModelConnection

set_tracing_disabled(True)  # nothing leaves for a tracing service


def build_client(conn: ModelConnection, timeout_s: float = 120, inner: httpx.AsyncBaseTransport | None = None) -> AsyncOpenAI:
    transport = GatewayTransport(conn.kind, conn.zdr_attested_at is not None, inner=inner, call_timeout=timeout_s)
    return AsyncOpenAI(
        base_url=conn.base_url, api_key=decrypt(conn.api_key_enc) if conn.api_key_enc else "none",
        http_client=httpx.AsyncClient(transport=transport, timeout=timeout_s), max_retries=1,
    )


def build_model(conn: ModelConnection, model_id: str, timeout_s: float = 120, inner: httpx.AsyncBaseTransport | None = None):
    return OpenAIChatCompletionsModel(model=model_id, openai_client=build_client(conn, timeout_s, inner))
