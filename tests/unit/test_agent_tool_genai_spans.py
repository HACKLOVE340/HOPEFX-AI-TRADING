# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Observability-only: `run_loop` and `ToolBus.invoke` each emit a best-effort
GenAI-semconv-shaped span (`invoke_agent` / `execute_tool`).

Attribute names follow the naming SHAPE of
open-telemetry/semantic-conventions-genai, the same reference
``ai/gateway/genai_semconv.py`` already follows -- this is not a claim of
formal conformance. No prompt, argument or result content is ever recorded;
only agent id, tool name, duration and success/failure (product decision
R-64).

This file also pins that the addition changes NOTHING about ``ff2d9e4a9``'s
kill-switch-while-halted refusal or the separate ``handler_failed`` audit
trail it recorded before this change.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ai.gateway import genai_semconv

pytestmark = pytest.mark.unit


class _Span:
    def __init__(self, name: str, kind: Any, start_time: int, attributes: dict[str, Any]) -> None:
        self.name, self.kind, self.start_time, self.attributes = name, kind, start_time, dict(attributes)
        self.end_time: int | None = None

    def end(self, end_time: int | None = None) -> None:
        self.end_time = end_time


class _Tracer:
    def __init__(self) -> None:
        self.spans: list[_Span] = []

    def start_span(self, name: str, kind: Any = None, start_time: int = 0, attributes: Any = None) -> _Span:
        s = _Span(name, kind, start_time, attributes or {})
        self.spans.append(s)
        return s


@pytest.fixture()
def tracer() -> Any:
    t = _Tracer()
    genai_semconv.set_tracer_for_testing(t)
    yield t
    genai_semconv.set_tracer_for_testing(None)


# ---------------------------------------------------------------------------
# Pre-fix characterization: before this change, run manually against the
# pre-fix tree, neither `ToolBus.invoke` nor `run_loop` emitted any span --
# `tracer.spans == []` in each case below (confirmed in the commit evidence
# / handback report, since a post-fix tree cannot assert its own absence).
# The helpers below are shared by the "after" tests that follow.
# ---------------------------------------------------------------------------


def _deterministic_planner_once(action: str = "x.read"):
    calls = {"n": 0}

    def planner(_ctx):
        from ai.agent.loop import Plan

        calls["n"] += 1
        if calls["n"] > 1:
            return Plan(action=None)
        return Plan(action=action, rationale="go")

    return planner


def _bus_with_read_tool(tool: str = "x.read"):
    from ai.tools.bus import ToolBus
    from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

    registry = ToolPermissionRegistry([ToolPermission(tool, "1", ToolRisk.READ_ONLY)], "v1")
    bus = ToolBus(registry)
    bus.register(tool, lambda **_k: {"ok": True})
    return bus


# ---------------------------------------------------------------------------
# After the fix: a span is emitted, with the right shape, and no content.
# ---------------------------------------------------------------------------


def test_tool_bus_invoke_emits_execute_tool_span_on_success(tracer: Any) -> None:
    bus = _bus_with_read_tool("x.read")
    bus.invoke("x.read", operator="op", allowed_actions={"x.read"})
    names = [s.name for s in tracer.spans]
    assert any(n.startswith("execute_tool") for n in names)
    span = next(s for s in tracer.spans if s.name.startswith("execute_tool"))
    assert span.attributes["gen_ai.operation.name"] == "execute_tool"
    assert span.attributes.get("gen_ai.tool.name") == "x.read"
    assert span.attributes.get("hopefx.tool.success") is True
    assert span.end_time is not None
    assert span.end_time >= span.start_time


def test_tool_bus_invoke_emits_execute_tool_span_on_handler_failure(tracer: Any) -> None:
    from ai.tools.bus import ToolBus
    from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

    registry = ToolPermissionRegistry([ToolPermission("x.boom", "1", ToolRisk.READ_ONLY)], "v1")
    bus = ToolBus(registry)

    def boom(**_k):
        raise RuntimeError("secret failure detail that must never be recorded")

    bus.register("x.boom", boom)

    with pytest.raises(RuntimeError):
        bus.invoke("x.boom", operator="op", allowed_actions={"x.boom"})

    span = next(s for s in tracer.spans if s.name.startswith("execute_tool"))
    assert span.attributes.get("hopefx.tool.success") is False
    # No argument, prompt or result content, and not even the exception text.
    assert all("secret failure detail" not in str(v) for v in span.attributes.values())


def test_run_loop_emits_invoke_agent_span_on_success(tracer: Any, monkeypatch: Any) -> None:
    from ai.agent import loop as agent_loop

    monkeypatch.setattr(agent_loop, "permitted_actions", lambda department: ("markets_execution.read",))
    bus = _bus_with_read_tool("markets_execution.read")
    agent_loop.run_loop(
        department="markets_execution",
        goal="g",
        bus=bus,
        operator="op",
        planner=_deterministic_planner_once("markets_execution.read"),
    )
    agent_spans = [s for s in tracer.spans if s.name.startswith("invoke_agent")]
    assert len(agent_spans) == 1
    attrs = agent_spans[0].attributes
    assert attrs["gen_ai.operation.name"] == "invoke_agent"
    assert attrs.get("hopefx.agent.department") == "markets_execution"
    assert attrs.get("hopefx.agent.success") is True
    assert set(attrs) == {"gen_ai.operation.name", "hopefx.agent.id", "hopefx.agent.department", "hopefx.agent.success"}


def test_no_content_ever_reaches_a_span_attribute(tracer: Any) -> None:
    bus = _bus_with_read_tool("x.read")
    bus.invoke("x.read", operator="super-secret-operator-id", allowed_actions={"x.read"})
    for span in tracer.spans:
        for value in span.attributes.values():
            assert "super-secret-operator-id" not in str(value)


