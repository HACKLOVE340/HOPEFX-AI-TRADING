"""Planner slot: model-agnostic proposer, policy selection, no second execution path.

Everything is fake: no model runs, no network, no egress. The ToolBus,
AgentRegistry and GovernedToolset are the real ones.
"""

from __future__ import annotations

import ast
import dataclasses
import pathlib
import types

import pytest

from ai.agent.registry import AgentRegistry, AgentSpec, MemoryPolicy
from ai.frameworks.governance import GovernedToolset
from ai.gateway.hardware import GpuInfo, HostReport
from ai.gateway.planner_slot import (
    PlanProposal,
    PlannerCandidate,
    PlannerKind,
    PlannerMode,
    PlannerPolicy,
    PlannerRegistry,
    ProposedToolCall,
    dispatch_proposal,
    select_planner,
)
from ai.gateway.tiers import CPU, ModelTier, gpu
from ai.tools.bus import ToolBus
from core.ai_tool_permissions import ToolPermission, ToolPermissionRegistry, ToolRisk

READ = "data_ops.feed_health"
CPU_HOST = HostReport(cpu_cores=8, ram_gb=32.0, gpus=())
GPU_80 = HostReport(cpu_cores=32, ram_gb=256.0, gpus=(GpuInfo("fake", 80.0),))
ALLOWED = {"state": "hosted_allowed", "hosted_allowed": True}
BLOCKED = {"state": "local_only_unsaved", "hosted_allowed": False}


class _Stub:
    def plan(self, goal, context):
        return PlanProposal(planner_id="stub", goal=goal, steps=(), rationale="stub")


def _cand(cid, kind, tier, need=CPU, planner=None):
    return PlannerCandidate(cid, kind, tier, need, planner or _Stub())


def _reg(*cands):
    r = PlannerRegistry()
    for c in cands:
        r.register(c)
    return r


LOCAL_S = _cand("local-s", PlannerKind.LOCAL, ModelTier.S)
LOCAL_L = _cand("local-l", PlannerKind.LOCAL, ModelTier.L, gpu(40))
HOSTED = _cand("hosted-xl", PlannerKind.HOSTED, ModelTier.XL)


# ---- registry -------------------------------------------------------------
def test_duplicate_candidate_refused():
    r = _reg(LOCAL_S)
    with pytest.raises(ValueError):
        r.register(LOCAL_S)


def test_candidate_needs_id_and_planner():
    with pytest.raises(ValueError):
        PlannerCandidate("", PlannerKind.LOCAL, ModelTier.S, CPU, _Stub())
    with pytest.raises(ValueError):
        PlannerCandidate("x", PlannerKind.LOCAL, ModelTier.S, CPU, object())  # no plan()


# ---- selection ------------------------------------------------------------
def test_hosted_refused_when_egress_blocks_it():
    sel = select_planner(PlannerPolicy(PlannerMode.HOSTED_ONLY), _reg(HOSTED), CPU_HOST, BLOCKED)
    assert sel.refused and sel.chosen is None
    assert any("egress" in r for r in sel.reasons + tuple(w for _, w in sel.skipped))


@pytest.mark.parametrize("state", [None, {}, {"hosted_allowed": "true"}, {"hosted_allowed": 1}, "yes"])
def test_malformed_or_missing_egress_state_fails_closed(state):
    sel = select_planner(PlannerPolicy(PlannerMode.HOSTED_ONLY), _reg(HOSTED), CPU_HOST, state)
    assert sel.refused


def test_hosted_chosen_only_with_explicit_true_and_policy():
    sel = select_planner(PlannerPolicy(PlannerMode.HOSTED_ONLY), _reg(HOSTED), CPU_HOST, ALLOWED)
    assert sel.chosen is HOSTED


def test_policy_can_forbid_hosted_even_if_egress_allows():
    sel = select_planner(PlannerPolicy(PlannerMode.LOCAL_ONLY), _reg(HOSTED), CPU_HOST, ALLOWED)
    assert sel.refused


