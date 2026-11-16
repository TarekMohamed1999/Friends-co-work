"""JSON logs with ids only. Prompts, responses, file names, keys and sids are never logged."""

import logging
import re
import sys

import structlog

_SECRET = re.compile(r"(sid=|Bearer\s+|sk-[a-z0-9-]*|api_key=)[A-Za-z0-9_\-./+=]{8,}", re.I)


def _scrub(_, __, event_dict):
    for k, v in list(event_dict.items()):
        if isinstance(v, str):
            event_dict[k] = _SECRET.sub(r"\1***", v)
    return event_dict


def _strip_event(event, hint):
    """Sentry `before_send`: no request bodies, cookies, headers or local variables (they may hold prompts or sids)."""
    req = event.get("request")
    if isinstance(req, dict):
        for k in ("data", "cookies", "headers", "query_string"):
            req.pop(k, None)
    for ex in (event.get("exception") or {}).get("values", []):
        for fr in (ex.get("stacktrace") or {}).get("frames", []):
            fr.pop("vars", None)
    return event


def _init_exporters() -> None:
    """Optional Sentry/GlitchTip exporter, on only when CW_SENTRY_DSN is set. A missing package is a log line, never a crash.
    (OTLP traces to Langfuse are not built in Sprint 1; CW_OTEL_ENDPOINT is reserved.)"""
    from app.core.config import get_config
    cfg = get_config()
    if cfg.sentry_dsn:
        try:
            import sentry_sdk
            sentry_sdk.init(dsn=cfg.sentry_dsn, send_default_pii=False, include_local_variables=False, before_send=_strip_event, environment=cfg.env)
        except ImportError:
            get_logger().warning("sentry_unavailable", hint="install the 'observability' extra")


def setup(level: int = logging.INFO) -> None:
    """JSON on stdout for our own logs and for stdlib loggers alike; every line carries request_id, run_id, user_id when bound."""
    shared = [structlog.contextvars.merge_contextvars, structlog.processors.add_log_level, structlog.processors.TimeStamper(fmt="iso")]
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, structlog.processors.format_exc_info, _scrub,
                    structlog.processors.JSONRenderer()]))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # httpcore/hpack log raw headers (Set-Cookie: sid=...) at DEBUG; pin them above it.
    for name in ("httpcore", "hpack", "httpx"):
        logging.getLogger(name).setLevel(logging.WARNING)
    structlog.configure(
        processors=[*shared, structlog.processors.format_exc_info, _scrub, structlog.processors.JSONRenderer()],
        cache_logger_on_first_use=False,
    )
    _init_exporters()


def get_logger(name: str = "cw"):
    return structlog.get_logger(name)
