"""Who is making this model call. Set by the run engine; the gateway refuses calls without it (doc 03 C7)."""

import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal


class NoCallContext(RuntimeError):
    pass


class BudgetExceeded(Exception):
    """Raised before a call that would break a cap. The run engine turns it into status `blocked`."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class CallContext:
    run_id: uuid.UUID
    agent_id: uuid.UUID
    user_id: uuid.UUID
    department_id: uuid.UUID
    connection_id: uuid.UUID
    run_cost_cap_usd: Decimal
    turn_cost_usd: Decimal = Decimal(0)  # cost of the current turn; the cap applies to each turn (M-16)
    calls: int = 0


_current: ContextVar[CallContext | None] = ContextVar("cw_call_context", default=None)


def set_context(ctx: CallContext):
    return _current.set(ctx)


def reset_context(token) -> None:
    _current.reset(token)


def current() -> CallContext:
    ctx = _current.get()
    if ctx is None:
        raise NoCallContext("A model call needs a run context (no anonymous calls)")
    return ctx
