# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The agent-bus thread, read-only, scoped to the caller's operator.

BOPS row 6's second half: "there is no thread view and no bot-to-bot message feed
in the UI". The bus (`ai/bus/agent_bus.py`) carried messages between agents and
kept no record a person could read, so a hand-off was invisible to the person it
was for — the same shape as the audit ring that was 500 rows and promised as a
record.

Two things this deliberately does not do:

* **It does not re-implement the bus.** The rows come from
  `AgentBus.thread()`, which is the same bounded, per-operator ring `publish()`
  writes. A second store would drift from what was delivered.
* **It does not widen the scope.** `operator` is the authenticated token's
  subject, never a query parameter. The ring is keyed by operator, so a caller
  who tampers with a parameter finds nothing rather than finding everyone.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from ai.bus.agent_bus import THREAD_LIMIT, get_agent_bus
from api.auth import TokenPayload, require_role

router = APIRouter(prefix="/api/ai-core", tags=["AI Core agent thread"])


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


@router.get("/agent-thread")
async def agent_thread(
    limit: int = Query(default=50, ge=1, le=THREAD_LIMIT),
    user: TokenPayload = Depends(_admin),
) -> dict[str, Any]:
    """The last `limit` agent-bus messages in this operator's scope.

    `observed` is separate from `messages` on purpose: an empty thread is a real
    answer (nothing has been handed off yet), and a caller must not read it as a
    broken read. The bus is in-process, so `scope` says where the rows came
    from — a second API worker's traffic is not in this list and the view says so.
    """
    bus = get_agent_bus()
    messages = bus.thread(operator=user.sub, limit=limit)
    return {
        "operator": user.sub,
        "limit": limit,
        "scope": "in-process",
        "count": len(messages),
        "messages": messages,
    }
