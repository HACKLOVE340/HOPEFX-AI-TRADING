# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Bounded operational notices for failed AI health sweeps.

A trigger only enqueues a notice. The sweep drains it outside the bus callback;
neither the subscriber nor this module can execute an agent tool.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from ai.bus.agent_bus import AgentBus, Subscription
from ai.bus.triggers import Trigger, TriggerRegistry
from ai.hub.contracts import AgentMessage
from ai.jobs.priority import AgeingPriorityQueue

TOPIC = "health.sweep.failed"
_DEPARTMENT = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


@dataclass
class HealthFailureNotice:
    bus: AgentBus
    registry: TriggerRegistry
    queue: AgeingPriorityQueue
    subscription: Subscription
    activity: Callable[[str], None]
    _closed: bool = False

    def publish(self, department: str, reason: str) -> None:
        """Emit only a safe department label; raw failure text stays in logs."""
        if self._closed:
            return
        safe_department = department if _DEPARTMENT.fullmatch(department) else "unknown"
        self.bus.publish(
            AgentMessage(
                task_id=f"{safe_department}:{uuid.uuid4()}",
                sender="health.sweep",
                recipient=TOPIC,
                body={"department": safe_department, "outcome": "failed"},
            ),
            operator="system",
        )

    def drain(self) -> int:
        """Report queued notices after the bus has finished delivery."""
        if self._closed:
            return 0
        count = 0
        while (item := self.queue.pop()) is not None:
            label = item.payload["task_id"].split(":", 1)[0]
            department = label if _DEPARTMENT.fullmatch(label) else "unknown"
            self.activity(f"AI health sweep stopped for {department}; review the sweep log")
            count += 1
        return count

    def close(self) -> None:
        if not self._closed:
            self.bus.unsubscribe(self.subscription)
            self._closed = True


def create_health_failure_notice(
    bus: AgentBus, activity: Callable[[str], None], *, max_queued: int = 32
) -> HealthFailureNotice:
    """Attach one system-scoped trigger; no other operator can feed it."""
    queue = AgeingPriorityQueue(max_queued=max_queued)
    registry = TriggerRegistry(bus, queue)
    trigger = Trigger(
        name="health-failure", topic=TOPIC, when=lambda m: m.body.get("outcome") == "failed", task="review-health-sweep"
    )
    subscription = registry.register(trigger, operator="system")
    return HealthFailureNotice(bus=bus, registry=registry, queue=queue, subscription=subscription, activity=activity)
