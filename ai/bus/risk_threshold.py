# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Risk thresholds, as events that make the AI speak first. §14, Tier 3.2.

The same shape as ``ai/bus/health_failure.py``, and for the same reason: a
trigger only ENQUEUES. The risk manager's listener publishes an
``AgentMessage`` on :data:`TOPIC`; the trigger matches it and pushes an item
onto a bounded queue; :meth:`RiskThresholdNotice.drain`, called after the bus
has finished delivering, hands each item to ``deliver`` (the proactive feed).
Nothing on the bus path can execute anything.

**Only numbers and a level cross.** The published body carries the level
(``amber`` | ``halt``), three percentages and a reason truncated to a fixed
size; anything else is dropped, and an event that is not a well-formed risk
threshold is refused before it is published. What reaches a user is composed
from those fields alone.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from ai.bus.triggers import Trigger, TriggerRegistry
from ai.hub.contracts import AgentMessage
from ai.jobs.priority import AgeingPriorityQueue

TOPIC: Final = "risk.threshold.crossed"
LEVELS: Final = frozenset({"amber", "halt"})
_REASON_MAX: Final = 160


def _clean(event: dict[str, Any]) -> dict[str, Any] | None:
    """The safe body of a threshold event, or None when it is not one."""
    if not isinstance(event, dict) or event.get("level") not in LEVELS:
        return None
    body: dict[str, Any] = {"level": event["level"]}
    for key in ("drawdown_pct", "limit_pct", "threshold_pct"):
        value = event.get(key)
        if value is None and key == "threshold_pct":
            continue
        if not isinstance(value, int | float) or isinstance(value, bool) or not math.isfinite(float(value)):
            return None
        body[key] = float(value)
    reason = event.get("reason")
    if isinstance(reason, str) and reason:
        body["reason"] = reason[:_REASON_MAX]
    return body


@dataclass
class RiskThresholdNotice:
    bus: Any
    registry: TriggerRegistry
    queue: AgeingPriorityQueue
    subscription: Any
    deliver: Callable[[dict[str, Any]], Any]
    _pending: dict[str, dict[str, Any]] | None = None
    _closed: bool = False

    def __post_init__(self) -> None:
        self._pending = {}

    def publish(self, event: dict[str, Any]) -> bool:
        """Publish a threshold event on the bus. False when refused."""
        if self._closed:
            return False
        body = _clean(event)
        if body is None:
            return False
        message = AgentMessage(
            task_id=f"risk:{uuid.uuid4()}",
            sender="risk.manager",
            recipient=TOPIC,
            body=body,
        )
        # The queue carries ids, not bodies (the trigger's payload is fixed);
        # the body waits here, keyed by message id, until the drain.
        self._pending[message.message_id] = body
        self.bus.publish(message, operator="system")
        return True

    def drain(self) -> int:
        """Deliver every queued threshold, after the bus finished delivery."""
        if self._closed:
            return 0
        count = 0
        while (item := self.queue.pop()) is not None:
            body = self._pending.pop(str(item.payload.get("message_id")), None)
            if body is None:
                continue
            self.deliver(dict(body))
            count += 1
        return count

    def close(self) -> None:
        if not self._closed:
            self.bus.unsubscribe(self.subscription)
            self._closed = True


def create_risk_threshold_notice(
    bus: Any, deliver: Callable[[dict[str, Any]], Any], *, max_queued: int = 32
) -> RiskThresholdNotice:
    """Attach one system-scoped trigger; no other operator can feed it."""
    queue = AgeingPriorityQueue(max_queued=max_queued)
    registry = TriggerRegistry(bus, queue)
    trigger = Trigger(
        name="risk-threshold",
        topic=TOPIC,
        when=lambda m: m.body.get("level") in LEVELS,
        task="tell-users-about-risk",
        priority="primary",
    )
    subscription = registry.register(trigger, operator="system")
    return RiskThresholdNotice(bus=bus, registry=registry, queue=queue, subscription=subscription, deliver=deliver)


__all__ = ["LEVELS", "TOPIC", "RiskThresholdNotice", "create_risk_threshold_notice"]
