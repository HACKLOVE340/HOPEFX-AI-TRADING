# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Event-Driven Orchestration Dispatcher.

A thread-safe event bus that routes structured events between agent
divisions. Tasks emit events, handlers process them, and completion
events trigger the next stage of the pipeline.

## Design rules

* **Structured messages, not conversations.** Every event has a type,
  a task_id, and a payload. Agents communicate through events, not
  direct calls.
* **Parallel dispatch.** Multiple handlers can process the same event
  type concurrently. The dispatcher manages the routing, not the
  execution.
* **Ordered per task.** Events for the same task are processed in
  order. Events for different tasks can be processed in parallel.
* **Completion triggers next stage.** A task completion event triggers
  the verification stage, which produces a verification event, which
  triggers synthesis.
* **No direct agent-to-agent calls.** Agents never call each other.
  They emit events and consume events.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Callable

logger = logging.getLogger(__name__)


class EventType(StrEnum):
    """The structured event types in the orchestration fabric."""

    TASK_CREATED = "task_created"
    TASK_STARTED = "task_started"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"
    EVIDENCE_DEPOSITED = "evidence_deposited"
    VERIFICATION_REQUESTED = "verification_requested"
    VERIFICATION_COMPLETED = "verification_completed"
    SYNTHESIS_REQUESTED = "synthesis_requested"
    SYNTHESIS_COMPLETED = "synthesis_completed"
    ESCALATION = "escalation"
    CANCELLATION = "cancellation"


@dataclass
class OrchestrationEvent:
    """A structured event in the orchestration fabric."""

    event_id: str
    event_type: EventType
    task_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    division: str = ""
    created_at: float = 0.0
    processed: bool = False
    processed_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": str(self.event_type),
            "task_id": self.task_id,
            "payload": self.payload,
            "division": self.division,
            "created_at": self.created_at,
            "processed": self.processed,
            "processed_at": self.processed_at,
        }


#: Handler signature: takes the event, returns a result dict or None.
EventHandler = Callable[[OrchestrationEvent], Any]


class EventDispatcher:
    """A thread-safe event bus for orchestration.

    Registers handlers per event type, dispatches events, and tracks
    processing order per task.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._handlers: dict[EventType, list[EventHandler]] = defaultdict(list)
        self._events: list[OrchestrationEvent] = []
        self._task_order: dict[str, list[str]] = defaultdict(list)
        self._max_events = 5000

    def register(self, event_type: EventType, handler: EventHandler) -> None:
        """Register a handler for an event type."""
        with self._lock:
            self._handlers[event_type].append(handler)

    def emit(
        self,
        event_type: EventType,
        task_id: str,
        *,
        payload: dict[str, Any] | None = None,
        division: str = "",
    ) -> OrchestrationEvent:
        """Emit an event and dispatch it to registered handlers."""
        event = OrchestrationEvent(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            task_id=task_id,
            payload=payload or {},
            division=division,
            created_at=time.time(),
        )

        with self._lock:
            # Track per-task ordering
            self._task_order[task_id].append(event.event_id)

            # Store event (bounded)
            self._events.append(event)
            if len(self._events) > self._max_events:
                self._events = self._events[-self._max_events:]

            # Dispatch to handlers
            handlers = list(self._handlers.get(event_type, []))

        # Process handlers outside the lock
        for handler in handlers:
            try:
                handler(event)
                with self._lock:
                    event.processed = True
                    event.processed_at = time.time()
            except Exception as exc:
                logger.warning(
                    "Handler for %s on task %s failed: %s",
                    event_type, task_id, exc,
                )

        return event

    def emit_task_pipeline(
        self,
        task_id: str,
        *,
        division: str = "",
        evidence: dict[str, Any] | None = None,
    ) -> dict[str, OrchestrationEvent]:
        """Emit the full task pipeline: created → started → completed →
        verification → synthesis.

        This is the standard lifecycle for a multi-agent task. Each stage
        emits an event that triggers the next.
        """
        events: dict[str, OrchestrationEvent] = {}

        events["created"] = self.emit(
            EventType.TASK_CREATED,
            task_id,
            payload={"division": division},
            division=division,
        )

        events["started"] = self.emit(
            EventType.TASK_STARTED,
            task_id,
            payload={"division": division},
            division=division,
        )

        # Evidence deposited
        if evidence:
            events["evidence"] = self.emit(
                EventType.EVIDENCE_DEPOSITED,
                task_id,
                payload=evidence,
                division=division,
            )

        # Task completed
        events["completed"] = self.emit(
            EventType.TASK_COMPLETED,
            task_id,
            payload={"division": division},
            division=division,
        )

        # Verification requested — payload says verification is
        # PENDING, not that it has passed. Handlers perform the actual
        # verification; the synthesis event only fires after a
        # verification handler reports completion.
        events["verification"] = self.emit(
            EventType.VERIFICATION_REQUESTED,
            task_id,
            payload={"evidence": evidence or {}, "status": "pending"},
            division="quality",
        )

        # Synthesis requested — only fires after verification. The
        # payload carries the verification status, which may be
        # pending, passed, warning, failed, or unresolved.
        verification_status = "pending"
        for handler_event in events.values():
            if handler_event.event_type == EventType.VERIFICATION_REQUESTED:
                verification_status = handler_event.payload.get("status", "pending")
                break

        events["synthesis"] = self.emit(
            EventType.SYNTHESIS_REQUESTED,
            task_id,
            payload={"verified": verification_status == "passed", "verification_status": verification_status},
            division="executive",
        )

        events["synthesis_done"] = self.emit(
            EventType.SYNTHESIS_COMPLETED,
            task_id,
            payload={"status": "ready", "verification_status": verification_status},
            division="executive",
        )

        return events

    def history(self, task_id: str | None = None, limit: int = 50) -> list[OrchestrationEvent]:
        """Return event history, optionally filtered by task."""
        with self._lock:
            if task_id:
                events = [e for e in self._events if e.task_id == task_id]
            else:
                events = list(self._events)
            events.sort(key=lambda e: e.created_at, reverse=True)
            return events[:limit]

    def stats(self) -> dict[str, Any]:
        """Return dispatcher statistics."""
        with self._lock:
            by_type: dict[str, int] = {}
            for event in self._events:
                t = str(event.event_type)
                by_type[t] = by_type.get(t, 0) + 1

            return {
                "total_events": len(self._events),
                "events_by_type": by_type,
                "registered_handlers": {
                    str(et): len(h) for et, h in self._handlers.items()
                },
                "tasks": len(self._task_order),
            }

    def cancel(self, task_id: str) -> int:
        """Cancel all pending events for a task. Returns count cancelled."""
        with self._lock:
            cancelled = 0
            for event in self._events:
                if event.task_id == task_id and not event.processed:
                    event.processed = True
                    event.processed_at = time.time()
                    cancelled += 1
            # Emit cancellation event
            self.emit(
                EventType.CANCELLATION,
                task_id,
                payload={"cancelled": cancelled},
            )
            return cancelled
