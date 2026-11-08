"""Governed agent registry: every refusal path and separation of duties."""

from __future__ import annotations

import threading
from dataclasses import FrozenInstanceError, replace

import pytest

from ai.agent.registry import (
    AgentNotApproved,
    AgentNotFound,
    AgentRegistry,
    AgentSpec,
    AgentSpecInvalid,
    AgentStatus,
    InvalidTransition,
    MemoryPolicy,
    SeparationOfDutiesViolation,
    ToolNotPermitted,
)
from core.ai_tool_permissions import ToolRisk

TOOLS = {
    "data_ops.feed_health": ToolRisk.READ_ONLY,
    "system_ops.service_health": ToolRisk.READ_ONLY,
    "risk_compliance.propose_derisk": ToolRisk.PAPER_TRADING,
    "markets_execution.place_order": ToolRisk.LIVE_TRADING,
}


def spec(**over) -> AgentSpec:
    base = dict(
        agent_id="ops.health",
        purpose="Watch feed health",
        owner="alice",
        model_route="local/qwen",
        allowed_tools=frozenset({"data_ops.feed_health"}),
        tier=ToolRisk.READ_ONLY,
        max_budget=1000,
        timeout_seconds=30,
        memory_policy=MemoryPolicy.SESSION,
        stop_condition="answer or 5 steps",
        version="1.0.0",
    )
    base.update(over)
    return AgentSpec(**base)


@pytest.fixture
def reg() -> AgentRegistry:
    return AgentRegistry(TOOLS, clock=lambda: 42.0)


# -- spec validation ----------------------------------------------------------


@pytest.mark.parametrize("field", ["purpose", "owner", "agent_id", "model_route", "stop_condition", "version"])
@pytest.mark.parametrize("bad", ["", "   ", None])
def test_rejects_empty_required_fields(field, bad):
    with pytest.raises(AgentSpecInvalid):
        spec(**{field: bad})


@pytest.mark.parametrize("field", ["max_budget", "timeout_seconds"])
@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf"), True, "10"])
def test_rejects_non_positive_budget_and_timeout(field, bad):
    with pytest.raises(AgentSpecInvalid):
        spec(**{field: bad})


def test_rejects_unknown_tier_and_memory_policy():
    with pytest.raises(AgentSpecInvalid):
        spec(tier="god_mode")
    with pytest.raises(AgentSpecInvalid):
        spec(memory_policy="forever")


def test_tier_string_is_coerced_to_existing_vocabulary():
    assert spec(tier="read_only").tier is ToolRisk.READ_ONLY


def test_rejects_string_as_tool_collection():
    with pytest.raises(AgentSpecInvalid):
        spec(allowed_tools="data_ops.feed_health")


def test_spec_is_frozen():
    s = spec()
    with pytest.raises(FrozenInstanceError):
        s.owner = "mallory"  # type: ignore[misc]


def test_register_rejects_unknown_tools(reg):
    with pytest.raises(AgentSpecInvalid, match="unknown tools"):
        reg.register(spec(allowed_tools=frozenset({"made.up_tool"})))
    assert reg.list() == []


def test_register_rejects_tool_above_tier(reg):
    with pytest.raises(AgentSpecInvalid, match="exceed tier"):
        reg.register(spec(allowed_tools=frozenset({"markets_execution.place_order"})))


def test_register_rejects_duplicate_id(reg):
    reg.register(spec())
    with pytest.raises(AgentSpecInvalid, match="duplicate"):
        reg.register(spec(version="2"))


def test_registry_rejects_unknown_risk_in_tool_table():
    with pytest.raises(AgentSpecInvalid):
        AgentRegistry({"x": "read_only"})  # type: ignore[dict-item]


def test_default_tool_table_is_department_actions():
    reg = AgentRegistry()
    reg.register(spec(allowed_tools=frozenset({"data_ops.feed_health"})))
    with pytest.raises(AgentSpecInvalid):
        reg.register(spec(agent_id="x", allowed_tools=frozenset({"nope.nope"})))


# -- lifecycle and separation of duties ---------------------------------------


def test_registered_is_not_executable(reg):
    reg.register(spec())
    assert reg.status("ops.health") is AgentStatus.REGISTERED
    with pytest.raises(AgentNotApproved):
        reg.resolve_for_execution("ops.health")


def test_owner_cannot_approve_own_agent(reg):
    reg.register(spec())
    with pytest.raises(SeparationOfDutiesViolation):
        reg.approve("ops.health", "alice")
    assert reg.status("ops.health") is AgentStatus.REGISTERED


def test_owner_with_whitespace_cannot_approve(reg):
    reg.register(spec())
    with pytest.raises(SeparationOfDutiesViolation):
        reg.approve("ops.health", "  alice ")


