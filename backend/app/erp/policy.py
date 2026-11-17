"""The one place that decides what may reach the ERP (doc 03 C4). Independent of agent code."""

import enum
import re

from app.erp.errors import PolicyError

# Any method or path containing one of these words is refused, for reads and writes alike.
DENY = re.compile(r"(submit|cancel|delete|amend|rename|bulk|run_doc_method|set_value|savedocs)", re.I)

# Pseudo-methods every executor may use. Everything else must be on the agent's allowlist.
BASE_WRITES = frozenset({"insert_draft", "update_draft"})
# ERP reads every agent tool may use.
BASE_READS = frozenset({"get_list", "get_doc", "get_count", "get_value", "get_meta"})


class Caller(enum.Enum):
    AGENT_TOOL = "agent_tool"  # read tools running inside a worker
    AUTH = "auth"  # login/logout/session info in the API
    EXECUTOR = "executor"  # the proposal executor: the only caller that may write
    PRICE_READER = "price_reader"  # the pricing agent's read-only service account (M-58); built only in services/price_reader.py


def _bad_docstatus(value) -> bool:
    return value not in (0, "0", None)


def any_docstatus_not_zero(obj) -> bool:
    """True if `docstatus` is anything but 0 at any depth (child rows included)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() == "docstatus" and _bad_docstatus(v):
                return True
            if any_docstatus_not_zero(v):
                return True
    elif isinstance(obj, (list, tuple)):
        return any(any_docstatus_not_zero(v) for v in obj)
    return False


def check_write(caller: Caller, method: str, payload, allow: set[str] | frozenset[str] = frozenset()) -> None:
    if caller is not Caller.EXECUTOR:
        raise PolicyError("Only approved proposals may write to the ERP")
    if DENY.search(method):
        raise PolicyError(f"Method not allowed: {method}")
    if method not in BASE_WRITES and method not in allow:
        raise PolicyError(f"Method not allowed: {method}")
    if any_docstatus_not_zero(payload):
        raise PolicyError("Agents may only create or edit drafts")


def check_read(method: str, allow: set[str] | frozenset[str] = frozenset()) -> None:
    if DENY.search(method):
        raise PolicyError(f"Method not allowed: {method}")
    if method not in BASE_READS and method not in allow:
        raise PolicyError(f"Method not allowed: {method}")
