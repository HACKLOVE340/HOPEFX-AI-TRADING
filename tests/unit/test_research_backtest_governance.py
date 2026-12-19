"""The in-process backtest is not an approval-free read action."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from ai import departments
from ai.agent.registry import AgentRegistry, AgentSpecInvalid
from ai.agent.specs.roster import default_roster, ensure_default_agents, roster_by_id
from ai.tools.bus import ToolDenied
from core.ai_tool_permissions import ApprovalInvocationContext, ToolRisk

NAME = "research_intelligence.run_backtest"


class MemoryStore:
    def __init__(self):
        self.record = None

    def issue(self, **record):
        self.record = record

    def is_active(self, **record):
        return self.record is not None and all(
            self.record[key] == value for key, value in record.items() if key != "now"
        )

    def consume(self, **record):
        if not self.is_active(**record):
            return False
        self.record = None
        return True


@pytest.fixture
def assembled(monkeypatch):
    import backtesting.cli_runner as runner
    import kill_switch
    from ai.gateway import audit

    calls = []
    monkeypatch.setattr(departments, "default_approval_store", MemoryStore)
    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))
    monkeypatch.setattr(audit, "_SINK", lambda entry: True)
    monkeypatch.setattr(runner, "run_backtest", lambda **kwargs: calls.append(kwargs) or {"test_report": True})
    return departments.build_tool_bus(), calls


def test_unapproved_backtest_does_not_reach_fake_runner(assembled):
    bus, calls = assembled
    with pytest.raises(ToolDenied) as exc:
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, strategy="ma", symbol="TEST")
    assert "human_approval_required" in exc.value.reason_codes
    assert calls == []
    action = departments.action_by_name(NAME)
    permission = bus._registry.permission(NAME)
    assert action.risk is ToolRisk.IRREVERSIBLE and action.requires_approval is True
    assert permission.risk is ToolRisk.IRREVERSIBLE and permission.requires_approval is True


def test_bound_approval_dispatches_fake_once_and_rejects_replay_and_changed_path(assembled):
    bus, calls = assembled
    params = {"strategy": "ma", "symbol": "XAUUSD", "data_file": "data/XAUUSD_5Y.csv"}
    approval = bus._registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    with pytest.raises(ToolDenied):
        bus.invoke(
            NAME,
            operator="test",
            allowed_actions={NAME},
            approved=approval,
            approval_context=context,
            **{**params, "data_file": "other.csv"},
        )
    assert not calls
    result = bus.invoke(
        NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params
    )
    assert result.value["available"] is True
    assert calls == [params]
    with pytest.raises(ToolDenied):
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params)
    assert len(calls) == 1


def test_active_kill_switch_refuses_bound_backtest_without_consuming_approval(assembled, monkeypatch):
    import kill_switch

    bus, calls = assembled
    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: True))
    params = {"strategy": "ma", "symbol": "TEST"}
    approval = bus._registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    with pytest.raises(ToolDenied) as exc:
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params)
    assert "kill_switch_active" in exc.value.reason_codes
    assert not calls
    assert bus._registry.verify_approval(
        NAME, parameters=params, requester="test", scope="test-scope", approval=approval
    )


def test_read_only_roster_cannot_authorize_backtest():
    registry = AgentRegistry()
    assert len(ensure_default_agents(registry)) == 25
    for entry in default_roster():
        assert NAME not in entry.spec.allowed_tools
        assert registry.authorize_tool(entry.spec.agent_id, NAME) is False
    spec = roster_by_id()["hopefx.agent.research_scientist"].spec
    with pytest.raises(AgentSpecInvalid, match="tools exceed tier read_only"):
        AgentRegistry().register(replace(spec, allowed_tools=spec.allowed_tools | {NAME}))


def test_approval_for_an_unsupported_path_does_not_reach_runner(assembled):
    bus, calls = assembled
    params = {"strategy": "ma", "symbol": "TEST", "data_file": "/etc/passwd"}
    approval = bus._registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    result = bus.invoke(
        NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params
    )
    assert result.value == {"available": False, "reason": "unsupported_data_file"}
    assert not calls
    # The bus consumes authorization before calling the handler, even if the
    # handler subsequently refuses the dataset.
    with pytest.raises(ToolDenied):
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params)


def test_approval_for_unsupported_strategy_does_not_reach_runner(assembled):
    bus, calls = assembled
    params = {"strategy": "bogus", "symbol": "TEST"}
    approval = bus._registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    result = bus.invoke(
        NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params
    )
    assert result.value == {"available": False, "reason": "unsupported_strategy"}
    assert not calls
    with pytest.raises(ToolDenied):
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params)


def test_approval_for_unsupported_symbol_does_not_reach_runner(assembled):
    bus, calls = assembled
    params = {"strategy": "ma", "symbol": "EURUSD"}
    approval = bus._registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    result = bus.invoke(
        NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params
    )
    assert result.value == {"available": False, "reason": "unsupported_symbol"}
    assert not calls
    with pytest.raises(ToolDenied):
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params)
