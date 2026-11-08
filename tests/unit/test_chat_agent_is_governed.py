# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""WP-13: the live chat loop runs under an approved, read-only AgentSpec."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from ai.agent.registry import (
    AgentRegistry,
    AgentStatus,
    SeparationOfDutiesViolation,
    get_agent_registry,
    reset_agent_registry,
)
from ai.agent.specs import chat as chat_spec
from core.ai_tool_permissions import ToolRisk


@pytest.fixture(autouse=True)
def fresh_registry():
    reset_agent_registry(None)
    yield
    reset_agent_registry(None)


def test_spec_is_read_only_with_distinct_owner_and_approver():
    spec = chat_spec.chat_agent_spec()
    assert spec.tier is ToolRisk.READ_ONLY
    assert chat_spec.CHAT_AGENT_OWNER != chat_spec.CHAT_AGENT_APPROVER
    from ai.departments import all_actions

    risk = {a.name: a.risk for a in all_actions()}
    assert spec.allowed_tools and all(risk[t] is ToolRisk.READ_ONLY for t in spec.allowed_tools)


def test_ensure_registers_and_approves_once():
    agent_id = chat_spec.ensure_chat_agent()
    reg = get_agent_registry()
    assert reg.status(agent_id) is AgentStatus.APPROVED
    chat_spec.ensure_chat_agent()  # idempotent
    approvals = [e for e in reg.audit() if e.action == "approved"]
    assert len(approvals) == 1 and approvals[0].actor == chat_spec.CHAT_AGENT_APPROVER


def test_owner_cannot_self_approve():
    reg = AgentRegistry()
    reg.register(chat_spec.chat_agent_spec())
    with pytest.raises(SeparationOfDutiesViolation):
        reg.approve(chat_spec.CHAT_AGENT_ID, chat_spec.CHAT_AGENT_OWNER)


def test_a_suspended_chat_agent_is_not_re_approved():
    chat_spec.ensure_chat_agent()
    get_agent_registry().suspend(chat_spec.CHAT_AGENT_ID, "operator", "investigation")
    chat_spec.ensure_chat_agent()
    assert get_agent_registry().status(chat_spec.CHAT_AGENT_ID) is AgentStatus.SUSPENDED


class _Agent:
    """A model that asks for the market chart, then answers."""

    def __init__(self):
        self.calls = 0
        self.last_error = None
        self.last_response = None

    async def chat(self, message, images, **kw):
        self.calls += 1
        if self.calls == 1:
            return '<tool_call>{"tool": "market_chart", "params": {}}</tool_call>'
        return "final answer"

    def remember_exchange(self, *a, **k):
        pass


class _Bus:
    def __init__(self):
        self.invoked = []

    def invoke(self, name, **kw):
        from ai.tools.bus import ToolResult

        self.invoked.append(name)
        return ToolResult(name, True, {"available": True})


def _turn(bus):
    from ai.assistant.agentic import converse_with_tools

    return asyncio.run(converse_with_tools(_Agent(), "gold chart?", (), SimpleNamespace(subject="u1"), bus=bus))


def test_live_loop_passes_the_chat_agent_id(monkeypatch):
    """Fails if agentic.py stops passing agent_id to run_loop."""
    import ai.agent.loop as loop_mod

    seen = {}
    real = loop_mod.run_loop

    def spy(**kw):
        seen["agent_id"] = kw.get("agent_id")
        return real(**kw)

    monkeypatch.setattr(loop_mod, "run_loop", spy)
    _turn(_Bus())
    assert seen["agent_id"] == chat_spec.CHAT_AGENT_ID


def test_a_tool_outside_the_spec_is_refused_in_the_live_path(monkeypatch):
    # Register the chat agent WITHOUT market_chart: the model asks for it, the
    # department allowlist would permit it, and the spec must refuse it.
    narrowed = replace(
        chat_spec.chat_agent_spec(),
        allowed_tools=chat_spec.chat_tools() - {"assistant.market_chart"},
    )
    reg = AgentRegistry()
    reg.register(narrowed)
    reg.approve(chat_spec.CHAT_AGENT_ID, chat_spec.CHAT_AGENT_APPROVER)
    reset_agent_registry(reg)
    bus = _Bus()
    _text, outcomes = _turn(bus)
    assert "assistant.market_chart" not in bus.invoked
    assert any(not o["ok"] for o in outcomes)
    assert any(e.action == "approved" for e in reg.audit())
