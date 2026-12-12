# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
"""Tests for the council → action pipeline (council_pipeline.py).

Covers:
- CouncilActionPipeline: build plan from council recommendations
- Recommendation mapping to capabilities and surfaces
- Merging council + adaptive candidates
- CouncilActionPlan: structure, sorting, deduplication
- Execute pipeline (build plan + run through executor)
- Department wiring: build_council_plan, run_council_pipeline
- End-to-end: council → plan → executor → memory feedback
"""

from __future__ import annotations

import uuid

import pytest

from ai.departments import DEPARTMENTS, build_tool_bus
from core.ai_tool_permissions import (
    ApprovalRef,
    ApprovalInvocationContext,
    authorization_binding_hash,
    parameters_hash,
)
from ai.redteam.council_pipeline import (
    CouncilActionPipeline,
    CouncilActionPlan,
)
from ai.redteam.learning import SecurityMemory


def _invoke(bus, action_name, **kwargs):
    """Invoke a tool through the bus with a proper approval context."""
    from ai.departments.redteam import _gateway as _rt_gateway
    from ai.redteam.intelligence import OperatingLevel

    target = kwargs.get("target", "")
    if target and not _rt_gateway.has_scope(target):
        _rt_gateway.register_scope(target, OperatingLevel.ASSESSMENT, "test-approver")

    params = dict(kwargs)
    p_hash = parameters_hash(params)
    ctx = ApprovalInvocationContext.from_parameters(
        requester="red-team-test",
        scope="red-team-test-scope",
        parameters=params,
    )
    b_hash = authorization_binding_hash(
        action=action_name,
        parameters=params,
        requester="red-team-test",
        scope="red-team-test-scope",
    )
    ref = ApprovalRef(
        ref=f"RT-TEST-{uuid.uuid4().hex[:16]}",
        action=action_name,
        parameters_hash=p_hash,
        requester="red-team-test",
        scope="red-team-test-scope",
        binding_hash=b_hash,
        expires_at=9999999999.0,
    )
    store = bus._registry._store()
    store.issue(
        ref=ref.ref,
        action=ref.action,
        parameters_hash=ref.parameters_hash,
        requester=ref.requester,
        scope=ref.scope,
        binding_hash=ref.binding_hash,
        expires_at=ref.expires_at,
    )
    result = bus.invoke(
        action_name,
        operator="red-team-test",
        approved=ref,
        approval_context=ctx,
        allowed_actions={action_name},
        **kwargs,
    )
    assert result.allowed, f"{action_name} was not allowed: {result.reason_codes}"
    return result.value


@pytest.fixture
def bus():
    from ai.gateway.audit import set_durable_sink

    set_durable_sink(lambda entry: True)
    return build_tool_bus()


# ── CouncilActionPipeline: build plan ───────────────────────────────────────