def test_empty_approver_refused(reg):
    reg.register(spec())
    with pytest.raises(AgentSpecInvalid):
        reg.approve("ops.health", "")


def test_other_party_approves_and_agent_resolves(reg):
    reg.register(spec())
    reg.approve("ops.health", "bob")
    assert reg.resolve_for_execution("ops.health").agent_id == "ops.health"


@pytest.mark.parametrize("action", ["suspend", "revoke"])
def test_suspended_or_revoked_cannot_execute(reg, action):
    reg.register(spec())
    reg.approve("ops.health", "bob")
    getattr(reg, action)("ops.health", "carol")
    with pytest.raises(AgentNotApproved):
        reg.resolve_for_execution("ops.health")
    assert reg.authorize_tool("ops.health", "data_ops.feed_health") is False


def test_revoked_is_terminal(reg):
    reg.register(spec())
    reg.revoke("ops.health", "carol")
    with pytest.raises(InvalidTransition):
        reg.approve("ops.health", "bob")
    with pytest.raises(InvalidTransition):
        reg.suspend("ops.health", "bob")


def test_suspended_can_be_reapproved_by_non_owner_only(reg):
    reg.register(spec())
    reg.approve("ops.health", "bob")
    reg.suspend("ops.health", "carol")
    with pytest.raises(SeparationOfDutiesViolation):
        reg.approve("ops.health", "alice")
    reg.approve("ops.health", "bob")
    assert reg.status("ops.health") is AgentStatus.APPROVED


def test_double_approve_refused(reg):
    reg.register(spec())
    reg.approve("ops.health", "bob")
    with pytest.raises(InvalidTransition):
        reg.approve("ops.health", "dave")


def test_unknown_agent_everywhere(reg):
    for call in (
        lambda: reg.get("ghost"),
        lambda: reg.approve("ghost", "bob"),
        lambda: reg.suspend("ghost", "bob"),
        lambda: reg.revoke("ghost", "bob"),
        lambda: reg.resolve_for_execution("ghost"),
    ):
        with pytest.raises(AgentNotFound):
            call()
    assert reg.authorize_tool("ghost", "data_ops.feed_health") is False


# -- tool authorization -------------------------------------------------------


def test_authorize_tool_only_within_spec(reg):
    reg.register(spec())
    reg.approve("ops.health", "bob")
    assert reg.authorize_tool("ops.health", "data_ops.feed_health") is True
    # Known to the registry, same tier, but not in this agent's spec: refused.
    assert reg.authorize_tool("ops.health", "system_ops.service_health") is False
    with pytest.raises(ToolNotPermitted):
        reg.authorize_tool("ops.health", "markets_execution.place_order", raise_on_deny=True)


def test_authorize_tool_refused_before_approval(reg):
    reg.register(spec())
    assert reg.authorize_tool("ops.health", "data_ops.feed_health") is False
    with pytest.raises(AgentNotApproved):
        reg.authorize_tool("ops.health", "data_ops.feed_health", raise_on_deny=True)


def test_spec_tools_cannot_be_mutated_after_registration(reg):
    s = spec()
    reg.register(s)
    assert isinstance(reg.get("ops.health").allowed_tools, frozenset)
    with pytest.raises(AgentSpecInvalid):
        replace(s, allowed_tools="bad")


# -- audit ---------------------------------------------------------------------


def test_audit_trail_records_every_change(reg):
    reg.register(spec())
    reg.approve("ops.health", "bob")
    reg.suspend("ops.health", "carol", reason="drift")
    reg.revoke("ops.health", "carol")
    trail = reg.audit()
    assert [(e.action, e.actor) for e in trail] == [
        ("register", "alice"),
        ("approved", "bob"),
        ("suspended", "carol"),
        ("revoked", "carol"),
    ]
    assert all(e.at == 42.0 for e in trail)
    assert trail[2].detail["reason"] == "drift"


def test_refusals_are_not_audited_as_changes(reg):
    reg.register(spec())
    with pytest.raises(SeparationOfDutiesViolation):
        reg.approve("ops.health", "alice")
    assert len(reg.audit()) == 1


def test_audit_is_append_only_snapshot(reg):
    reg.register(spec())
    snap = reg.audit()
    assert isinstance(snap, tuple)
    with pytest.raises(TypeError):
        snap[0].detail["x"] = 1  # type: ignore[index]


def test_concurrent_registration_is_safe(reg):
    errors: list[Exception] = []

    def work(i: int) -> None:
        try:
            reg.register(spec(agent_id=f"a{i}"))
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(reg.list()) == 50
    assert len(reg.audit()) == 50
