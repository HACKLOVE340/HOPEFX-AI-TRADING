"""What a person did with a card, as an audit record that carries no content.

``UIEvent`` is the body of ``POST /api/chat/ui-events``. It holds enumerated
values and ids only: no figure, no symbol, no filter text, nothing a user
typed. ``extra="forbid"`` refuses any other field, so the audit chain cannot
hold card content. The actor is the token's subject, never a field.

Records go to the existing tamper-evident compliance chain as ``AI_UI_EVENT``
(``ComplianceManager.log_assistant_ui_event``). Each is marked
``client_reported``: the server did not observe the click, the client said so.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ai.generative_ui.builders import TOOLS
from ai.generative_ui.schema import ComponentId

logger = logging.getLogger(__name__)

_ID = r"^[A-Za-z0-9_-]{1,40}$"

#: Events one user may record per minute. The compliance chain's writer lock is
#: shared with trading audit, and the global limit (120/min per token) is too
#: loose for that. Per process: with several workers the cap is per worker.
MAX_EVENTS_PER_MINUTE = 30
_WINDOW_S = 60.0
_MAX_TRACKED_USERS = 10_000
_seen: dict[str, deque[float]] = {}
_caps_lock = threading.Lock()


def allow(actor: str) -> bool:
    """Whether ``actor`` may record one more event now (and count it if so)."""
    now = time.monotonic()
    with _caps_lock:
        if len(_seen) > _MAX_TRACKED_USERS:
            _seen.clear()
        stamps = _seen.setdefault(actor, deque())
        while stamps and now - stamps[0] > _WINDOW_S:
            stamps.popleft()
        if len(stamps) >= MAX_EVENTS_PER_MINUTE:
            return False
        stamps.append(now)
        return True


def reset_caps() -> None:
    with _caps_lock:
        _seen.clear()


class UIEventKind(StrEnum):
    """Every card interaction that is audited. Each is a fixed client handler."""

    OPEN_DRILLDOWN = "open_drilldown"
    RERUN_TOOL = "rerun_tool"
    OPEN_FULLSCREEN = "open_fullscreen"
    CLOSE_FULLSCREEN = "close_fullscreen"
    OPEN_FLOATING = "open_floating"
    PIN_TO_WORKSPACE = "pin_to_workspace"
    UNPIN = "unpin"
    COPY_VALUES = "copy_values"
    CHANGE_SYMBOL = "change_symbol"
    CHANGE_TIMEFRAME = "change_timeframe"
    SORT_COLUMN = "sort_column"
    FILTER_ROWS = "filter_rows"


ToolName = StrEnum("ToolName", {name.upper(): name for name in TOOLS})  # type: ignore[misc]


class UIEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: UIEventKind
    component: ComponentId
    tool: ToolName | None = None  # type: ignore[valid-type]
    conversation_id: str | None = Field(default=None, pattern=_ID)
    message_id: str | None = Field(default=None, pattern=_ID)
    pin_id: str | None = Field(default=None, pattern=_ID)

    def record(self) -> dict[str, Any]:
        data = self.model_dump(mode="json", exclude_none=True)
        data["client_reported"] = True
        return data


def write(actor: str, event: UIEvent) -> bool:
    """Write one event to the compliance chain. False (and an ERROR log) when it cannot be."""
    from core.app_state import app_state

    writer = getattr(getattr(app_state, "compliance_manager", None), "log_assistant_ui_event", None)
    if writer is None:
        logger.error("AI_UI_EVENT not in the durable audit chain (no compliance manager): event=%s", event.event)
        return False
    try:
        return bool(writer(actor, event.record()))
    except Exception:
        logger.exception("AI_UI_EVENT audit write FAILED: event=%s", event.event)
        return False


__all__ = ["MAX_EVENTS_PER_MINUTE", "UIEvent", "UIEventKind", "allow", "reset_caps", "write"]
