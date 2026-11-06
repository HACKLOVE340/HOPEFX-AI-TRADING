"""The governed-task gate: request → permitted tools → streamed progress →
cancel / reconnect / restore. Read-only end to end."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.ai_core_tasks as tasks_module
from api.ai_core_tasks import MAX_VALUE_CHARS, router
from api.auth import TokenPayload, get_current_user


@contextmanager
def _client() -> Iterator[TestClient]:
    """A context-managed TestClient.

    The context manager matters: a task's runner is an asyncio task on the
    serving loop, and a bare TestClient tears that loop down with the request —
    cancelling the sweep the moment the 201 is written. Uvicorn keeps one loop
    for the process; the context-managed portal is the test equivalent.
    """
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-admin", role="admin")
    with TestClient(app) as client:
        yield client


def setup_function(_: object) -> None:
    tasks_module.reset_for_testing()


class FakeBus:
    """Records calls; scripts per-tool results or blocks, for cancel tests."""

    def __init__(self, results: dict[str, object] | None = None, block_on: str | None = None):
        self.calls: list[str] = []
        self.results = results or {}
        self.block_on = block_on
        self.release = threading.Event()
        self.blocked_reached = threading.Event()

    def invoke(self, tool, *, operator, allowed_actions, approved):  # noqa: ANN001
        self.calls.append(tool)
        if tool == self.block_on:
            self.blocked_reached.set()
            self.release.wait(timeout=10)
        if tool in self.results:
            result = self.results[tool]
            if isinstance(result, Exception):
                raise result
            return result
        from ai.tools.bus import ToolResult

        return ToolResult(tool=tool, allowed=True, value={"echo": tool, "operator": operator})


def test_unauthenticated_caller_is_refused():
    app = FastAPI()
    app.include_router(router)
    bare = TestClient(app, raise_server_exceptions=False)
    assert bare.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).status_code in (401, 403)
    assert bare.get("/api/ai-core/tasks").status_code in (401, 403)


def test_unknown_task_kind_is_refused_by_the_allowlist():
    with _client() as client:
        refused = client.post("/api/ai-core/tasks", json={"kind": "place_orders"})
    assert refused.status_code == 403
    assert "allowlist" in refused.json()["detail"]


def test_sweep_runs_real_tools_and_streams_to_a_terminal_state():
    """The honest walk through the real bus: both gates, real local reads."""
    with _client() as client:
        created = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"})
        assert created.status_code == 201
        task_id = created.json()["task"]["id"]

        final = None
        for _ in range(120):
            final = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
            if final["status"] in ("completed", "cancelled", "failed"):
                break
            time.sleep(0.1)
        assert final is not None and final["status"] == "completed", final
        assert [step["tool"] for step in final["steps"]] == [
            "system_ops.service_health",
            "data_ops.feed_health",
            "assistant.recent_incidents",
        ]
        first = final["steps"][0]
        assert first["status"] == "ok"
        assert first["allowed"] is True
        assert "available" in first["value"]


def test_cancel_is_cooperative_and_what_ran_is_kept():
    bus = FakeBus(block_on="data_ops.feed_health")
    tasks_module._build_bus = lambda: bus  # type: ignore[assignment]
    with _client() as client:
        task_id = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]

        for _ in range(100):
            record = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
            if record["steps"][1]["status"] == "running":
                break
            time.sleep(0.05)
        cancelled = client.post(f"/api/ai-core/tasks/{task_id}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["task"]["cancel_requested"] is True
        bus.release.set()

        for _ in range(100):
            record = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
            if record["status"] in ("cancelled", "completed", "failed"):
                break
            time.sleep(0.05)
        assert record["status"] == "cancelled"
        assert record["steps"][0]["status"] == "ok"          # ran, kept
        assert record["steps"][1]["status"] == "ok"          # was already in flight; finished honestly
        assert record["steps"][2]["status"] == "pending"     # never started
        assert bus.calls == ["system_ops.service_health", "data_ops.feed_health"]

        again = client.post(f"/api/ai-core/tasks/{task_id}/cancel")
        assert again.status_code == 409


def test_stream_reports_snapshot_then_terminal():
    bus = FakeBus()
    tasks_module._build_bus = lambda: bus  # type: ignore[assignment]
    with _client() as client:
        task_id = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]

        events: list[str] = []
        with client.stream("GET", f"/api/ai-core/tasks/{task_id}/stream") as response:
            assert response.headers["content-type"].startswith("text/event-stream")
            for line in response.iter_lines():
                if line.startswith("event: "):
                    events.append(line[len("event: "):])
                if "terminal" in events:
                    break
        assert events[0] == "snapshot"
        assert "terminal" in events
        assert set(events) <= {"snapshot", "progress", "notice", "terminal"}


def test_stream_delivers_progress_events_as_steps_finish():
    """A client connected at creation sees every step, not just the end.

    Regression: the generator used to jump its cursor to the step count right
    after the snapshot, so an early client never received progress events —
    the live walk caught it only because its sweep finished too fast to hide
    the gap.
    """
    bus = FakeBus(block_on="data_ops.feed_health")
    tasks_module._build_bus = lambda: bus  # type: ignore[assignment]
    with _client() as client:
        task_id = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]
        assert bus.blocked_reached.wait(timeout=10)

        events: list[str] = []

        def drain() -> None:
            with client.stream("GET", f"/api/ai-core/tasks/{task_id}/stream") as response:
                for line in response.iter_lines():
                    if line.startswith("event: "):
                        events.append(line[len("event: "):])
                    if "terminal" in events:
                        return

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        time.sleep(0.3)  # the snapshot arrives while step 2 is still in flight
        bus.release.set()
        reader.join(timeout=15)
        assert events, "the stream produced nothing"
        assert events[0] == "snapshot"
        assert events.count("progress") >= 2
        assert events[-1] == "terminal"


def test_task_list_restores_history_for_a_reconnecting_client():
    bus = FakeBus()
    tasks_module._build_bus = lambda: bus  # type: ignore[assignment]
    with _client() as client:
        first = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]
        for _ in range(100):
            if client.get(f"/api/ai-core/tasks/{first}").json()["task"]["status"] == "completed":
                break
            time.sleep(0.05)
        listing = client.get("/api/ai-core/tasks").json()["tasks"]
        assert [task["id"] for task in listing][0] == first
        assert listing[0]["status"] == "completed"
        assert listing[0]["storage"].startswith("in-process")


def test_oversized_tool_value_is_capped_and_says_so():
    class LoudBus(FakeBus):
        def invoke(self, tool, *, operator, allowed_actions, approved):  # noqa: ANN001
            from ai.tools.bus import ToolResult

            return ToolResult(tool=tool, allowed=True, value={"blob": "x" * (MAX_VALUE_CHARS + 5_000)})

    tasks_module._build_bus = lambda: LoudBus()  # type: ignore[assignment]
    with _client() as client:
        task_id = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]
        for _ in range(100):
            record = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
            if record["status"] == "completed":
                break
            time.sleep(0.05)
        step = record["steps"][0]
        assert step["truncated"] is True
        assert len(json.dumps(step["value"])) <= MAX_VALUE_CHARS + 64


def test_missing_task_is_404():
    with _client() as client:
        assert client.get("/api/ai-core/tasks/nope").status_code == 404
        assert client.post("/api/ai-core/tasks/nope/cancel").status_code == 404


def test_error_step_is_reported_and_the_task_completes_honest():
    bus = FakeBus(results={"data_ops.feed_health": RuntimeError("probe")})
    tasks_module._build_bus = lambda: bus  # type: ignore[assignment]
    with _client() as client:
        task_id = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]
        for _ in range(100):
            record = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
            if record["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)
        assert record["status"] == "completed"
        assert record["steps"][1]["status"] == "error"
        assert record["steps"][1]["error"] == "RuntimeError"
        assert record["steps"][2]["status"] == "ok"  # a failed step does not stop the sweep
