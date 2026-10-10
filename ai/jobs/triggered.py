# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Bridge event-trigger queues into the bounded AI job runner.

The bus remains enqueue-only. This module drains a queue later and maps a
reviewed task name to a trusted work factory supplied by startup code. Queue
payloads never carry callables, commands, code, or authority.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

logger = logging.getLogger(__name__)

_FAILURE_LIMIT: Final[int] = 100
_MAX_PAYLOAD_TEXT_LENGTH: Final[int] = 256
_ALLOWED_PAYLOAD_KEYS: Final[frozenset[str]] = frozenset(
    {
        "task",
        "trigger",
        "message_id",
        "task_id",
        "correlation_id",
        "trigger_depth",
    }
)


@dataclass(frozen=True)
class TriggeredTask:
    """One reviewed task implementation reachable by its fixed name."""

    name: str
    prompt: str
    build: Callable[[Mapping[str, Any]], Callable[[Callable[[str], None]], Any]]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("triggered task needs a non-empty name")
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("triggered task needs a non-empty prompt")
        if not callable(self.build):
            raise TypeError("triggered task build must be callable")


@dataclass
class TriggeredTaskDispatcher:
    """Drain reviewed trigger items into JobRunner without widening authority."""

    queue: Any
    runner: Any
    tasks: Mapping[str, TriggeredTask]
    _failures: list[tuple[str, str]] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        checked: dict[str, TriggeredTask] = {}
        for name, task in dict(self.tasks).items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("triggered task registry contains an empty name")
            if not isinstance(task, TriggeredTask):
                raise TypeError(f"triggered task {name!r} is not a TriggeredTask")
            if name != task.name:
                raise ValueError("triggered task registry key does not match task name")
            checked[name] = task
        self.tasks = checked

    def _record(self, code: str, detail: str) -> None:
        logger.warning("ai.jobs.triggered: %s — %s", code, detail)
        self._failures.append((code, detail))
        if len(self._failures) > _FAILURE_LIMIT:
            del self._failures[:-_FAILURE_LIMIT]

    @staticmethod
    def _safe_payload(value: Any) -> dict[str, Any] | None:
        if not isinstance(value, Mapping):
            return None
        if set(value) - _ALLOWED_PAYLOAD_KEYS:
            return None
        out: dict[str, Any] = {}
        for key, item in value.items():
            if key == "trigger_depth":
                if type(item) is not int or item < 0:
                    return None
            else:
                if not isinstance(item, str):
                    return None
                if len(item) > _MAX_PAYLOAD_TEXT_LENGTH:
                    return None
            out[str(key)] = item
        task = out.get("task")
        if not isinstance(task, str) or not task.strip():
            return None
        return out

    def drain(self, *, max_items: int = 32) -> int:
        """Submit at most max_items reviewed tasks. Returns successful submissions."""
        if type(max_items) is not int or max_items < 1:
            raise ValueError("max_items must be a positive integer")
        submitted = 0
        for _ in range(max_items):
            item = self.queue.pop()
            if item is None:
                break
            payload = self._safe_payload(item.payload)
            if payload is None:
                self._record("invalid_payload", "queued trigger payload did not match the reviewed schema")
                continue
            task_name = payload["task"]
            task = self.tasks.get(task_name)
            if task is None:
                self._record("unknown_task", f"no reviewed triggered task named {task_name!r}")
                continue
            try:
                work = task.build(payload)
            except Exception as exc:
                self._record("task_build_failed", f"{task_name}: {type(exc).__name__}")
                continue
            if not callable(work):
                self._record("task_build_failed", f"{task_name}: build returned a non-callable")
                continue
            try:
                self.runner.submit(
                    prompt=task.prompt,
                    work=work,
                    operator=item.operator,
                    priority=item.priority,
                    correlation_id_value=payload.get("correlation_id") or None,
                )
            except Exception as exc:
                from ai.jobs.runner import QueueFull

                if isinstance(exc, QueueFull):
                    # Runner backpressure is transient. Put the reviewed item
                    # back with its ORIGINAL wait start so ageing is not reset,
                    # then stop this drain pass rather than immediately popping
                    # and hammering the same saturated runner again.
                    try:
                        self.queue.push(
                            item.id,
                            priority=item.priority,
                            operator=item.operator,
                            payload=item.payload,
                            now=item.enqueued_at,
                        )
                    except Exception as requeue_exc:
                        self._record(
                            "runner_refused_requeue_failed",
                            f"{task_name}: {type(requeue_exc).__name__}",
                        )
                    else:
                        self._record("runner_full_requeued", f"{task_name}: QueueFull")
                    break

                self._record("runner_refused", f"{task_name}: {type(exc).__name__}")
                continue
            submitted += 1
        return submitted

    def failures(self) -> tuple[tuple[str, str], ...]:
        return tuple(self._failures)


__all__ = ["TriggeredTask", "TriggeredTaskDispatcher"]