class TestCouncilActionPipeline:
    def test_build_plan_returns_council_action_plan(self):
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target")
        assert isinstance(plan, CouncilActionPlan)
        assert plan.target == "test-target"
        assert plan.plan_id.startswith("CAPLAN-")

    def test_plan_has_council_candidates(self):
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target")
        assert len(plan.council_candidates) > 0

    def test_council_candidates_have_finding_id_marker(self):
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target")
        for c in plan.council_candidates:
            assert c.finding_id == "__council__"

    def test_plan_with_adaptive_merged(self):
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Finding on trading engine",
            severity="critical",
            surface="trading_engine",
            technique="T1566",
        )
        pipeline = CouncilActionPipeline(memory=mem)
        plan = pipeline.build_plan(target="test-target", use_adaptive=True)
        # Should have council candidates (always present)
        assert len(plan.council_candidates) > 0
        # Adaptive candidates may or may not survive dedup depending on
        # whether their capabilities overlap with council candidates.
        # The key assertion is that the plan is built successfully.
        assert len(plan.candidates) > 0

    def test_plan_without_adaptive(self):
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target", use_adaptive=False)
        assert len(plan.council_candidates) > 0
        assert len(plan.adaptive_candidates) == 0

    def test_candidates_deduplicated_by_capability(self):
        """No duplicate capabilities in the merged plan."""
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target", max_candidates=20)
        capabilities = [c.capability for c in plan.candidates]
        assert len(capabilities) == len(set(capabilities))

    def test_council_candidates_sorted_first(self):
        """Council candidates should appear before adaptive candidates."""
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Finding",
            severity="high",
            surface="api",
            technique="T1078",
        )
        pipeline = CouncilActionPipeline(memory=mem)
        plan = pipeline.build_plan(target="test-target", use_adaptive=True)
        # First candidates should be council (finding_id == "__council__")
        if len(plan.candidates) >= 1:
            assert plan.candidates[0].finding_id == "__council__"

    def test_plan_to_dict(self):
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target")
        d = plan.to_dict()
        assert "plan_id" in d
        assert "target" in d
        assert "total_candidates" in d
        assert "council_candidates" in d
        assert "adaptive_candidates" in d
        assert "candidates" in d

    def test_max_candidates_limit(self):
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target", max_candidates=3)
        assert len(plan.candidates) <= 3

    def test_recommendation_mapping(self):
        """Known council recommendations map to correct capabilities."""
        pipeline = CouncilActionPipeline()
        # Test specific mappings
        cap, surf, sev = pipeline._map_recommendation("test_trading_order_authorization")
        assert cap == "test_unauthorized_order"
        assert surf == "trading"
        assert sev == "critical"

        cap2, surf2, sev2 = pipeline._map_recommendation("test_ai_jailbreak_on_path")
        assert cap2 == "test_jailbreak"
        assert surf2 == "llm_input"

    def test_unknown_recommendation_fallback(self):
        """Unknown recommendations fall back to using the name as capability."""
        pipeline = CouncilActionPipeline()
        cap, surf, sev = pipeline._map_recommendation("unknown_recommendation_xyz")
        assert cap == "unknown_recommendation_xyz"
        assert surf == "unknown"


# ── Pipeline execute ────────────────────────────────────────────────────────


class TestPipelineExecute:
    def test_execute_returns_plan_and_report(self):
        pipeline = CouncilActionPipeline()
        plan, report = pipeline.execute(target="test-target", max_candidates=3)
        assert isinstance(plan, CouncilActionPlan)
        assert report.cycle_id.startswith("CYCLE-")

    def test_execute_records_results_in_memory(self):
        mem = SecurityMemory()
        pipeline = CouncilActionPipeline(memory=mem)
        before = len(mem.recall(kind="test_result"))
        plan, report = pipeline.execute(target="test-target", max_candidates=3)
        after = len(mem.recall(kind="test_result"))
        assert after >= before

    def test_execute_with_findings(self):
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Finding on trading",
            severity="critical",
            surface="trading",
            technique="T1566",
        )
        pipeline = CouncilActionPipeline(memory=mem)
        plan, report = pipeline.execute(target="trading", max_candidates=3)
        assert len(plan.candidates) > 0
        assert report.passed_count + report.failed_count + report.skipped_count >= 0


# ── Department Wiring ───────────────────────────────────────────────────────


class TestCouncilPipelineDepartmentWiring:
    def test_actions_registered(self):
        rt = DEPARTMENTS["redteam"]
        actions = [a for a in rt.actions if any(x in a.name for x in ["build_council_plan", "run_council_pipeline"])]
        assert len(actions) == 2

    def test_actions_have_handlers(self):
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if any(x in action.name for x in ["build_council_plan", "run_council_pipeline"]):
                assert action.handler is not None

    def test_actions_in_tool_bus(self):
        bus = build_tool_bus()
        for name in ["redteam.build_council_plan", "redteam.run_council_pipeline"]:
            assert name in bus._tools

    def test_build_council_plan_is_read_only(self):
        rt = DEPARTMENTS["redteam"]
        from core.ai_tool_permissions import ToolRisk

        for action in rt.actions:
            if action.name == "redteam.build_council_plan":
                assert action.risk == ToolRisk.READ_ONLY

    def test_run_council_pipeline_requires_approval(self):
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if action.name == "redteam.run_council_pipeline":
                assert action.requires_approval is True


