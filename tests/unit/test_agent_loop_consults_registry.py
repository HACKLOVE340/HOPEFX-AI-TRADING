# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Domain 31: the agent loop consults the governed agent registry.

`ai/agent/registry.py` existed and nothing read it. With `agent_id`,
`run_loop` must resolve the agent before the planner runs, authorize every tool
against the agent's own spec before the bus, and take the stricter of the
spec's and the caller's bounds. Without `agent_id` the loop is unchanged.

The specs below are TEST fixtures only; no agent is seeded in production.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean():
    from ai.agent.registry import reset_agent_registry
    from ai.memory import store

    store.reset_for_testing()
    reset_agent_registry()
    yield
    reset_agent_registry()
    store.reset_for_testing()


DEPT = "risk_compliance"


def _tools():
    from ai.agent.loop import permitted_actions

    tools = permitted_actions(DEPT)
    assert len(tools) >= 2, "fixture needs two read-only tools in this department"
    return tools


def _spec(agent_id="test-agent", *, tools, max_budget=10.0, timeout=30.0):
    from ai.agent.registry import AgentSpec, MemoryPolicy
    from core.ai_tool_permissions import ToolRisk

    return AgentSpec(
        agent_id=agent_id,
        purpose="test fixture",
        owner="test-owner",
        model_route="test-route",
        allowed_tools=frozenset(tools),
        tier=ToolRisk.READ_ONLY,
        max_budget=max_budget,
        timeout_seconds=timeout,
        memory_policy=MemoryPolicy.NONE,
        stop_condition="planner finished",
        version="1",
    )


def _shared(spec, *, approve=True):
    from ai.agent.registry import get_agent_registry

    reg = get_agent_registry()
    reg.register(spec)
    if approve:
        reg.approve(spec.agent_id, "test-approver")
    return reg


class _CountingBus:
    def __init__(self):
        from ai.departments import build_tool_bus

        self._bus = build_tool_bus(live_mode=False)
        self.calls: list[str] = []

    def invoke(self, action, **kw):
        self.calls.append(action)
        return self._bus.invoke(action, **kw)


def _planner(*tools):
    queue = list(tools)

    def planner(_context):
        from ai.agent.loop import Plan

        return Plan(action=queue.pop(0) if queue else None, rationale="next")

    planner.asked = 0
    return planner


def _run(bus, planner, *, budget=None, **kw):
    from ai.agent.loop import LoopBudget, run_loop

    return run_loop(
        department=DEPT,
        goal="check",
        bus=bus,
        operator="owner",
        planner=planner,
        budget=budget or LoopBudget(max_steps=6, max_tool_calls=4, max_seconds=5.0),
        **kw,
    )


def test_shared_registry_is_one_object_and_empty_by_default():
    from ai.agent.registry import get_agent_registry

    assert get_agent_registry() is get_agent_registry()
    assert get_agent_registry().list() == []


def test_unapproved_agent_is_refused_before_any_tool_runs():
    tools = _tools()
    _shared(_spec(tools=tools), approve=False)
    bus = _CountingBus()
    asked = []

    def planner(ctx):
        asked.append(ctx)
        from ai.agent.loop import Plan

        return Plan(action=tools[0])

    run = _run(bus, planner, agent_id="test-agent")
    assert run.stopped_reason == "agent_not_approved"
    assert run.completed is False
    assert bus.calls == [] and asked == []
    assert any(s.phase == "govern" and "refused" in s.detail for s in run.steps)


def test_unknown_agent_is_refused():
    bus = _CountingBus()
    run = _run(bus, _planner(_tools()[0]), agent_id="nobody")
    assert run.stopped_reason == "agent_not_approved"
    assert bus.calls == []


def test_tool_outside_spec_is_denied_and_recorded():
    tools = _tools()
    _shared(_spec(tools=[tools[0]]))
    bus = _CountingBus()
    run = _run(bus, _planner(tools[0], tools[1]), agent_id="test-agent")
    assert bus.calls == [tools[0]]
    assert run.stopped_reason == "agent_tool_not_permitted"
    assert run.completed is False
    denials = [s for s in run.steps if s.phase == "govern" and tools[1] in s.detail]
    assert denials, run.steps


def test_stricter_spec_budget_wins():
    tools = _tools()
    _shared(_spec(tools=tools, max_budget=1.0, timeout=30.0))
    bus = _CountingBus()
    run = _run(bus, _planner(tools[0], tools[1]), agent_id="test-agent")
    assert bus.calls == [tools[0]]
    assert run.stopped_reason == "tool_call_budget_exhausted"


def test_stricter_caller_budget_wins():
    from ai.agent.loop import LoopBudget

    tools = _tools()
    _shared(_spec(tools=tools, max_budget=10.0))
    bus = _CountingBus()
    run = _run(
        bus,
        _planner(tools[0], tools[1]),
        budget=LoopBudget(max_steps=6, max_tool_calls=1, max_seconds=5.0),
        agent_id="test-agent",
    )
    assert bus.calls == [tools[0]]
    assert run.stopped_reason == "tool_call_budget_exhausted"


def test_spec_timeout_caps_the_run(monkeypatch):
    from ai.agent import loop

    tools = _tools()
    _shared(_spec(tools=tools, timeout=0.5))
    seen = []

    def planner(ctx):
        seen.append(ctx.remaining_seconds)
        return loop.Plan(action=None)

    run = _run(_CountingBus(), planner, agent_id="test-agent")
    assert run.completed is True
    assert seen and seen[0] <= 0.5


def test_approved_agent_runs_to_completion():
    tools = _tools()
    _shared(_spec(tools=tools))
    bus = _CountingBus()
    run = _run(bus, _planner(tools[0]), agent_id="test-agent")
    assert run.completed is True and bus.calls == [tools[0]]


def test_absent_agent_id_is_unchanged_even_with_an_empty_registry():
    tools = _tools()
    bus = _CountingBus()
    run = _run(bus, _planner(tools[0], tools[1]))
    assert run.completed is True
    assert bus.calls == [tools[0], tools[1]]
    assert all(s.phase != "govern" for s in run.steps)


def test_handoff_honours_an_agent_approved_in_the_shared_registry(monkeypatch):
    from ai.agent.orchestrator import Step
    from ai.assistant.handoff import hand_off
    from ai.bus import agent_bus as agent_bus_mod
    from ai.departments import permission_registry
    from ai.tools.bus import ToolBus

    calls: list[str] = []
    bus = ToolBus(permission_registry())
    bus.register(
        "system_ops.service_health",
        lambda **_: calls.append("health") or {"api": "up"},
        allowed_actions={"system_ops.service_health"},
    )
    monkeypatch.setattr("ai.assistant.agentic._default_bus", lambda: bus)
    agent_bus_mod.reset_for_testing()
    _shared(_spec("chat-orchestrator", tools=["system_ops.service_health"]))
    steps = (Step(task_id="health", department="system_ops", action="service_health"),)
    try:
        out = hand_off("is the api up?", steps, operator="op-a", agent_id="chat-orchestrator")
    finally:
        agent_bus_mod.reset_for_testing()
    assert calls == ["health"], out
    assert out["refused"] == []
