"""How results record process isolation, and keeping the operator's isolation switches away from bots.

A record is common.isolation's describe() dict ("backend", "unsafe", "platform", ...). Results written before
the field existed were produced sandboxed: a missing record means safe.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from common import isolation

OPERATOR_VARS = (
    isolation.ENV_ISOLATION,
    isolation.ENV_UNSAFE,
    isolation.ENV_BOT_NO_SANDBOX,
)


def without_operator_vars(env: Mapping[str, str]) -> dict[str, str]:
    """`env` for a process that runs bot or agent code: it must not inherit the operator's isolation switches."""
    return {k: v for k, v in env.items() if k not in OPERATOR_VARS}


def current() -> dict:
    """The isolation the referee and bot processes of this process's matches get."""
    return isolation.describe_current()


def is_unsafe(record: Any) -> bool:
    return isinstance(record, dict) and bool(record.get("unsafe"))
