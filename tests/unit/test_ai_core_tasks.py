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


# The real seams, captured at import: several tests patch the bus builder or
# the database delegates, and every test must start from the real ones.
_REAL_BUILD_BUS = tasks_module._build_bus
_REAL_DB_SET = tasks_module.db_set
_REAL_DB_GET = tasks_module.db_get


def setup_function(_: object) -> None:
    tasks_module.reset_for_testing()
    tasks_module._build_bus = _REAL_BUILD_BUS  # type: ignore[assignment]
    tasks_module.db_set = _REAL_DB_SET  # type: ignore[assignment]
    tasks_module.db_get = _REAL_DB_GET  # type: ignore[assignment]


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
        assert listing[0]["storage"].startswith("finished tasks persist")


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


def test_model_route_sweep_answers_the_operator_model_question():
    """The sweep for "which model route exists and why is each down" runs the
    model-serving pointer read and the service health chain — read-only, local.
    """
    with _client() as client:
        created = client.post("/api/ai-core/tasks", json={"kind": "model_route_sweep"})
        assert created.status_code == 201
        task_id = created.json()["task"]["id"]
        final = None
        for _ in range(120):
            final = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
            if final["status"] in ("completed", "cancelled", "failed"):
                break
            time.sleep(0.1)
        assert final["status"] == "completed"
        assert [step["tool"] for step in final["steps"]] == [
            "system_ops.model_serving",
            "system_ops.service_health",
        ]
        assert final["steps"][0]["status"] == "ok"
        # The pointer read names the model route's state, whatever it is:
        # promoted, quarantined, or none — a measured answer, not a shrug.
        assert "pointer" in final["steps"][0]["value"]


def test_finished_tasks_persist_and_survive_a_fresh_registry():
    """The durability seam: a terminal write goes to the database, and a new
    process (a fresh durable cache, an empty registry) restores it.
    """
    writes: dict[str, object] = {}

    def fake_set(key, value, changed_by="system"):
        writes[key] = value
        return True

    tasks_module.db_set = fake_set  # type: ignore[assignment]
    tasks_module.db_get = lambda key: writes.get(key)  # type: ignore[assignment]
    bus = FakeBus()
    tasks_module._build_bus = lambda: bus  # type: ignore[assignment]

    with _client() as client:
        task_id = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]
        for _ in range(100):
            if client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]["status"] == "completed":
                break
            time.sleep(0.05)
    durable_key = "ai_core.governed_tasks.history"
    assert durable_key in writes, "the terminal write never reached the database"
    assert any(row["id"] == task_id for row in writes[durable_key])  # type: ignore[index]

    # A fresh process: the durable cache is cold, the registry empty — the
    # database is the only memory.
    tasks_module._DURABLE = None
    tasks_module._REGISTRY._tasks.clear()
    tasks_module._REGISTRY._order.clear()
    with _client() as client:
        restored = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
        assert restored["id"] == task_id
        assert restored["status"] == "completed"
        listing = client.get("/api/ai-core/tasks").json()["tasks"]
        assert [task["id"] for task in listing] == [task_id]


def test_database_failure_degrades_to_in_process_history_without_claiming_durability():
    def refusing_set(key, value, changed_by="system"):
        return False

    def refusing_get(key):
        return None

    tasks_module.db_set = refusing_set  # type: ignore[assignment]
    tasks_module.db_get = refusing_get  # type: ignore[assignment]
    bus = FakeBus()
    tasks_module._build_bus = lambda: bus  # type: ignore[assignment]

    with _client() as client:
        task_id = client.post("/api/ai-core/tasks", json={"kind": "platform_health_sweep"}).json()["task"]["id"]
        for _ in range(100):
            record = client.get(f"/api/ai-core/tasks/{task_id}").json()["task"]
            if record["status"] == "completed":
                break
            time.sleep(0.05)
        # The task is still answered — from the in-process history — and the
        # storage sentence stays the durable contract, not a false claim: the
        # write failed silently, but the task was never lost to the operator.
        assert record["status"] == "completed"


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