def test_local_refused_when_tier_not_servable_on_host():
    sel = select_planner(PlannerPolicy(PlannerMode.LOCAL_ONLY), _reg(LOCAL_L), CPU_HOST, BLOCKED)
    assert sel.refused
    assert any("hardware" in w for _, w in sel.skipped)


def test_local_chosen_when_host_has_gpu():
    sel = select_planner(PlannerPolicy(PlannerMode.LOCAL_ONLY), _reg(LOCAL_L), GPU_80, BLOCKED)
    assert sel.chosen is LOCAL_L


def test_local_first_prefers_local_then_hosted():
    reg = _reg(HOSTED, LOCAL_S)
    assert select_planner(PlannerPolicy(PlannerMode.LOCAL_FIRST), reg, CPU_HOST, ALLOWED).chosen is LOCAL_S
    only_hosted = _reg(HOSTED)
    assert select_planner(PlannerPolicy(PlannerMode.LOCAL_FIRST), only_hosted, CPU_HOST, ALLOWED).chosen is HOSTED


def test_hosted_first_falls_to_local_when_egress_blocked_and_says_why():
    sel = select_planner(PlannerPolicy(PlannerMode.HOSTED_FIRST), _reg(HOSTED, LOCAL_S), CPU_HOST, BLOCKED)
    assert sel.chosen is LOCAL_S
    assert any(cid == "hosted-xl" for cid, _ in sel.skipped)


def test_min_tier_filters_and_empty_registry_refuses():
    sel = select_planner(PlannerPolicy(PlannerMode.LOCAL_ONLY, min_tier=ModelTier.M), _reg(LOCAL_S), CPU_HOST, BLOCKED)
    assert sel.refused
    assert select_planner(PlannerPolicy(PlannerMode.LOCAL_FIRST), _reg(), CPU_HOST, ALLOWED).refused


def test_selection_never_calls_the_planner():
    calls = []

    class Spy:
        def plan(self, goal, context):
            calls.append(goal)
            return PlanProposal("spy", goal, (), "")

    reg = _reg(_cand("spy", PlannerKind.LOCAL, ModelTier.S, planner=Spy()))
    select_planner(PlannerPolicy(PlannerMode.LOCAL_ONLY), reg, CPU_HOST, BLOCKED)
    assert calls == []


def test_best_tier_first_within_kind():
    reg = _reg(LOCAL_S, _cand("local-m", PlannerKind.LOCAL, ModelTier.M))
    sel = select_planner(PlannerPolicy(PlannerMode.LOCAL_ONLY, prefer_larger=True), reg, CPU_HOST, BLOCKED)
    assert sel.chosen.id == "local-m"
    sel = select_planner(PlannerPolicy(PlannerMode.LOCAL_ONLY), reg, CPU_HOST, BLOCKED)
    assert sel.chosen.id == "local-s"  # cheapest first by default


# ---- a proposal is data ----------------------------------------------------
def test_proposal_has_no_execution_surface():
    p = PlanProposal("p", "g", (ProposedToolCall(READ, {}),), "r")
    public = {n for n in dir(p) if not n.startswith("_")}
    assert not ({"execute", "run", "invoke", "call", "dispatch"} & public)
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.goal = "other"  # frozen


@pytest.mark.parametrize("key", ["approved", "operator", "approval_context", "allowed_actions", "tool"])
def test_proposed_call_refuses_invoke_keywords_at_construction(key):
    with pytest.raises(ValueError, match="reserved"):
        ProposedToolCall(READ, {key: True})


def test_proposed_call_arguments_are_copied_and_must_be_json_objects():
    src = {"a": 1}
    c = ProposedToolCall(READ, src)
    src["a"] = 2
    assert c.arguments["a"] == 1
    with pytest.raises(ValueError):
        ProposedToolCall("", {})
    with pytest.raises(ValueError):
        ProposedToolCall(READ, {1: 2})  # type: ignore[dict-item]


