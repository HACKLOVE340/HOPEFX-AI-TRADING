"""The read-only default roster must not acquire approval-gated red-team tools."""

from dataclasses import replace

import pytest

from ai.agent.registry import AgentRegistry, AgentSpecInvalid, AgentStatus, ToolNotPermitted
from ai.agent.specs.roster import default_roster, ensure_default_agents, roster_by_id
from ai.departments import all_actions
from core.ai_tool_permissions import ToolRisk


RECLASSIFIED = {
    "redteam.assess_iam",
    "redteam.verify_secret_redaction",
    "redteam.check_image_integrity",
    "redteam.check_certificate_config",
    "redteam.check_exposed_services",
}


def test_full_roster_registers_with_only_read_only_approval_free_metadata():
    actions = {action.name: action for action in all_actions()}
    registry = AgentRegistry()
    ids = ensure_default_agents(registry)
    assert len(ids) == len(default_roster()) == 25
    assert {spec.agent_id for spec in registry.list(AgentStatus.APPROVED)} == set(ids)
    for entry in default_roster():
        assert entry.spec.tier is ToolRisk.READ_ONLY
        assert not (entry.spec.allowed_tools & RECLASSIFIED)
        for name in entry.spec.allowed_tools:
            action = actions[name]
            assert action.risk is ToolRisk.READ_ONLY, (entry.spec.agent_id, name)
            assert action.requires_approval is False, (entry.spec.agent_id, name)


def test_reclassified_actions_remain_approval_required_and_denied_to_roster_agents():
    actions = {action.name: action for action in all_actions()}
    registry = AgentRegistry()
    ensure_default_agents(registry)
    for name in RECLASSIFIED:
        assert actions[name].risk is ToolRisk.PAPER_TRADING
        assert actions[name].requires_approval is True
        for entry in default_roster():
            assert not registry.authorize_tool(entry.spec.agent_id, name)
    with pytest.raises(ToolNotPermitted):
        registry.authorize_tool("hopefx.agent.security_auditor", "redteam.assess_iam", raise_on_deny=True)
    assert registry.authorize_tool("hopefx.agent.security_auditor", "redteam.analyze_architecture")
    assert registry.authorize_tool("hopefx.agent.supply_chain_auditor", "redteam.verify_sbom")


@pytest.mark.parametrize("name", sorted(RECLASSIFIED))
def test_reintroducing_each_reclassified_tool_is_refused_by_registry(name):
    registry = AgentRegistry()
    spec = roster_by_id()["hopefx.agent.security_auditor"].spec
    poisoned = replace(spec, allowed_tools=spec.allowed_tools | {name})
    with pytest.raises(AgentSpecInvalid, match="tools exceed tier read_only"):
        registry.register(poisoned)
    assert registry.list() == []
