# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every agent inherits the capability policy, and a refusal says which one.

The defect this file exists for was measured before it was written: the department
table declares 22 agents across 13 departments, and `Department.agents` was read in
exactly two places — the read-only directory surface and a test asserting the tuple
was non-empty. Nothing consulted it when a tool was invoked, and `ToolBus.invoke`
had no `agent` parameter at all. So "the platform has 22 agents" and "the platform
decides what an agent may do" were both true statements about different systems: an
agent's name was a label, and any agent reaching the bus could call any tool its
*operator* was permitted to call.

The instruction this answers had four requirements, and each one is a test below:

1. **Existing agents inherit.** All 22 are provisioned, and their grants are exactly
   their department's actions — asserted by deriving both sides independently rather
   than by comparing a list to itself.
2. **Future agents inherit.** This is the requirement a snapshot cannot satisfy, so
   it is tested against the *mechanism*: a department added to the table yields
   provisioned agents with no second edit, and an agent added to an existing
   department is granted that department's actions. A test that only enumerated the
   22 would pass forever while the mechanism rotted.
3. **Unknown roles default to least privilege.** An agent nobody provisioned is
   refused, and its discoverable catalogue is empty rather than everything.
4. **The refusal is decidable and attributable.** The denial reason distinguishes
   "no such role" from "not your job", and the audit entry names the agent —
   because with several agents acting for one operator, "the operator was refused"
   does not say who.