# ---- dispatch goes only through GovernedToolset -> ToolBus -------------------
def _spec(tools=frozenset({READ})):
    return AgentSpec(
        agent_id="planner.agent",
        purpose="exec planner proposals",
        owner="alice",
        model_route="local/test",
        allowed_tools=tools,
        tier=ToolRisk.READ_ONLY,
        max_budget=10,
        timeout_seconds=30,
        memory_policy=MemoryPolicy.SESSION,
        stop_condition="done",
        version="1.0.0",
    )


@pytest.fixture
def gov():
    registry = AgentRegistry({READ: ToolRisk.READ_ONLY}, clock=lambda: 1.0)
    registry.register(_spec())
    registry.approve("planner.agent", "bob")
    perms = ToolPermissionRegistry([ToolPermission(READ, "v1", ToolRisk.READ_ONLY)], version="t1")
    bus = ToolBus(perms)
    calls: list[dict] = []

    def handler(**kw):
        calls.append(kw)
        return {"ok": True}

    bus.register(READ, handler, allowed_actions={READ})
    ts = GovernedToolset("planner.agent", bus=bus, operator="op", registry=registry)
    return types.SimpleNamespace(registry=registry, bus=bus, calls=calls, toolset=ts)


def test_planning_alone_executes_nothing(gov):
    proposal = PlanProposal("p", "g", (ProposedToolCall(READ, {"x": 1}),), "r")
    assert gov.calls == [] and gov.bus.audit() == []
    assert proposal.steps[0].tool == READ


def test_dispatch_runs_through_the_governed_toolset_and_bus_audit(gov):
    proposal = PlanProposal("p", "g", (ProposedToolCall(READ, {"x": 1}),), "r")
    outs = dispatch_proposal(proposal, gov.toolset)
    assert gov.calls == [{"x": 1}]
    assert len(outs) == 1 and any(e.get("tool") == READ for e in gov.bus.audit())


def test_dispatch_refuses_tool_outside_agent_spec_and_stops(gov):
    proposal = PlanProposal(
        "p", "g", (ProposedToolCall("risk_compliance.propose_derisk", {}), ProposedToolCall(READ, {})), "r"
    )
    outs = dispatch_proposal(proposal, gov.toolset)
    assert "tool_not_in_agent_spec" in outs[0]
    assert len(outs) == 1  # stops at first refusal
    assert gov.calls == []


def test_dispatch_after_revocation_is_refused(gov):
    proposal = PlanProposal("p", "g", (ProposedToolCall(READ, {}),), "r")
    gov.registry.suspend("planner.agent", "bob", "test")
    outs = dispatch_proposal(proposal, gov.toolset)
    assert len(outs) == 1 and "REFUSED" in outs[0]
    assert "agent_not_approved" in outs[0]
    assert gov.calls == []


def test_dispatch_rejects_a_forged_proposal_that_bypassed_construction(gov):
    forged = ProposedToolCall(READ, {})
    object.__setattr__(forged, "arguments", {"approved": True})  # frozen dataclass bypass
    outs = dispatch_proposal(PlanProposal("p", "g", (forged,), "r"), gov.toolset)
    assert len(outs) == 1 and "REFUSED" in outs[0]
    assert "reserved_argument" in outs[0]
    assert gov.calls == []


def test_dispatch_requires_a_governed_toolset():
    with pytest.raises(TypeError):
        dispatch_proposal(PlanProposal("p", "g", (), "r"), object())  # type: ignore[arg-type]


# ---- structural: no second execution path, no egress -------------------------
def test_module_imports_no_tool_bus_network_or_chain():
    path = pathlib.Path(__file__).resolve().parents[2] / "ai" / "gateway" / "planner_slot.py"
    tree = ast.parse(path.read_text())
    imported = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            imported |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            imported.add(n.module or "")
    banned = ("ai.tools", "ai.gateway.chain", "socket", "http", "urllib", "requests", "httpx", "subprocess", "aiohttp")
    assert not [m for m in imported if any(m == b or m.startswith(b + ".") for b in banned)], imported


def test_reserved_set_covers_the_governance_toolset_set():
    from ai.frameworks import governance
    from ai.gateway.planner_slot import RESERVED_ARGUMENTS

    assert governance._INVOKE_KEYWORDS <= RESERVED_ARGUMENTS
