"""smolagents bridge (HF plan item 14): governed tools only, never a CodeAgent."""

from __future__ import annotations

import sys
import types

import pytest

from ai.agent.registry import AgentRegistry, AgentSpec, MemoryPolicy
from ai.frameworks._core import FrameworkGovernanceError, FrameworkUnavailable
from ai.tools.bus import ToolBus
from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

READ = "data_ops.feed_health"


class _FakeTool:
    """Mimics smolagents.Tool's contract: subclass attributes, forward(), __call__."""

    def __init__(self):
        assert isinstance(self.name, str) and self.name.isidentifier()
        assert set(self.inputs) == {"arguments_json"} and self.output_type == "string"

    def __call__(self, *a, **k):
        return self.forward(*a, **k)


@pytest.fixture
def fake_smolagents(monkeypatch):
    mod = types.ModuleType("smolagents")
    mod.Tool = _FakeTool
    mod.CodeAgent = object
    monkeypatch.setitem(sys.modules, "smolagents", mod)
    return mod


@pytest.fixture
def gov():
    reg = AgentRegistry({READ: ToolRisk.READ_ONLY}, clock=lambda: 1.0)
    spec = AgentSpec(
        agent_id="ext.reader", purpose="reader", owner="alice", model_route="local/test",
        allowed_tools=frozenset({READ}), tier=ToolRisk.READ_ONLY, max_budget=10, timeout_seconds=30,
        memory_policy=MemoryPolicy.SESSION, stop_condition="one answer", version="1.0.0",
    )  # fmt: skip
    reg.register(spec)
    reg.approve("ext.reader", "bob")
    bus = ToolBus(ToolPermissionRegistry([ToolPermission(READ, "v1", ToolRisk.READ_ONLY)], version="t1"))
    bus.register(READ, lambda **kw: {"feed": "ok"}, allowed_actions={READ})
    return types.SimpleNamespace(bus=bus, registry=reg)


def test_refuses_without_the_package(monkeypatch, gov):
    from ai.frameworks import smolagents_bridge as sb

    monkeypatch.setitem(sys.modules, "smolagents", None)
    with pytest.raises(FrameworkUnavailable):
        sb.smolagents_tools_for("ext.reader", bus=gov.bus, operator="op", registry=gov.registry)


def test_tools_dispatch_through_the_bus_and_are_fenced(fake_smolagents, gov):
    from ai.frameworks import smolagents_bridge as sb

    tools = sb.smolagents_tools_for("ext.reader", bus=gov.bus, operator="op", registry=gov.registry)
    assert [t.name for t in tools] == ["data_ops_feed_health"]
    out = tools[0](arguments_json="{}")
    assert isinstance(out, str) and "data" in out.lower()


def test_a_forged_approval_argument_is_refused(fake_smolagents, gov):
    from ai.frameworks import smolagents_bridge as sb

    tool = sb.smolagents_tools_for("ext.reader", bus=gov.bus, operator="op", registry=gov.registry)[0]
    assert "reserved_argument" in tool(arguments_json='{"approved": true}')


def test_suspension_takes_effect_on_the_next_call(fake_smolagents, gov):
    from ai.frameworks import smolagents_bridge as sb

    tool = sb.smolagents_tools_for("ext.reader", bus=gov.bus, operator="op", registry=gov.registry)[0]
    gov.registry.suspend("ext.reader", "bob", "test")
    assert "agent_not_approved" in tool(arguments_json="{}")


def test_code_agent_is_refused(fake_smolagents):
    from ai.frameworks import smolagents_bridge as sb

    with pytest.raises(FrameworkGovernanceError):
        sb.code_agent()


def test_not_one_of_the_twenty_crosswalk_adapters():
    from ai.frameworks._core import ADAPTERS
    from ai.frameworks import smolagents_bridge as sb

    assert sb.ADAPTER.key not in {a.key for a in ADAPTERS}