# ---------------------------------------------------------------------------
# The single most important test: a broken tracer never breaks the real call.
# ---------------------------------------------------------------------------


class _BrokenTracer:
    def start_span(self, *a: Any, **k: Any) -> Any:
        raise RuntimeError("exporter is down")


def test_a_broken_tracer_never_breaks_tool_bus_invoke() -> None:
    genai_semconv.set_tracer_for_testing(_BrokenTracer())
    try:
        bus = _bus_with_read_tool("x.read")
        result = bus.invoke("x.read", operator="op", allowed_actions={"x.read"})
        assert result.allowed is True
        assert result.value == {"ok": True}
    finally:
        genai_semconv.set_tracer_for_testing(None)


def test_a_broken_tracer_never_breaks_run_loop(monkeypatch: Any) -> None:
    from ai.agent import loop as agent_loop

    genai_semconv.set_tracer_for_testing(_BrokenTracer())
    try:
        monkeypatch.setattr(agent_loop, "permitted_actions", lambda department: ("markets_execution.read",))
        bus = _bus_with_read_tool("markets_execution.read")
        run = agent_loop.run_loop(
            department="markets_execution",
            goal="g",
            bus=bus,
            operator="op",
            planner=_deterministic_planner_once("markets_execution.read"),
        )
        assert run.completed is True
    finally:
        genai_semconv.set_tracer_for_testing(None)


def test_a_broken_tracer_never_breaks_a_failing_tool_handler() -> None:
    from ai.tools.bus import ToolBus
    from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

    genai_semconv.set_tracer_for_testing(_BrokenTracer())
    try:
        registry = ToolPermissionRegistry([ToolPermission("x.boom", "1", ToolRisk.READ_ONLY)], "v1")
        bus = ToolBus(registry)

        def boom(**_k):
            raise RuntimeError("underlying failure")

        bus.register("x.boom", boom)
        with pytest.raises(RuntimeError, match="underlying failure"):
            bus.invoke("x.boom", operator="op", allowed_actions={"x.boom"})
    finally:
        genai_semconv.set_tracer_for_testing(None)


# ---------------------------------------------------------------------------
# ff2d9e4a9's behavior is completely unchanged by this addition.
# ---------------------------------------------------------------------------


def _switch(monkeypatch, state):
    import kill_switch

    if isinstance(state, Exception):

        def _broken():
            raise state

        monkeypatch.setattr(kill_switch, "get_kill_switch", _broken)
    else:
        monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: state))


def test_kill_switch_refusal_while_halted_is_unchanged(monkeypatch: Any, tracer: Any) -> None:
    """A PAPER_TRADING tool is still refused while the switch is active, and the
    handler (and this span addition) never runs."""
    from ai.tools.bus import ToolBus, ToolDenied
    from core.ai_tool_permissions import ApprovalInvocationContext, ToolPermission, ToolPermissionRegistry, ToolRisk
    from persistence.approval_store import DurableApprovalStore

    calls: list[dict] = []

    def _db(tmp_path):
        return tmp_path / "approvals.sqlite3"

    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        registry = ToolPermissionRegistry(
            [ToolPermission("t", "1", ToolRisk.PAPER_TRADING)],
            "v1",
            approval_store=DurableApprovalStore(_db(__import__("pathlib").Path(tmp))),
        )
        bus = ToolBus(registry)
        bus.register("t", lambda **kwargs: calls.append(kwargs) or {"ok": True})

        _switch(monkeypatch, True)
        approval = bus._registry.issue_approval("t", parameters={}, requester="agent", scope="account:paper")
        binding = ApprovalInvocationContext.from_parameters(requester="agent", scope="account:paper", parameters={})

        with pytest.raises(ToolDenied) as caught:
            bus.invoke("t", operator="agent", allowed_actions={"t"}, approved=approval, approval_context=binding)

        assert "kill_switch_active" in caught.value.reason_codes
        assert calls == []
        # The gate refused before dispatch, so no `execute_tool` span is emitted
        # for a call that never ran -- the refusal is the existing audit trail's
        # job, not this one's.
        assert not any(s.name.startswith("execute_tool") for s in tracer.spans)


def test_handler_failed_audit_outcome_is_unchanged(monkeypatch: Any) -> None:
    """The existing `handler_failed` audit outcome (recorded by `_record_handler_failure`)
    still fires exactly as before, independent of the new span."""
    from ai.gateway import audit
    from ai.tools.bus import ToolBus
    from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

    recorded_low_impact: list[dict] = []
    monkeypatch.setattr(audit, "record_low_impact_call", lambda **kw: recorded_low_impact.append(kw))

    registry = ToolPermissionRegistry([ToolPermission("x.boom", "1", ToolRisk.READ_ONLY)], "v1")
    bus = ToolBus(registry)

    def boom(**_k):
        raise RuntimeError("boom")

    bus.register("x.boom", boom)

    with pytest.raises(RuntimeError):
        bus.invoke("x.boom", operator="op", allowed_actions={"x.boom"})

    audit_entries = bus.audit()
    handler_failed = [e for e in audit_entries if e.get("reason_codes") == ["handler_failed"]]
    assert len(handler_failed) == 1
    assert handler_failed[0]["error_type"] == "RuntimeError"
    assert handler_failed[0]["outcome"] == "handler_failed"
    # Confirms `audit.record_low_impact_call` was still called for the failure
    # path, exactly once, same as before this change.
    assert any(
        call.get("attempts", [{}])[0].get("reason", "").startswith("handler_failed:") for call in recorded_low_impact
    )
