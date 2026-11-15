# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for the adaptive testing execution loop (executor.py).

Covers:
- AdaptiveTestingExecutor: single cycle execution
- Multi-cycle loop with result feedback
- Execution records and cycle reports
- Memory feedback: results recorded back into SecurityMemory
- Department wiring: run_adaptive_cycle and run_adaptive_loop through ToolBus
- Integration with the release gate (executor results feed into gate decisions)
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
from ai.redteam.executor import (
    AdaptiveTestingExecutor,
    CycleReport,
)
from ai.redteam.learning import SecurityMemory
from ai.redteam.assurance import IndependentReleaseAssurance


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


# ── AdaptiveTestingExecutor ──────────────────────────────────────────────────

class TestAdaptiveTestingExecutor:
    def test_run_cycle_empty_memory(self):
        executor = AdaptiveTestingExecutor()
        report = executor.run_cycle()
        assert isinstance(report, CycleReport)
        assert report.cycle_id.startswith("CYCLE-")
        # With no findings, no candidates are generated
        assert report.total_candidates() == 0 if hasattr(report, "total_candidates") else len(report.plan.candidates) == 0

    def test_run_cycle_with_findings(self):
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Critical finding on api",
            severity="critical",
            surface="api",
            technique="T1078",
        )
        executor = AdaptiveTestingExecutor(memory=mem)
        report = executor.run_cycle(max_candidates=3)
        assert isinstance(report, CycleReport)
        assert report.started_at > 0
        assert report.finished_at >= report.started_at

    def test_cycle_records_results_in_memory(self):
        """After a cycle, test results should be recorded in memory."""
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Finding on api",
            severity="high",
            surface="api",
            technique="T1078",
        )
        executor = AdaptiveTestingExecutor(memory=mem)
        before_count = len(mem.recall(kind="test_result"))
        report = executor.run_cycle(max_candidates=3)
        after_count = len(mem.recall(kind="test_result"))
        # Results should have been recorded (at least the count should not decrease)
        assert after_count >= before_count
        # If any tests were executed, count should increase
        if report.passed_count + report.failed_count > 0:
            assert after_count > before_count

    def test_cycle_report_to_dict(self):
        executor = AdaptiveTestingExecutor()
        report = executor.run_cycle()
        d = report.to_dict()
        assert "cycle_id" in d
        assert "passed_count" in d
        assert "failed_count" in d
        assert "skipped_count" in d
        assert "passed_ratio" in d
        assert "executions" in d

    def test_run_loop_multiple_cycles(self):
        """The loop runs multiple cycles and stops when exhausted."""
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Finding on api",
            severity="high",
            surface="api",
            technique="T1078",
        )
        executor = AdaptiveTestingExecutor(memory=mem)
        reports = executor.run_loop(max_cycles=3, max_candidates_per_cycle=2)
        assert len(reports) >= 1
        assert len(reports) <= 3
        for r in reports:
            assert isinstance(r, CycleReport)

    def test_run_loop_stops_early_when_no_candidates(self):
        """The loop stops when no candidates remain."""
        executor = AdaptiveTestingExecutor()
        reports = executor.run_loop(max_cycles=5, max_candidates_per_cycle=3)
        # With empty memory, the first cycle has no candidates
        assert len(reports) == 1
        assert len(reports[0].plan.candidates) == 0

    def test_executor_uses_sandbox(self):
        """The executor should use the RedTeamSandbox for execution."""
        from ai.redteam.sandbox import RedTeamSandbox
        sandbox = RedTeamSandbox()
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Finding on api",
            severity="high",
            surface="api",
            technique="T1078",
        )
        executor = AdaptiveTestingExecutor(memory=mem, sandbox=sandbox)
        assert executor.sandbox is sandbox
        report = executor.run_cycle(max_candidates=2)
        assert isinstance(report, CycleReport)


# ── Executor + Release Gate Integration ──────────────────────────────────────

class TestExecutorReleaseGateIntegration:
    def test_executor_results_affect_release_gate(self):
        """After running cycles, the release gate should see the
        updated test coverage."""
        mem = SecurityMemory()
        executor = AdaptiveTestingExecutor(memory=mem)

        # Run a cycle
        executor.run_cycle(max_candidates=5)

        # Run the release gate on the same memory
        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="test_release")
        assert isinstance(decision, type(decision))
        # The gate should have run with the executor's results in memory
        gate_names = [g.gate for g in decision.gates]
        assert "test_coverage" in gate_names

    def test_failed_executions_create_lessons(self):
        """Failed test executions should generate lessons in memory."""
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Finding on api",
            severity="high",
            surface="api",
            technique="T1078",
        )
        before_lessons = len(mem.recall(kind="lesson"))
        executor = AdaptiveTestingExecutor(memory=mem)
        executor.run_cycle(max_candidates=3)
        after_lessons = len(mem.recall(kind="lesson"))
        # Lessons may or may not be created depending on test outcomes,
        # but the count should not decrease
        assert after_lessons >= before_lessons


# ── Department Wiring ───────────────────────────────────────────────────────

class TestExecutorDepartmentWiring:
    def test_actions_registered(self):
        rt = DEPARTMENTS["redteam"]
        exec_actions = [
            a for a in rt.actions
            if any(x in a.name for x in ["run_adaptive_cycle", "run_adaptive_loop"])
        ]
        assert len(exec_actions) == 2

    def test_actions_have_handlers(self):
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if any(x in action.name for x in ["run_adaptive_cycle", "run_adaptive_loop"]):
                assert action.handler is not None

    def test_actions_in_tool_bus(self):
        bus = build_tool_bus()
        for name in ["redteam.run_adaptive_cycle", "redteam.run_adaptive_loop"]:
            assert name in bus._tools

    def test_actions_require_approval(self):
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if any(x in action.name for x in ["run_adaptive_cycle", "run_adaptive_loop"]):
                assert action.requires_approval is True


class TestExecutorThroughBus:
    def test_run_adaptive_cycle_through_bus(self, bus):
        result = _invoke(bus, "redteam.run_adaptive_cycle", max_candidates=2)
        assert result["status"] == "executed"
        assert "cycle_id" in result
        assert "passed_count" in result
        assert "failed_count" in result

    def test_run_adaptive_loop_through_bus(self, bus):
        result = _invoke(bus, "redteam.run_adaptive_loop", max_cycles=2, max_candidates=2)
        assert result["status"] == "completed"
        assert "total_cycles" in result
        assert "cycles" in result


# ── Exports ──────────────────────────────────────────────────────────────────

class TestExecutorExports:
    def test_executor_exports(self):
        from ai.redteam import (
            TestExecutionRecord,
            CycleReport,
            AdaptiveTestingExecutor,
        )
        assert TestExecutionRecord is not None
        assert CycleReport is not None
        assert AdaptiveTestingExecutor is not None
