"""GET /api/ai/presence/signals — real measurements for the AI presence (WP-9).

Any presence design reads platform state from here instead of inventing it.
The route is deliberately design-agnostic: it names no mode, mood or visual
state, only measurements, each with a timestamp and a source. It reports a
measurement nobody takes as ``status: "absent"`` with a reason and a ``null``
value. It never substitutes a default.

Push: when the decision ledger records a refusal, a content-free
``presence_signals_changed`` frame goes out on the ``alerts`` socket channel.
It carries no refusal text, because that channel reaches every role; the
client re-reads this authenticated route instead.

Visibility: ``PRESENCE_ROLE`` is the one constant that decides who may read
this, ``superadmin`` today, matching the AI Hub; widening it is an owner decision
(AI_UNIFICATION_AUDIT WP-10).
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Final

from core.task_handles import spawn
from fastapi import APIRouter, Depends

from api.auth import TokenPayload, require_role

logger = logging.getLogger(__name__)

#: Who may read presence signals. One place; the owner decides (WP-10).
PRESENCE_ROLE: Final = "superadmin"

#: How many recent refusals to return.
REFUSAL_LIMIT: Final = 20

router = APIRouter(prefix="/api/ai/presence", tags=["ai", "presence"])


def _absent(source: str, reason: str) -> dict[str, Any]:
    return {"status": "absent", "value": None, "source": source, "at": None, "reason": reason}


def _epoch(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None


def read_refusals(now: float) -> dict[str, Any]:
    source = "ai.ledger.decisions"
    try:
        from ai.ledger import decisions

        rows = decisions.entries(limit=REFUSAL_LIMIT, refused_only=True)
        durable = decisions.backend_is_durable()
    except Exception as exc:
        return _absent(source, f"the decision ledger could not be read: {type(exc).__name__}")
    items = [
        {"id": r.id, "at": r.at, "actor": r.actor, "refused_by": r.refused_by, "context": r.context}
        for r in reversed(rows)
    ]
    latest = items[0]["at"] if items else None
    latest_epoch = _epoch(latest)
    return {
        "status": "measured",
        "value": items,
        "source": source,
        "at": latest,
        "age_ms": None if latest_epoch is None else max(0, int((now - latest_epoch) * 1000)),
        "durable": durable,
        "reason": "" if items else "no refusal recorded in this process's ledger window",
    }


def read_latest_event(now: float) -> dict[str, Any]:
    """The newest ledger entry of any kind — what a reaction is measured from."""
    source = "ai.ledger.decisions"
    try:
        from ai.ledger import decisions

        rows = decisions.entries(limit=1)
    except Exception as exc:
        return _absent(source, f"the decision ledger could not be read: {type(exc).__name__}")
    if not rows:
        return _absent(source, "no decision or refusal has been recorded in this process")
    entry = rows[-1]
    at_epoch = _epoch(entry.at)
    return {
        "status": "measured",
        "value": {"kind": "refusal" if entry.refused else "decision", "actor": entry.actor},
        "source": source,
        "at": entry.at,
        "age_ms": None if at_epoch is None else max(0, int((now - at_epoch) * 1000)),
        "reason": "",
    }


def read_vision() -> dict[str, Any]:
    """True only when a perception provider is actually registered."""
    source = "ai.perception.contract.process_registry"
    try:
        from ai.perception.contract import process_registry

        names = process_registry().provider_names()
    except Exception as exc:
        return _absent(source, f"the perception registry could not be read: {type(exc).__name__}")
    return {
        "status": "measured",
        "value": {"available": bool(names), "providers": names},
        "source": source,
        "at": None,
        "reason": "" if names else "no perception provider is registered; nothing can be seen",
    }


#: Refusal producers that do not record anywhere this route can read. Named so
#: the gap is visible rather than read as "no refusals happened".
UNRECORDED_REFUSAL_SOURCES: Final = (
    ("ai.guardrails", "guardrail refusals are returned to the caller and not recorded in any store"),
    ("ai.redteam", "red-team detections are not wired into the chat path and record nothing"),
)


def read_learning_loop() -> dict[str, Any]:
    """Real counts from the signal-engine decision capture store, else absent."""
    source = "ai.learning.decision_capture"
    try:
        from ai.learning.decision_capture import learning_loop_status

        status = learning_loop_status()
    except Exception as exc:
        return _absent(source, f"the decision capture store could not be read: {type(exc).__name__}")
    if status is None:
        return _absent(source, "no signal-engine decision has been captured yet")
    return {
        "status": "measured",
        "value": status,
        "source": source,
        "at": status.get("last_cycle_at") or status.get("latest_decision_at"),
    }


async def read_risk(user: TokenPayload) -> dict[str, Any]:
    source = "/api/risk/prop-firm-status + /api/trading/risk"
    try:
        from api.ai_core import _read_presence_risk

        status, value, reasons, source = await _read_presence_risk(user)
    except Exception as exc:
        return _absent(source, f"risk could not be read: {type(exc).__name__}")
    headroom = value.get("headroom") if isinstance(value, dict) else None
    if headroom is None:
        out = _absent(source, ", ".join(reasons) or "risk headroom unmeasured")
        return out
    return {
        "status": "measured",
        "value": {"headroom": headroom, "status": status},
        "source": source,
        "at": datetime.now().astimezone().isoformat(),
        "reason": ", ".join(reasons),
    }


async def collect(user: TokenPayload) -> dict[str, Any]:
    now = time.time()
    return {
        "observed_at": datetime.fromtimestamp(now).astimezone().isoformat(),
        "visible_to_role": PRESENCE_ROLE,
        "refusals": read_refusals(now),
        "unrecorded_refusal_sources": [
            {"source": s, "status": "absent", "reason": r} for s, r in UNRECORDED_REFUSAL_SOURCES
        ],
        "latest_event": read_latest_event(now),
        "vision": read_vision(),
        "learning_loop": read_learning_loop(),
        "risk": await read_risk(user),
    }


@router.get("/signals")
async def presence_signals(user: TokenPayload = Depends(require_role(PRESENCE_ROLE))) -> dict[str, Any]:
    return await collect(user)


# ── push ──────────────────────────────────────────────────────────────────────

CHANGED_FRAME: Final = {"type": "presence_signals_changed"}


def _on_ledger_entry(entry: Any) -> None:
    if not getattr(entry, "refused", False):
        return
    try:
        from api.ws_live import _manager

        # `spawn` instead of `loop.create_task` on a loop we had to look up first: the
        # helper already returns quietly when no loop exists (a script, a sync test),
        # and it keeps the reference while the broadcast is in flight — a websocket
        # push nobody holds on to is a push that may never happen.
        spawn(
            _manager.broadcast("alerts", dict(CHANGED_FRAME)),
            name="presence_push",
            require_loop=False,
        )
    except Exception as exc:
        logger.info("presence push unavailable: %s", type(exc).__name__)


def install_push() -> None:
    from ai.ledger import decisions

    decisions.add_listener(_on_ledger_entry)


install_push()
