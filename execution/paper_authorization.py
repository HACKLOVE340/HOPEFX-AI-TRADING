"""Account-scope checks for the experimental direct paper execution path."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from finance.execution_authorization import InvalidExecutionIntent


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise InvalidExecutionIntent(f"invalid {name}")
    return value


def paper_account_scope(broker: Any) -> str:
    """Bind a paper decision to its local user and namespace, not live credentials."""
    from core.live_order_gate import is_paper_broker

    if not is_paper_broker(broker):
        raise InvalidExecutionIntent("paper broker is not verified")
    user = _text(getattr(broker, "_user_id", None), "paper user")
    namespace = _text(getattr(broker, "_redis_namespace", None), "paper namespace")
    state = getattr(broker, "_redis_state", None)
    if state is not None:
        from execution.redis_state import RedisStateStore

        if type(state) is not RedisStateStore or getattr(state, "_namespace", None) != namespace:
            raise InvalidExecutionIntent("paper state store namespace does not match the broker")
    data = json.dumps([user, namespace], separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return "paper-" + hashlib.sha256(data).hexdigest()
