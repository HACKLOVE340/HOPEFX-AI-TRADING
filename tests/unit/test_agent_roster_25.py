"""Tests for the governed 25-agent roster spanning all 19 departments and 8 AgentRoles."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.agent.agents import AgentRole
from ai.agent.registry import (
    AgentRegistry,
    AgentStatus,
    get_agent_registry,
    reset_agent_registry,
)
from ai.agent.specs import (
    CHAT_AGENT_ID,
    PRESENCE_ORCHESTRATOR_ID,
    ROSTER_APPROVER,
    agents_for_department,
    agents_for_role,
    default_roster,
    departments_covered,
    ensure_default_agents,
    roster_by_id,
)
from ai.departments import DEPARTMENTS, all_actions
from core.ai_tool_permissions import ToolRisk


@pytest.fixture(autouse=True)
def _clean_registry():
    reset_agent_registry(None)
    yield
    reset_agent_registry(None)


def test_roster_covers_all_25_agents_19_departments_and_8_roles() -> None:
    entries = default_roster()
    assert len(entries) == 25
    assert len({entry.spec.agent_id for entry in entries}) == 25
    assert set(DEPARTMENTS.keys()) == set(departments_covered())
    assert len(departments_covered()) == 19

    roles_in_roster = {entry.role for entry in entries}
    assert roles_in_roster == {role.value for role in AgentRole}

    by_id = roster_by_id()
    assert PRESENCE_ORCHESTRATOR_ID in by_id
    assert by_id[PRESENCE_ORCHESTRATOR_ID].is_orchestrator is True
    assert CHAT_AGENT_ID in by_id
    assert len(agents_for_department("redteam")) == 4
    assert len(agents_for_role("security")) == 3


def test_every_roster_agent_uses_known_read_only_tools_and_distinct_owner() -> None:
    action_risks = {action.name: action.risk for action in all_actions()}
    for entry in default_roster():
        spec = entry.spec
        assert spec.tier is ToolRisk.READ_ONLY
        assert spec.owner != ROSTER_APPROVER
        assert len(spec.allowed_tools) >= 3
        for tool_name in spec.allowed_tools:
            assert tool_name in action_risks, f"{spec.agent_id} names unknown tool {tool_name}"
            assert action_risks[tool_name] is ToolRisk.READ_ONLY


def test_default_shared_registry_starts_empty_until_ensure_is_called() -> None:
    assert get_agent_registry().list() == []
    ids = ensure_default_agents()
    assert len(ids) == 25
    reg = get_agent_registry()
    assert len(reg.list(AgentStatus.APPROVED)) == 25
    assert reg.status(PRESENCE_ORCHESTRATOR_ID) is AgentStatus.APPROVED


def test_ensure_default_agents_is_idempotent_and_respects_suspension_and_revocation() -> None:
    reg = AgentRegistry()
    first = ensure_default_agents(reg)
    assert len(first) == 25
    initial_audit_count = len(reg.audit())

    second = ensure_default_agents(reg)
    assert second == first
    assert len(reg.audit()) == initial_audit_count

    reg.suspend("hopefx.agent.market_analyst", "operator-sec", "manual pause")
    reg.revoke("hopefx.agent.social_comms", "operator-sec", "decommissioned")

    ensure_default_agents(reg)
    assert reg.status("hopefx.agent.market_analyst") is AgentStatus.SUSPENDED
    assert reg.status("hopefx.agent.social_comms") is AgentStatus.REVOKED
    assert len(reg.list(AgentStatus.APPROVED)) == 23


def test_ensure_default_agents_approves_registered_but_unapproved_entry() -> None:
    reg = AgentRegistry()
    target = roster_by_id()["hopefx.agent.data_ops"].spec
    reg.register(target)
    assert reg.status("hopefx.agent.data_ops") is AgentStatus.REGISTERED

    ensure_default_agents(reg)
    assert reg.status("hopefx.agent.data_ops") is AgentStatus.APPROVED


def test_ai_core_agents_endpoint_returns_enriched_roster_and_audit_transitions() -> None:
    from api import ai_core as ai_core_api

    ensure_default_agents()
    app = FastAPI()
    app.include_router(ai_core_api.router)
    app.dependency_overrides[ai_core_api._viewer] = lambda: SimpleNamespace(sub="super-1", role="superadmin")

    with TestClient(app) as client:
        resp = client.get("/api/ai-core/agents")

    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 25
    assert body["approved"] == 25
    assert body["presence_orchestrator_id"] == PRESENCE_ORCHESTRATOR_ID
    assert set(body["departments_covered"]) == set(DEPARTMENTS.keys())

    by_agent = {item["agent_id"]: item for item in body["agents"]}
    presence = by_agent[PRESENCE_ORCHESTRATOR_ID]
    assert presence["is_orchestrator"] is True
    assert presence["role"] == "orchestrator"
    assert presence["department"] == "system_ops"
    assert presence["wave"] == 1

    approve_events = [ev for ev in body["audit"] if ev["action"] == "approved"]
    assert len(approve_events) > 0
    assert approve_events[0]["from"] == "registered"
    assert approve_events[0]["to"] == "approved"