Two things this file deliberately does NOT claim. It does not claim the gate covers
calls that name no agent: `agent=None` is a real path (a human or a server calling a
tool directly) and is passed through as itself. And it does not claim an agent's
grant is narrower than its department's — an agent is granted its department's
actions in full, which is least privilege *within a declared role*, and a genuine
cross-department role must be expressed by declaring the department rather than by
widening this mechanism.
"""

from __future__ import annotations

import copy

import pytest

from core.ai_tool_permissions import ToolPermissionRegistry, ToolRisk

from ai.departments import (
    DEPARTMENTS,
    _MEMORY_ACTIONS,
    Department,
    DepartmentAction,
    agent_capabilities,
    agent_capability_matrix,
    all_actions,
    build_tool_bus,
    permission_registry,
)

pytestmark = pytest.mark.unit

#: The department table as shipped. Copied before any test mutates the registry, so
#: a test that injects a department cannot leak into the next one — the injection is
#: the point of half these tests, and shared mutable state would make their order
#: decide their result.
PRISTINE = copy.deepcopy(DEPARTMENTS)
#: The memory actions are built from DEPARTMENTS' keys at import time, so they are
#: a second registry that a test injecting a department must also restore.
_PRISTINE_MEMORY = copy.deepcopy(_MEMORY_ACTIONS)


@pytest.fixture(autouse=True)
def _restore_registry():
    yield
    from ai.departments import _MEMORY_ACTIONS

    DEPARTMENTS.clear()
    DEPARTMENTS.update(PRISTINE)
    _MEMORY_ACTIONS.clear()
    _MEMORY_ACTIONS.update(_PRISTINE_MEMORY)


def _declared_agents() -> set[str]:
    """Every agent the table names, read from the table and not from the grants."""
    return {agent for department in DEPARTMENTS.values() for agent in department.agents}


# ── 1. existing agents inherit ────────────────────────────────────────────────


def test_every_declared_agent_is_provisioned() -> None:
    """No agent is a label without a grant, and no grant names a phantom agent."""
    assert set(agent_capabilities()) == _declared_agents()
    assert len(_declared_agents()) == 22, "the department table's agent count changed; reconcile it deliberately"


def test_each_agents_grant_is_exactly_its_departments_actions() -> None:
    """Derived on both sides, so the assertion is about the mechanism.

    Reading the expected value out of `agent_capabilities()` would compare the
    function to itself and pass on any implementation, including one that granted
    everything to everyone.
    """
    for department in DEPARTMENTS.values():
        expected = {action.name for action in department.actions}
        # The department's `recall_memory` action is built in `_MEMORY_ACTIONS` from
        # the keys of DEPARTMENTS rather than declared in `actions`, so it is part
        # of what the department owns and must be part of what its agents hold.
        memory = _MEMORY_ACTIONS.get(department.key)
        if memory is not None:
            expected.add(memory.name)
        for agent in department.agents:
            assert set(agent_capabilities()[agent]) == expected, f"{agent} does not hold {department.key}'s actions"


def test_a_stolen_agent_name_cannot_reach_another_departments_tool() -> None:
    """The point of the gate: naming yourself an agent does not widen your reach.

    `place_order` is the tool that can lose money, and the two agents below are
    real, provisioned agents whose job is not to place orders.
    """
    registry = permission_registry()
    # The control: the tool is reachable by the agent whose job it is, so the
    # refusals below are attributable to the agent axis rather than to the tool
    # being unreachable for everyone.
    assert registry.review("markets_execution.query_broker_status").allowed, "the control tool is not reachable"
    assert registry.review("markets_execution.query_broker_status", agent="Execution Agent").allowed
    for agent in ("Feed Warden", "Headline Reader", "Chat Assistant"):
        review = registry.review("markets_execution.place_order", live_mode=True, agent=agent)
        assert review.allowed is False, f"{agent} reached an execution tool"
        assert review.reason_codes == ("tool_not_granted_to_agent",)


def test_the_execution_agent_holds_the_execution_tools_and_still_needs_live_mode() -> None:
    """Granted is not the same as permitted: the agent axis does not replace the others.

    `place_order` is LIVE_TRADING, so an Execution Agent holding it is still refused
    without live mode and still refused without a bound approval. Adding an axis must
    never subtract a check.
    """
    registry = permission_registry()
    assert "markets_execution.place_order" in registry.granted_tools("Execution Agent")

    # Holding the tool is not permission to use it. Approval is checked first, so
    # the agent is refused for that reason whether or not live mode is on.
    assert registry.review("markets_execution.place_order", agent="Execution Agent").reason_codes == (
        "human_approval_required",
    )
    assert registry.review("markets_execution.place_order", live_mode=True, agent="Execution Agent").reason_codes == (
        "human_approval_required",
    ), "the agent axis must not have displaced the approval gate"


# ── 2. future agents inherit ──────────────────────────────────────────────────


def test_a_department_added_to_the_table_provisions_its_agents_with_no_second_edit() -> None:
    """The requirement a snapshot cannot meet, tested against the mechanism.

    A brand-new department — a new capability area, which is what "newly created
    agents" means in practice — must arrive with its agents provisioned and its
    actions gated, without anyone remembering to update a second file.
    """
    from ai.departments import _MEMORY_ACTIONS

    _MEMORY_ACTIONS["quantum_ops"] = DepartmentAction(
        name="quantum_ops.recall_memory", risk=ToolRisk.READ_ONLY, summary="a new memory action", handler=None
    )
    DEPARTMENTS["quantum_ops"] = Department(
        key="quantum_ops",
        title="Quantum Operations",
        status="new",
        agents=("Qubit Analyst",),
        actions=(
            DepartmentAction(name="quantum_ops.solve", risk=ToolRisk.READ_ONLY, summary="a new action", handler=None),
        ),
        memory=("quantum_ops.recall_memory",),
        awareness=(),
    )

    grants = agent_capabilities()
    assert grants.get("Qubit Analyst") == ("quantum_ops.recall_memory", "quantum_ops.solve"), (
        "a new department's agent was not provisioned with its actions and its memory"
    )

    # And the grant reaches the registry the bus actually consults, not just the
    # derivation function — a grant that never reaches enforcement is a document.
    registry = permission_registry()
    assert registry.granted_tools("Qubit Analyst") == ("quantum_ops.recall_memory", "quantum_ops.solve")
    assert registry.review("quantum_ops.solve", agent="Qubit Analyst").allowed is True
    assert registry.review("markets_execution.place_order", live_mode=True, agent="Qubit Analyst").allowed is False


def test_an_agent_added_to_an_existing_department_is_granted_that_departments_actions() -> None:
    """The other half: a new hire joins an existing department and inherits it."""
    department = DEPARTMENTS["data_ops"]
    expected = tuple(sorted([action.name for action in department.actions] + [_MEMORY_ACTIONS[department.key].name]))
    DEPARTMENTS["data_ops"] = Department(
        key=department.key,
        title=department.title,
        status=department.status,
        agents=(*department.agents, "Schema Historian"),
        actions=department.actions,
        memory=department.memory,
        awareness=department.awareness,
    )

    assert agent_capabilities()["Schema Historian"] == expected
    assert permission_registry().granted_tools("Schema Historian") == expected


def test_two_departments_claiming_one_agent_is_refused_rather_than_unioned() -> None:
    """Ambiguity is refused, because the union of two grants is not a review.

    If a name appeared in two departments, the obvious implementation would grant
    the union — silently giving the agent more authority than either department
    intended, in the one direction (more) that must never happen by accident.
    """
    DEPARTMENTS["shadow_ops"] = Department(
        key="shadow_ops",
        title="Shadow",
        status="new",
        agents=("Execution Agent",),  # already declared in markets_execution
        actions=(DepartmentAction(name="shadow_ops.act", risk=ToolRisk.READ_ONLY, summary="x", handler=None),),
        memory=(),
        awareness=(),
    )
    with pytest.raises(ValueError, match="more than one department"):
        agent_capabilities()


# ── 3. unknown roles default to least privilege ───────────────────────────────


def test_an_unprovisioned_agent_is_refused_and_told_so_by_name() -> None:
    registry = permission_registry()
    review = registry.review("assistant.platform_status", agent="Some New Agent Nobody Registered")
    assert review.allowed is False
    assert review.reason_codes == ("agent_not_provisioned",)
    # The catalogue an unprovisioned agent can read says "nothing", not "everything".
    assert registry.granted_tools("Some New Agent Nobody Registered") == ()
    assert registry.tools_for_agent("Some New Agent Nobody Registered") == []


def test_the_two_kinds_of_refusal_are_told_apart() -> None:
    """ "No such role" and "not your job" send an operator to different places."""
    registry = permission_registry()
    unknown = registry.review("assistant.platform_status", agent="Nobody")
    wrong_job = registry.review("assistant.platform_status", agent="Execution Agent")
    assert unknown.reason_codes != wrong_job.reason_codes
    assert unknown.reason_codes == ("agent_not_provisioned",)
    assert wrong_job.reason_codes == ("tool_not_granted_to_agent",)


def test_an_empty_agent_name_is_refused_rather_than_treated_as_no_agent() -> None:
    """An empty string is an attempt to name an agent; it must not fall back to the
    unattributed path, which is a wider door."""
    registry = permission_registry()
    assert registry.review("assistant.platform_status", agent="").reason_codes == ("agent_not_named",)
    assert registry.review("assistant.platform_status", agent="   ").reason_codes == ("agent_not_named",)


def test_a_grant_naming_a_tool_that_does_not_exist_is_refused_at_construction() -> None:
    """A typo in a grant must fail where it is written, not sit inert forever."""
    from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

    with pytest.raises(ValueError, match="not registered"):
        ToolPermissionRegistry(
            (ToolPermission(tool_name="a.real_tool", version="v1", risk=ToolRisk.READ_ONLY),),
            version="v-test",
            agent_grants={"Typo Agent": ("a.real_tool", "a.tool_that_was_renamed")},
        )


# ── 3b. the team axis, and the constructor's own refusals ────────────────────
#
# The department axis is the coarse identity the agent runtime attributes work to
# (`Assignment(department=…)`), and every one of its refusal branches fails closed.
# Measured 2026-10-16: these branches were uncovered, which held
# `core/ai_tool_permissions.py` at 75.18 % against the repository's 80 % floor — the
# module's own suite exercised the agent axis and the approval paths, not this one.


def _registry_with_departments() -> ToolPermissionRegistry:
    from core.ai_tool_permissions import ToolPermission

    return ToolPermissionRegistry(
        (
            ToolPermission(tool_name="dept.read", version="v1", risk=ToolRisk.READ_ONLY),
            ToolPermission(tool_name="dept.write", version="v1", risk=ToolRisk.IRREVERSIBLE),
        ),
        version="v-test",
        agent_grants={"an_agent": ("dept.read",)},
        department_grants={"dept_a": ("dept.read",)},
    )


def test_a_department_grant_authorises_its_own_tool() -> None:
    registry = _registry_with_departments()
    assert registry.department_names == ("dept_a",)
    assert registry.granted_tools_for_department("dept_a") == ("dept.read",)
    assert registry.review("dept.read", department="dept_a").allowed is True


def test_an_unknown_department_gets_nothing_rather_than_the_tool_it_asked_for() -> None:
    """Least privilege for a team nobody provisioned, exactly as for an unknown agent."""
    registry = _registry_with_departments()
    review = registry.review("dept.read", department="dept_that_does_not_exist")
    assert review.allowed is False
    assert review.reason_codes == ("department_not_provisioned",)
    assert registry.granted_tools_for_department("dept_that_does_not_exist") == ()


def test_a_department_that_was_not_granted_the_tool_is_refused_by_a_different_name() -> None:
    """ "Not a team here" and "not that team's job" send an operator two places."""
    registry = _registry_with_departments()
    review = registry.review("dept.write", department="dept_a")
    assert review.allowed is False
    assert review.reason_codes == ("tool_not_granted_to_department",)


def test_an_empty_department_name_is_refused_rather_than_read_as_no_department() -> None:
    registry = _registry_with_departments()
    assert registry.review("dept.read", department="   ").reason_codes == ("department_not_named",)


def test_both_identities_must_cover_the_tool_when_both_are_named() -> None:
    """An incoherent attribution is not resolved in favour of the half that permits it."""
    from core.ai_tool_permissions import ToolPermission

    registry = ToolPermissionRegistry(
        (ToolPermission(tool_name="only_dept.has_it", version="v1", risk=ToolRisk.READ_ONLY),),
        version="v-test",
        agent_grants={"someone_else": ("only_dept.has_it",)},
        department_grants={"other_dept": ("only_dept.has_it",)},
    )
    assert registry.review("only_dept.has_it", agent="someone_else", department="other_dept").allowed is True
    # The agent holds it, the department does not: refused, because the pair contradicts itself.
    mismatch = ToolPermissionRegistry(
        (ToolPermission(tool_name="t", version="v1", risk=ToolRisk.READ_ONLY),),
        version="v-test",
        agent_grants={"a": ("t",)},
        department_grants={"d": ()},
    )
    assert mismatch.review("t", agent="a").allowed is True
    assert mismatch.review("t", agent="a", department="d").reason_codes == ("tool_not_granted_to_department",)


def test_a_department_grant_naming_an_unregistered_tool_is_refused_at_construction() -> None:
    from core.ai_tool_permissions import ToolPermission

    with pytest.raises(ValueError, match="not registered"):
        ToolPermissionRegistry(
            (ToolPermission(tool_name="real", version="v1", risk=ToolRisk.READ_ONLY),),
            version="v-test",
            department_grants={"dept_a": ("real", "ghost")},
        )


def test_an_empty_agent_or_department_key_is_refused_at_construction() -> None:
    """A grant with no owner is a configuration error, not a rule that applies to nobody."""
    from core.ai_tool_permissions import ToolPermission

    permissions = (ToolPermission(tool_name="real", version="v1", risk=ToolRisk.READ_ONLY),)
    with pytest.raises(ValueError, match="must name the agent"):
        ToolPermissionRegistry(permissions, version="v-test", agent_grants={"  ": ("real",)})
    with pytest.raises(ValueError, match="must name the department"):
        ToolPermissionRegistry(permissions, version="v-test", department_grants={"": ("real",)})


# ── 3c. the approval branches a grant must not be able to skip ────────────────


def test_an_irreversible_tool_needs_a_bound_approval_not_a_flag() -> None:
    """`approved=True` is deliberately not authority; only a bound ref is."""
    registry = _registry_with_departments()
    assert registry.review("dept.write", approved=True).reason_codes == ("human_approval_required",)
    assert registry.review("dept.write").reason_codes == ("human_approval_required",)
    # An approval ref that is not an ApprovalRef instance at all is refused the same way.
    assert registry.review("dept.write", approved="yes-really").reason_codes == ("human_approval_required",)  # type: ignore[arg-type]


def test_a_forged_approval_shape_is_refused_before_it_can_be_trusted() -> None:
    """The ref validates its own shape, so a hand-built one never reaches the store.

    This is the first of two independent checks: the model here is well-formed but was
    never issued, so the *store* is what refuses it.
    """
    from core.ai_tool_permissions import ApprovalRef

    registry = _registry_with_departments()
    forged = ApprovalRef(
        ref="forged",
        action="dept.write",
        parameters_hash="0" * 64,
        requester="op",
        scope="s",
        binding_hash="1" * 64,
        expires_at=9_999_999_999.0,
    )
    review = registry.review("dept.write", approved=forged, parameters={}, requester="op", scope="s")
    assert review.allowed is False
    assert review.reason_codes == ("approval_binding_mismatch",), "a ref that was never issued was accepted"

    with pytest.raises(ValueError, match="parameter hash is invalid"):
        ApprovalRef(
            ref="short", action="dept.write", parameters_hash="x", requester="op", scope="s", binding_hash="1" * 64
        )


def test_parameters_that_cannot_be_hashed_are_a_refusal_not_a_crash() -> None:
    """A malformed invocation must come back as a refusal, never as an exception from the gate.

    `verify_approval` digests the parameters; anything that cannot be canonicalised
    raises there, and the review converts that into `approval_binding_mismatch`
    rather than letting a `TypeError` escape from the authorization path.
    """
    from core.ai_tool_permissions import ApprovalRef

    registry = _registry_with_departments()

    class Unserialisable:
        __slots__ = ("circular",)

        def __init__(self) -> None:
            self.circular = self

    issued = registry.issue_approval("dept.write", parameters={"a": 1}, requester="op", scope="s")
    review = registry.review(
        "dept.write",
        approved=ApprovalRef(
            ref=issued.ref,
            action=issued.action,
            parameters_hash=issued.parameters_hash,
            requester=issued.requester,
            scope=issued.scope,
            binding_hash=issued.binding_hash,
            expires_at=issued.expires_at,
        ),
        parameters=Unserialisable(),
        requester="op",
        scope="s",
    )
    assert review.allowed is False
    assert review.reason_codes == ("approval_binding_mismatch",)


# ── 4. the gate is reachable and attributable ─────────────────────────────────


def test_the_bus_refuses_an_agent_that_was_not_granted_the_tool() -> None:
    """Through `ToolBus.invoke`, which is the path an agent actually takes."""
    from ai.tools.bus import ToolDenied

    bus = build_tool_bus()
    with pytest.raises(ToolDenied) as refused:
        bus.invoke("assistant.platform_status", operator="op-1", agent="Feed Warden")
    assert "tool_not_granted_to_agent" in refused.value.reason_codes

    # The same call succeeds for the agent whose job it is, so the refusal above is
    # attributable to the agent axis and not to the tool being unreachable.
    result = bus.invoke("assistant.platform_status", operator="op-1", agent="Chat Assistant")
    assert result is not None


def test_a_refusal_is_attributable_to_the_agent_that_asked() -> None:
    """With several agents acting for one operator, the operator is not enough."""
    from ai.tools.bus import ToolDenied

    bus = build_tool_bus()
    with pytest.raises(ToolDenied):
        bus.invoke("assistant.platform_status", operator="op-1", agent="Frame Reader")

    entries = [entry for entry in bus.audit() if entry.get("tool") == "assistant.platform_status"]
    assert entries, "the refusal left no trace"
    refusal = entries[-1]
    assert refusal["allowed"] is False
    assert refusal["agent"] == "Frame Reader", "the audit does not say which agent was refused"
    assert refusal["operator"] == "op-1"


def test_a_call_that_names_no_agent_is_not_silently_treated_as_one() -> None:
    """`agent=None` is the human/server path and is passed through as itself.

    The gate must not claim to have decided something it was not asked — and, just
    as importantly, an unnamed call must not be refused as though it were an
    unknown agent, because that would break every direct caller while looking like
    a working policy.
    """
    from ai.tools.bus import ToolDenied

    bus = build_tool_bus()
    result = bus.invoke("assistant.platform_status", operator="op-1")
    assert result is not None
    entries = [entry for entry in bus.audit() if entry.get("tool") == "assistant.platform_status"]
    assert "agent" not in entries[-1], "an unattributed call was recorded as though an agent made it"

    # And an unnamed call to a tool that requires live mode is still refused for
    # that reason, proving the agent axis is an addition rather than a bypass.
    with pytest.raises(ToolDenied) as refused:
        bus.invoke("markets_execution.place_order", operator="op-1")
    assert "human_approval_required" in refused.value.reason_codes


# ── the discoverable matrix ───────────────────────────────────────────────────


def test_the_matrix_names_agent_capability_permission_and_denial_reason() -> None:
    """Discovery is what makes the policy arrive at the agent rather than in a doc."""
    rows = agent_capability_matrix()
    assert len(rows) == sum(len(d.agents) * len(d.actions) for d in DEPARTMENTS.values())

    for row in rows:
        assert row["agent"] and row["capability"] and row["risk"]
        assert isinstance(row["requires_approval"], bool)
        assert row["implemented"] is bool(row["implemented"])
        # The fields the platform cannot answer are named as unknown rather than
        # filled with a plausible value — "read" here would be a guess that reads
        # like a measurement.
        assert row["read_write_scope"] == "unstated"
        # A declared-but-unimplemented action must say why it would be denied.
        if not row["implemented"]:
            assert "no handler" in row["denial_reason"]
        else:
            assert row["denial_reason"] == ""


def test_the_discoverable_catalogue_agrees_with_enforcement() -> None:
    """Read and enforce come from one table, so they cannot disagree.

    The catalogue an agent reads and the decision the bus makes are derived from
    the same registry, and this asserts they say the same thing for every agent and
    every implemented tool — the drift that would make discovery a polite fiction.
    """
    registry = permission_registry()
    agents = registry.agent_names
    assert len(agents) == 22

    for agent in agents:
        granted = set(registry.granted_tools(agent))
        catalogue = {entry["tool"] for entry in registry.tools_for_agent(agent)}
        assert catalogue == granted

        # A tool in the catalogue is allowed (agent axis); a tool outside it is not.
        for tool in granted:
            review = registry.review(tool, live_mode=True, agent=agent, requester="op", scope="acct")
            assert "tool_not_granted_to_agent" not in review.reason_codes, f"{agent} is granted {tool} and refused it"
        outside = {action.name for action in all_actions()} - granted
        assert outside, f"{agent} holds every tool, so this check proves nothing"
        for tool in sorted(outside):
            review = registry.review(tool, live_mode=True, agent=agent, requester="op", scope="acct")
            assert review.allowed is False, f"{agent} reached {tool}, which it was not granted"
