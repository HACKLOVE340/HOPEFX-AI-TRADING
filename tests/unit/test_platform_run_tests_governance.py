"""A pytest subprocess is not an approval-free read action."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from ai.agent.registry import AgentRegistry, AgentSpecInvalid
from ai.agent.specs.roster import default_roster, ensure_default_agents, roster_by_id
from ai.departments import action_by_name, permission_registry, platform_engineering
from ai.tools.bus import ToolBus, ToolDenied
from core.ai_tool_permissions import ApprovalInvocationContext, ToolPermissionRegistry, ToolRisk


NAME = "platform_engineering.run_tests"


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


def _bus(monkeypatch, *, use_real_kill_switch=False):
    permission = permission_registry().permission(NAME)
    registry = ToolPermissionRegistry([permission], version="test", approval_store=MemoryStore())
    bus = ToolBus(registry)
    bus.register(NAME, platform_engineering.run_tests)
    if not use_real_kill_switch:
        monkeypatch.setattr(bus, "_kill_switch_refusal", lambda tool: None)
    monkeypatch.setattr(bus, "_record", lambda *args: None)
    monkeypatch.setattr(bus, "_emit_execute_tool_span", lambda *args, **kwargs: None)
    return bus, registry


def test_unapproved_bus_invocation_never_reaches_runner(monkeypatch):
    import invariants.enforcement

    calls = []
    monkeypatch.setattr(
        platform_engineering,
        "_default_run",
        lambda *args: calls.append(args) or {"returncode": 0, "stdout": "", "stderr": ""},
    )
    monkeypatch.setattr(
        invariants.enforcement, "enforce_agent_action", lambda _: SimpleNamespace(blocking=False, allowed=True)
    )
    bus, registry = _bus(monkeypatch)
    # With the old READ_ONLY declaration the fake runner is invoked here.
    with pytest.raises(ToolDenied) as exc:
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, target="tests/unit/example.py")
    assert "human_approval_required" in exc.value.reason_codes
    assert calls == []
    action = action_by_name(NAME)
    assert action.risk is ToolRisk.IRREVERSIBLE
    assert action.requires_approval is True
    assert registry.permission(NAME).risk is ToolRisk.IRREVERSIBLE


def test_bound_approval_allows_fake_runner_once_and_cannot_be_replayed(monkeypatch):
    import invariants.enforcement

    calls = []
    monkeypatch.setattr(
        platform_engineering,
        "_default_run",
        lambda argv, timeout: calls.append((argv, timeout)) or {"returncode": 0, "stdout": "", "stderr": ""},
    )
    monkeypatch.setattr(
        invariants.enforcement, "enforce_agent_action", lambda _: SimpleNamespace(blocking=False, allowed=True)
    )
    bus, registry = _bus(monkeypatch)
    params = {"target": "tests/unit/example.py"}
    approval = registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    result = bus.invoke(
        NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params
    )
    assert result.value["passed"] is True
    assert len(calls) == 1
    with pytest.raises(ToolDenied):
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params)
    assert len(calls) == 1


def test_kill_switch_blocks_even_a_bound_approval(monkeypatch):
    import kill_switch

    calls = []
    monkeypatch.setattr(platform_engineering, "_default_run", lambda *args: calls.append(args))
    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: True))
    bus, registry = _bus(monkeypatch, use_real_kill_switch=True)
    params = {"target": "tests/unit/example.py"}
    approval = registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    with pytest.raises(ToolDenied) as exc:
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params)
    assert "kill_switch_active" in exc.value.reason_codes
    assert calls == []
    assert registry.verify_approval(NAME, parameters=params, requester="test", scope="test-scope", approval=approval)


def test_default_roster_excludes_action_and_injected_spec_is_rejected():
    reg = AgentRegistry()
    assert len(ensure_default_agents(reg)) == 25
    for entry in default_roster():
        assert NAME not in entry.spec.allowed_tools
        assert reg.authorize_tool(entry.spec.agent_id, NAME) is False
    spec = roster_by_id()["hopefx.agent.code_reviewer"].spec
    poisoned = replace(spec, allowed_tools=spec.allowed_tools | {NAME})
    with pytest.raises(AgentSpecInvalid, match="tools exceed tier read_only"):
        AgentRegistry().register(poisoned)


def test_assembled_bus_requires_approval_then_dispatches_only_fake_runner(monkeypatch):
    import kill_switch
    from ai import departments
    from ai.gateway import audit

    calls = []
    monkeypatch.setattr(departments, "default_approval_store", MemoryStore)
    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))
    monkeypatch.setattr(audit, "_SINK", lambda entry: True)
    monkeypatch.setattr(
        platform_engineering,
        "_default_run",
        lambda argv, timeout: calls.append((argv, timeout)) or {"returncode": 0, "stdout": "", "stderr": ""},
    )
    bus = departments.build_tool_bus()
    params = {"target": "tests/unit/example.py"}
    with pytest.raises(ToolDenied):
        bus.invoke(NAME, operator="test", allowed_actions={NAME}, **params)
    assert calls == []
    approval = bus._registry.issue_approval(NAME, parameters=params, requester="test", scope="test-scope")
    context = ApprovalInvocationContext.from_parameters(requester="test", scope="test-scope", parameters=params)
    result = bus.invoke(
        NAME, operator="test", allowed_actions={NAME}, approved=approval, approval_context=context, **params
    )
    assert result.allowed and result.value["passed"] is True
    assert len(calls) == 1
    assert any(entry["tool"] == NAME and entry["allowed"] for entry in bus.audit())
