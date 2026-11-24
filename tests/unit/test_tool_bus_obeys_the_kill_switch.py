# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""AI-12 / SEC-03 (Lane 1 item 7): the AI tool bus obeys the kill switch.

Nothing in ``ai/tools/bus.py`` consulted the kill switch, so with trading halted an
agent could still invoke a paper-trading, live-trading or irreversible tool. The
bus now refuses every tool above READ_ONLY while the switch is active, and also
when the switch cannot be read. READ_ONLY lookups stay available, because an
operator needs them most during a halt. The refusal comes before the approval
check, so a halted call does not use up an approval.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _approval_db(tmp_path, monkeypatch):
    """A durable approval store and an acknowledging audit sink, both test-local."""
    from ai.gateway import audit

    monkeypatch.setattr(pytest, "_tool_bus_approval_db", tmp_path / "approvals.sqlite3", raising=False)
    monkeypatch.setattr(audit, "_SINK", lambda entry: True)


def _bus(risk):
    from ai.tools.bus import ToolBus
    from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry
    from persistence.approval_store import DurableApprovalStore

    registry = ToolPermissionRegistry(
        [ToolPermission("t", "1", risk)],
        "v1",
        approval_store=DurableApprovalStore(pytest._tool_bus_approval_db),
    )
    bus = ToolBus(registry)
    calls = []

    def handler(**kwargs):
        calls.append(kwargs)
        return {"ok": True}

    bus.register("t", handler, allowed_actions={"t"})
    return bus, calls


def _approved_call(bus, tool="t"):
    """Invoke with a real, bound approval, so only the kill switch can refuse it."""
    from core.ai_tool_permissions import ApprovalInvocationContext

    approval = bus._registry.issue_approval(tool, parameters={}, requester="agent", scope="account:paper")
    binding = ApprovalInvocationContext.from_parameters(requester="agent", scope="account:paper", parameters={})
    return bus.invoke(tool, operator="agent", allowed_actions={tool}, approved=approval, approval_context=binding)


def test_control_an_approved_paper_tool_runs_when_the_switch_is_off(monkeypatch):
    from core.ai_tool_permissions import ToolRisk

    bus, calls = _bus(ToolRisk.PAPER_TRADING)
    _switch(monkeypatch, False)
    _approved_call(bus)
    assert len(calls) == 1


def _switch(monkeypatch, state):
    import kill_switch

    if isinstance(state, Exception):

        def _broken():
            raise state

        monkeypatch.setattr(kill_switch, "get_kill_switch", _broken)
    else:
        monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: state))


@pytest.mark.parametrize("risk_name", ["PAPER_TRADING"])
def test_a_trading_tool_is_refused_while_the_switch_is_active(monkeypatch, risk_name):
    from ai.tools.bus import ToolDenied
    from core.ai_tool_permissions import ToolRisk

    bus, calls = _bus(ToolRisk[risk_name])
    _switch(monkeypatch, True)
    with pytest.raises(ToolDenied) as caught:
        _approved_call(bus)
    assert "kill_switch_active" in caught.value.reason_codes
    assert calls == []


@pytest.mark.parametrize("state", [RuntimeError("unreadable"), "yes", None])
def test_an_unreadable_switch_refuses_a_trading_tool(monkeypatch, state):
    from ai.tools.bus import ToolDenied
    from core.ai_tool_permissions import ToolRisk

    bus, calls = _bus(ToolRisk.PAPER_TRADING)
    _switch(monkeypatch, state)
    with pytest.raises(ToolDenied) as caught:
        _approved_call(bus)
    assert "kill_switch_unreadable" in caught.value.reason_codes
    assert calls == []


def test_a_read_only_tool_still_runs_while_the_switch_is_active(monkeypatch):
    from core.ai_tool_permissions import ToolRisk

    bus, calls = _bus(ToolRisk.READ_ONLY)
    _switch(monkeypatch, True)
    bus.invoke("t", operator="agent", allowed_actions={"t"})
    assert len(calls) == 1


def test_a_halt_refusal_is_recorded(monkeypatch):
    from ai.tools.bus import ToolDenied
    from core.ai_tool_permissions import ToolRisk

    bus, _calls = _bus(ToolRisk.PAPER_TRADING)
    _switch(monkeypatch, True)
    recorded = []
    monkeypatch.setattr(bus, "_record_refusal", lambda tool, operator, codes: recorded.append(codes))
    with pytest.raises(ToolDenied):
        _approved_call(bus)
    assert recorded and "kill_switch_active" in recorded[0]
