# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def test_runtime_executes_only_allocated_read_only_tools(monkeypatch):
    from ai.agent import runtime

    calls = []

    class ToolBus:
        def invoke(self, tool, **kwargs):
            calls.append((tool, kwargs["operator"]))
            return SimpleNamespace(value={"tool": tool, "ok": True})

    class AgentBus:
        def publish(self, _message, **_kwargs):
            return SimpleNamespace(delivered=1, failed=(), fanout="in-process only", rejected="")

    monkeypatch.setattr(runtime, "build_tool_bus", lambda live_mode=False: ToolBus())
    monkeypatch.setattr(runtime, "get_agent_bus", lambda: AgentBus())

    result = asyncio.run(
        runtime.execute_read_only(
            request="status",
            tools=["system_ops.service_health", "markets_execution.query_broker_status"],
            operator="admin-1",
            deadline_s=5,
        )
    )

    assert [name for name, _op in calls] == [
        "system_ops.service_health",
        "markets_execution.query_broker_status",
    ]
    assert result["read_only_enforced"] is True
    assert result["plan"]["graph"]["complete"] is True
    assert all(row["fanout"] for row in result["tracking"])


def test_runtime_refuses_a_write_tool_before_any_handler_runs():
    from ai.agent.runtime import OrchestrationRefused, execute_read_only

    with pytest.raises(OrchestrationRefused, match="read-only"):
        asyncio.run(
            execute_read_only(
                request="do not trade",
                tools=["markets_execution.place_order"],
                operator="admin-1",
            )
        )


def test_runtime_marks_a_deadline_instead_of_waiting_forever(monkeypatch):
    import time
    from ai.agent import runtime

    class ToolBus:
        def invoke(self, tool, **kwargs):
            time.sleep(0.1)
            return SimpleNamespace(value="late")

    class AgentBus:
        def publish(self, _message, **_kwargs):
            return SimpleNamespace(delivered=0, failed=(), fanout="redis degraded: local only", rejected="")

    monkeypatch.setattr(runtime, "build_tool_bus", lambda live_mode=False: ToolBus())
    monkeypatch.setattr(runtime, "get_agent_bus", lambda: AgentBus())

    result = asyncio.run(
        runtime.execute_read_only(
            request="bounded",
            tools=["system_ops.service_health"],
            operator="admin-1",
            deadline_s=0.01,
        )
    )
    assert "deadline_exhausted" in result["errors"].values()
    assert result["plan"]["graph"]["timed_out"] == 1