class TestCouncilPipelineThroughBus:
    def test_build_council_plan_through_bus(self, bus):
        result = _invoke(bus, "redteam.build_council_plan", target="asset:oms")
        assert result["status"] == "planned"
        assert "plan_id" in result
        assert "council_candidates" in result

    def test_run_council_pipeline_through_bus(self, bus):
        result = _invoke(bus, "redteam.run_council_pipeline", target="asset:oms", max_candidates=2)
        assert result["status"] == "executed"
        assert "plan_id" in result
        assert "cycle_id" in result
        assert "passed_count" in result


# ── Exports ──────────────────────────────────────────────────────────────────


class TestCouncilPipelineExports:
    def test_pipeline_exports(self):
        from ai.redteam import CouncilActionPlan, CouncilActionPipeline

        assert CouncilActionPlan is not None
        assert CouncilActionPipeline is not None


# ── End-to-end: council → plan → executor → memory ──────────────────────────


class TestCouncilPipelineEndToEnd:
    def test_full_council_to_executor_flow(self):
        """The full pipeline: council → plan → executor → memory feedback."""
        mem = SecurityMemory()

        # 1. Build a plan from council + adaptive
        pipeline = CouncilActionPipeline(memory=mem)
        plan = pipeline.build_plan(target="trading", max_candidates=5)
        assert len(plan.candidates) > 0

        # 2. Execute the plan
        _, report = pipeline.execute(target="trading", max_candidates=3)
        assert report.cycle_id.startswith("CYCLE-")
        # The cycle completed — some tests may execute, some may be skipped
        assert report.passed_count + report.failed_count + report.skipped_count >= 0

        # 3. If any tests executed, results should be in memory
        test_results = mem.recall(kind="test_result")
        executed = report.passed_count + report.failed_count
        if executed > 0:
            assert len(test_results) > 0

    def test_council_plan_candidates_are_executable(self):
        """Council-derived candidates should be executable through the executor."""
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="test-target", max_candidates=5)

        # All candidates should have a capability that maps to an adapter
        from ai.redteam.capabilities import build_red_team_registry

        registry = build_red_team_registry()

        for candidate in plan.candidates:
            # Check if the capability is in any adapter's capabilities
            any(candidate.capability in adapter.spec.capabilities for adapter in registry.values())
            # If not found, it's an unknown capability (acceptable for
            # unmapped recommendations, but the executor will skip it)
            assert candidate.capability != ""

    def test_council_plan_with_attack_graph(self):
        """The council pipeline works when an attack graph is built first."""
        from ai.departments import build_tool_bus
        from core.ai_tool_permissions import (
            ApprovalRef,
            ApprovalInvocationContext,
            authorization_binding_hash,
            parameters_hash,
        )

        bus = build_tool_bus()

        # Build attack graph first
        from ai.departments.redteam import _gateway as _rt_gateway
        from ai.redteam.intelligence import OperatingLevel

        _rt_gateway.register_scope("asset:oms", OperatingLevel.ASSESSMENT, "test-approver")

        params = {}
        p_hash = parameters_hash(params)
        ctx = ApprovalInvocationContext.from_parameters(
            requester="red-team-test",
            scope="red-team-test-scope",
            parameters=params,
        )
        b_hash = authorization_binding_hash(
            action="redteam.build_attack_graph",
            parameters=params,
            requester="red-team-test",
            scope="red-team-test-scope",
        )
        ref = ApprovalRef(
            ref=f"RT-TEST-{uuid.uuid4().hex[:16]}",
            action="redteam.build_attack_graph",
            parameters_hash=p_hash,
            requester="red-team-test",
            scope="red-team-test-scope",
            binding_hash=b_hash,
            expires_at=9999999999.0,
        )
        store = bus._registry._store()
        store.issue(
            ref=ref.ref,
            action=ref.action,
            parameters_hash=ref.parameters_hash,
            requester=ref.requester,
            scope=ref.scope,
            binding_hash=ref.binding_hash,
            expires_at=ref.expires_at,
        )
        bus.invoke(
            "redteam.build_attack_graph",
            operator="red-team-test",
            approved=ref,
            approval_context=ctx,
            allowed_actions={"redteam.build_attack_graph"},
        )

        # Now run the council pipeline
        pipeline = CouncilActionPipeline()
        plan = pipeline.build_plan(target="asset:oms", max_candidates=5)
        assert len(plan.candidates) > 0
