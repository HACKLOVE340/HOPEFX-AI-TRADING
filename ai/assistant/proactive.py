# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""What the AI says first: notices it raises without being asked. Tier 3.2.

The assistant only ever answered. When the account's risk crosses a real
threshold — the risk manager's own amber warning or a halt — a notice is posted
here (from ``ai/bus/risk_threshold.py``'s drain), shown on the next visit to an
AI surface (``GET /api/chat/notices``) and, when the app is running, pushed live
on the private ``alerts`` WebSocket channel the UI already subscribes to.

**The text is composed, not generated.** A risk warning is the one message that
must not contain an invented number, so it is written from the event's fields
by :func:`compose` — the figures the risk manager measured, and what happens
next. A model can be asked about it in chat afterwards, where its answer is
grounded by the risk-snapshot tool.

**Audience.** The account's risk is what ``GET /api/trading/risk`` shows every
signed-in user, so every signed-in user may see a notice about it; each user's
"seen" is their own. In-process and bounded, like the notification inbox: a
restart forgets unseen notices, which this says rather than hides.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, Final

logger = logging.getLogger(__name__)

#: Notices kept. A feed nobody reads must not grow without limit.
MAX_NOTICES: Final = 50

_lock = threading.Lock()
_notices: deque[dict[str, Any]] = deque(maxlen=MAX_NOTICES)
_seen: dict[str, set[str]] = {}
_pusher: Callable[[dict[str, Any]], Any] | None = None


def compose(event: dict[str, Any]) -> tuple[str, str]:
    """(title, text) for a threshold event, from its measured fields only."""
    dd = float(event.get("drawdown_pct", 0.0))
    limit = float(event.get("limit_pct", 0.0))
    if event.get("level") == "halt":
        reason = str(event.get("reason") or "").strip()
        title = "Trading has been halted"
        text = (
            f"I need to flag this: trading on the account was halted"
            f"{f' ({reason})' if reason else ''}. Drawdown is {dd:.1f}% against a {limit:.1f}% limit. "
            "No new orders will be placed until an operator resumes trading. "
            "Ask me for your risk snapshot if you want the full picture."
        )
        return title, text
    threshold = float(event.get("threshold_pct", limit * 0.6))
    title = "Drawdown passed the early-warning level"
    text = (
        f"Heads up: the account's drawdown has reached {dd:.1f}%, past the {threshold:.1f}% early-warning "
        f"level (60% of the {limit:.1f}% limit). If it reaches {limit:.1f}%, trading halts automatically. "
        "Nothing has been changed — this is a warning, not an action. Ask me for your risk snapshot for details."
    )
    return title, text


def post(event: dict[str, Any]) -> dict[str, Any] | None:
    """Add a notice for a threshold event, and push it live when possible."""
    if event.get("level") not in {"amber", "halt"}:
        return None
    title, text = compose(event)
    notice = {
        "id": uuid.uuid4().hex,
        "at": datetime.now(UTC).isoformat(),
        "source": "risk_manager",
        "level": event["level"],
        "title": title,
        "text": text,
        "figures": {k: event[k] for k in ("drawdown_pct", "limit_pct", "threshold_pct") if k in event},
    }
    with _lock:
        _notices.append(notice)
    pusher = _pusher
    if pusher is not None:
        try:
            pusher({"type": "ai_notice", "data": dict(notice)})
        except Exception:
            # Live push is a convenience; the queued notice is the delivery.
            logger.exception("ai.assistant.proactive: live push failed; the notice is still queued")
    logger.info("ai.assistant.proactive: %s notice queued (%s)", notice["level"], notice["id"])
    return dict(notice)


def unseen_for(user: str) -> list[dict[str, Any]]:
    """Notices this user has not marked seen, oldest first."""
    with _lock:
        seen = _seen.get(user, set())
        return [dict(n) for n in _notices if n["id"] not in seen]


def mark_seen(user: str, ids: list[str]) -> int:
    """Mark notices seen for this user only. Returns how many were known."""
    with _lock:
        known = {n["id"] for n in _notices}
        hits = [i for i in ids if i in known]
        _seen.setdefault(user, set()).update(hits)
        return len(hits)


def set_pusher(pusher: Callable[[dict[str, Any]], Any] | None) -> None:
    """Install (or clear) the live push, e.g. a WebSocket broadcast."""
    global _pusher
    _pusher = pusher


def reset_for_testing() -> None:
    global _pusher
    with _lock:
        _notices.clear()
        _seen.clear()
    _pusher = None


__all__ = ["MAX_NOTICES", "compose", "mark_seen", "post", "reset_for_testing", "set_pusher", "unseen_for"]
