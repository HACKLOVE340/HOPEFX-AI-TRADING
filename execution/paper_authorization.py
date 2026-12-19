"""Account-scope checks for the experimental direct paper execution path."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

from finance.execution_authorization import InvalidExecutionIntent


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise InvalidExecutionIntent(f"invalid {name}")
    return value


def paper_account_scope(broker: Any) -> str:
    """Bind to paper labels and, for local state, this instance and process.

    The shared Redis case still requires independent backend-identity proof; a
    namespace is not a globally authenticated account identifier.
    """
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
    if state is None:
        # The ledger is per-object and per-process even after fork. A decision
        # for it must not transfer to a different in-memory account with the
        # same labels, or to a copied ledger in a child process.
        nonce = _text(getattr(broker, "_local_authorization_scope", None), "local paper instance")
        scope = ["local", user, namespace, nonce, os.getpid()]
    else:
        scope = ["redis", user, namespace]
    data = json.dumps(scope, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return "paper-" + hashlib.sha256(data).hexdigest()
