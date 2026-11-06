"""Governed read-only tasks for the AI Core — the end-to-end agent gate.

The tools endpoint (`api.ai_core_actions.execute_safe_tool`) answers one
invocation, synchronously, with no task identity: an operator cannot watch
progress, cancel a sweep halfway, or reopen a finished result after a reload.
The capability inventory names exactly this gap as the first agent-integration
gate: request → permitted tool → streamed progress → verified result panel,
with cancel/reconnect/restore.

This module is that gate, and nothing more:

* the only task kind is a fixed, read-only sweep through three ToolBus
  actions that are already allowlisted for the AI Core surface;
* every step still passes both gates — the permission registry and the
  constitutional invariants — through `ai.departments.build_tool_bus`,
  exactly as a one-shot call does;
* no arguments reach a tool from the caller; there is nothing to inject;
* progress streams to the operator as typed server-sent events; the same
  state is readable as plain GETs, so a reconnecting client restores rather
  than re-runs;
* cancel is cooperative and checked at step boundaries — a tool already
  running is allowed to finish honestly and its result is kept;
* history lives with this process (bounded, oldest terminal task evicted).
  Cross-restart durability is deliberately NOT claimed; the task list says
  so on its face rather than pretending.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api.auth import TokenPayload, require_role

router = APIRouter(prefix="/api/ai-core", tags=["AI Core governed tasks"])

#: The sweep's steps — all three are in the read-only allowlist the actions
#: router already serves, and all three answer from local measurements (no
#: model provider, no broker, no external fetch), so the gate can be walked
#: in a sandbox honestly.
TASK_STEPS: dict[str, tuple[str, ...]] = {
    "platform_health_sweep": (
        "system_ops.service_health",
        "data_ops.feed_health",
        "assistant.recent_incidents",
    )
}

#: Terminal-task history bound. Beyond this the oldest finished task is
#: evicted; running tasks are never evicted.
MAX_TASKS = 32

#: A step's stored value is capped, with the truncation stated rather than
#: silent — a panel that quietly drops fields would be lying by omission.
MAX_VALUE_CHARS = 20_000

_TERMINAL = frozenset({"completed", "cancelled", "failed"})


def _build_bus():
    # Imported here so tests can monkeypatch the bus a task will use without
    # importing the departments package at module-load time.
    from ai.departments import build_tool_bus

    return build_tool_bus(live_mode=False)


@dataclass
class TaskRecord:
    id: str
    kind: str
    operator: str
    created_at: str
    status: str = "running"
    steps: list[dict[str, Any]] = field(default_factory=list)
    cancel_requested: bool = False
    terminal_at: str | None = None
    error: str | None = None

    def snapshot(self) -> dict[str, Any]:
        """The JSON face of this task — the only shape any consumer sees."""
        return {
            "id": self.id,
            "kind": self.kind,
            "operator": self.operator,
            "created_at": self.created_at,
            "status": self.status,
            "cancel_requested": self.cancel_requested,
            "terminal_at": self.terminal_at,
            "error": self.error,
            "steps": [dict(step) for step in self.steps],
            "storage": "in-process history; ends with the API process",
        }


class _TaskRegistry:
    """In-process task store. One event loop, so a plain dict is the lock."""

    def __init__(self) -> None:
        self._tasks: dict[str, TaskRecord] = {}
        self._order: list[str] = []
        self._runners: dict[str, asyncio.Task[None]] = {}
        # Per-task waiters: SSE generators await this; runners set it.
        self._wake: dict[str, asyncio.Event] = {}

    def _wake_event(self, task_id: str) -> asyncio.Event:
        event = self._wake.get(task_id)
        if event is None:
            event = asyncio.Event()
            self._wake[task_id] = event
        return event

    def notify(self, task_id: str) -> None:
        self._wake_event(task_id).set()

    async def wait(self, task_id: str, timeout: float) -> None:
        event = self._wake_event(task_id)
        try:
            await asyncio.wait_for(event.wait(), timeout)
        except TimeoutError:
            pass
        event.clear()

    def create(self, kind: str, operator: str) -> TaskRecord:
        record = TaskRecord(
            id=uuid.uuid4().hex,
            kind=kind,
            operator=operator,
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
            steps=[
                {"tool": tool, "status": "pending"} for tool in TASK_STEPS[kind]
            ],
        )
        self._tasks[record.id] = record
        self._order.append(record.id)
        self._evict()
        return record

    def _evict(self) -> None:
        while len(self._order) > MAX_TASKS:
            for task_id in list(self._order):
                record = self._tasks[task_id]
                if record.status in _TERMINAL and self._runners.get(task_id) is None:
                    self._order.remove(task_id)
                    self._tasks.pop(task_id, None)
                    self._wake.pop(task_id, None)
                    break
            else:
                return

    def get(self, task_id: str) -> TaskRecord | None:
        return self._tasks.get(task_id)

    def list(self) -> list[TaskRecord]:
        return [self._tasks[task_id] for task_id in reversed(self._order)]

    def track(self, task_id: str, runner: asyncio.Task[None]) -> None:
        self._runners[task_id] = runner

    def reap(self, task_id: str) -> None:
        self._runners.pop(task_id, None)
        self.notify(task_id)


_REGISTRY = _TaskRegistry()


def reset_for_testing() -> None:
    """Drop every task and stop every runner. Tests only."""
    for runner in list(_REGISTRY._runners.values()):
        runner.cancel()
    _REGISTRY._tasks.clear()
    _REGISTRY._order.clear()
    _REGISTRY._runners.clear()
    _REGISTRY._wake.clear()


def _cap_value(value: Any) -> dict[str, Any]:
    text = json.dumps(value, default=str, sort_keys=True)
    if len(text) <= MAX_VALUE_CHARS:
        return {"value": value, "truncated": False}
    return {"value": text[:MAX_VALUE_CHARS], "truncated": True}


async def _run_task(record: TaskRecord) -> None:
    bus = _build_bus()
    allowed_actions = {step["tool"] for step in record.steps}
    try:
        for index, step in enumerate(record.steps):
            if record.cancel_requested:
                record.status = "cancelled"
                record.terminal_at = datetime.now(UTC).isoformat(timespec="seconds")
                _REGISTRY.notify(record.id)
                return
            step["status"] = "running"
            _REGISTRY.notify(record.id)
            try:
                result = await asyncio.to_thread(
                    bus.invoke,
                    step["tool"],
                    operator=record.operator,
                    allowed_actions=allowed_actions,
                    approved=False,
                )
                payload = {
                    "allowed": result.allowed,
                    "reason_codes": list(result.reason_codes),
                }
                if result.allowed:
                    payload.update(_cap_value(result.value))
                    step["status"] = "ok"
                else:
                    step["status"] = "refused"
            except Exception as exc:  # noqa: BLE001 — the step fails, the task reports it
                payload = {"error": type(exc).__name__}
                step["status"] = "error"
            step.update(payload)
            step["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
            _REGISTRY.notify(record.id)
        record.status = "cancelled" if record.cancel_requested else "completed"
        record.terminal_at = datetime.now(UTC).isoformat(timespec="seconds")
    except asyncio.CancelledError:
        record.status = "cancelled"
        record.terminal_at = datetime.now(UTC).isoformat(timespec="seconds")
        raise
    except Exception as exc:  # noqa: BLE001 — the task names its failure
        record.status = "failed"
        record.error = type(exc).__name__
        record.terminal_at = datetime.now(UTC).isoformat(timespec="seconds")
    finally:
        _REGISTRY.notify(record.id)
        _REGISTRY.reap(record.id)


class TaskCreateRequest(BaseModel):
    kind: str


def _admin(user: TokenPayload = Depends(require_role("admin"))) -> TokenPayload:
    return user


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(
    body: TaskCreateRequest, user: TokenPayload = Depends(_admin)
) -> dict[str, Any]:
    if body.kind not in TASK_STEPS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Task kind is not in the read-only AI Core allowlist.",
        )
    record = _REGISTRY.create(body.kind, operator=user.sub)
    runner = asyncio.create_task(_run_task(record), name=f"ai-core-task-{record.id}")
    _REGISTRY.track(record.id, runner)
    _REGISTRY.notify(record.id)
    return {"task": record.snapshot()}


@router.get("/tasks")
async def list_tasks(_: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    return {"tasks": [record.snapshot() for record in _REGISTRY.list()]}


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, _: TokenPayload = Depends(_admin)) -> dict[str, Any]:
    record = _REGISTRY.get(task_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such task.")
    return {"task": record.snapshot()}


@router.post("/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: str, user: TokenPayload = Depends(_admin)
) -> dict[str, Any]:
    record = _REGISTRY.get(task_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such task.")
    if record.status in _TERMINAL:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Task already finished."
        )
    record.cancel_requested = True
    _REGISTRY.notify(task_id)
    return {"task": record.snapshot()}


@router.get("/tasks/{task_id}/stream")
async def stream_task(task_id: str, _: TokenPayload = Depends(_admin)) -> StreamingResponse:
    record = _REGISTRY.get(task_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such task.")

    async def events():
        # The snapshot carries the state at connect time; progress events then
        # replay from index 0 — they are idempotent step facts, so a client
        # that connects late still converges, and one that connects at
        # creation still sees every step as it happens.
        sent = 0
        yield f"event: snapshot\ndata: {json.dumps(record.snapshot())}\n\n"
        while True:
            if record.cancel_requested and record.status == "running":
                yield "event: notice\ndata: {\"cancel_requested\": true}\n\n"
            while sent < len(record.steps):
                yield (
                    "event: progress\ndata: "
                    + json.dumps(
                        {"index": sent, "step": record.steps[sent], "status": record.status}
                    )
                    + "\n\n"
                )
                sent += 1
            if record.status in _TERMINAL:
                yield (
                    "event: terminal\ndata: "
                    + json.dumps({"status": record.status, "error": record.error})
                    + "\n\n"
                )
                return
            await _REGISTRY.wait(task_id, timeout=1.0)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
