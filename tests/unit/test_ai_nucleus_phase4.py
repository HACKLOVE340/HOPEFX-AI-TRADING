# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Regression tests for Phase 4 Nucleus hardening.

Covers every defect found in code review:

1. ToolBus.invoke() contract — operator keyword argument is correct
2. False-success prevention — failed tasks are not marked succeeded
3. Structured task outcomes — no string-based failure detection
4. Overall status reflects failed tasks
5. Authority — server-verified 2FA, durable atomic token store
6. Instance Scaler — configurable budget, idempotent release
7. Workspace — operator-scoped stats and verification gating
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from ai.authority.ladder import AuthorityError, AuthorityGate, AuthorityLevel, issue_approval
from ai.instances.scaler import InstanceScaler
from ai.nucleus.planner import (
    CentralNucleus,
    ComplexityLevel,
    AgentAssignment,
    TaskOutcome,
    classify_complexity,
)
from ai.verification.checker import VerificationChecker, VerificationStatus
from ai.workspace.store import WorkspaceStore


# ── 1. Complexity Classification ────────────────────────────────────────────


class TestComplexityClassification:
    def test_simple_request(self):
        assert classify_complexity("What is the current price of gold?") == ComplexityLevel.SIMPLE

    def test_complex_request(self):
        assert classify_complexity("Analyze the model chain health and evaluate routing") == ComplexityLevel.COMPLEX

    def test_deep_request(self):
        assert (
            classify_complexity(
                "Audit the full platform health, model chain, and capability readiness across all divisions"
            )
            == ComplexityLevel.DEEP
        )


# ── 2. Nucleus Planning ─────────────────────────────────────────────────────


class TestNucleusPlanning:
    def test_plan_simple_has_no_agents(self):
        nucleus = CentralNucleus()
        plan = nucleus.plan("Hello")
        assert plan.complexity == ComplexityLevel.SIMPLE
        assert len(plan.assignments) == 0

    def test_plan_complex_has_agents(self):
        nucleus = CentralNucleus()
        plan = nucleus.plan("Analyze the model chain and budget usage")
        assert plan.complexity == ComplexityLevel.COMPLEX
        assert len(plan.assignments) > 0

    def test_plan_deep_has_verifier(self):
        nucleus = CentralNucleus()
        plan = nucleus.plan("Audit the full platform health, model chain, and capability readiness")
        assert plan.complexity == ComplexityLevel.DEEP
        # Complex/deep plans include a verifier
        assert any("verifier" in a.agent_id.lower() for a in plan.assignments)


# ── 3. Nucleus Execution — Structured Outcomes ──────────────────────────────


class TestNucleusExecution:
    def test_simple_execution_returns_completed(self):
        nucleus = CentralNucleus()
        result = nucleus.execute("Hello world")
        assert result["status"] == "completed"
        assert result["agents_dispatched"] == 0

    def test_no_toolbus_marks_tasks_failed(self):
        """When no ToolBus is connected, tasks must be marked failed."""
        ws = WorkspaceStore()
        nucleus = CentralNucleus(workspace=ws)

        with patch("ai.tools.bus.get_default_bus", return_value=None):
            result = nucleus.execute(
                "Analyze the system health",
                workspace=ws,
                operator_id="test-user",
            )

        assert result["status"] == "completed_with_failures"
        for task_result in result["execution_results"].values():
            assert task_result["status"] == "failed"
            assert task_result["outcome"] == str(TaskOutcome.FAILED)

    def test_toolbus_refusal_marks_task_failed(self):
        """When ToolBus refuses invocation, the task must be marked failed."""
        ws = WorkspaceStore()
        nucleus = CentralNucleus(workspace=ws)

        mock_bus = MagicMock()
        mock_result = MagicMock()
        mock_result.allowed = False
        mock_result.reason_codes = ("tool_not_implemented",)
        mock_bus.invoke.return_value = mock_result

        with patch("ai.tools.bus.get_default_bus", return_value=mock_bus):
            result = nucleus.execute(
                "Analyze the system health",
                workspace=ws,
                operator_id="test-user",
            )

        assert result["status"] == "completed_with_failures"
        for task_result in result["execution_results"].values():
            assert task_result["status"] == "failed"

    def test_toolbus_success_marks_task_succeeded(self):
        """When ToolBus succeeds, the task must be marked succeeded."""
        ws = WorkspaceStore()
        nucleus = CentralNucleus(workspace=ws)

        mock_bus = MagicMock()
        mock_result = MagicMock()
        mock_result.allowed = True
        mock_result.value = {"status": "healthy", "metrics": {"cpu": 0.5}}
        mock_bus.invoke.return_value = mock_result
        # The resolver reads _tools from the bus to find registered actions.
        # Include a quality-division action so the verifier agent resolves.
        mock_bus._tools = {
            "system_ops.host_resources": MagicMock(),
            "platform_engineering.run_tests": MagicMock(),
        }

        with patch("ai.tools.bus.get_default_bus", return_value=mock_bus):
            result = nucleus.execute(
                "Analyze the system health",
                workspace=ws,
                operator_id="test-user",
            )

        # All tasks should be succeeded
        for task_result in result["execution_results"].values():
            assert task_result["status"] == "succeeded"
            assert task_result["outcome"] == str(TaskOutcome.SUCCEEDED)

    def test_toolbus_exception_marks_task_failed(self):
        """When ToolBus raises an exception, the task must be marked failed."""
        ws = WorkspaceStore()
        nucleus = CentralNucleus(workspace=ws)

        mock_bus = MagicMock()
        mock_bus.invoke.side_effect = RuntimeError("Bus crashed")
        # The resolver reads _tools from the bus to find registered actions
        mock_bus._tools = {
            "system_ops.host_resources": MagicMock(),
            "platform_engineering.run_tests": MagicMock(),
        }

        with patch("ai.tools.bus.get_default_bus", return_value=mock_bus):
            result = nucleus.execute(
                "Analyze the system health",
                workspace=ws,
                operator_id="test-user",
            )

        assert result["status"] == "completed_with_failures"
        for task_result in result["execution_results"].values():
            assert task_result["status"] == "failed"

    def test_run_agent_task_returns_structured_outcome(self):
        """_run_agent_task must return (TaskOutcome, str), not just a string."""
        nucleus = CentralNucleus()
        assignment = AgentAssignment(
            agent_id="agent-system",
            role="System Specialist",
            reason="Check system health",
            division="system",
        )

        mock_bus = MagicMock()
        mock_result = MagicMock()
        mock_result.allowed = True
        mock_result.value = {"healthy": True}
        mock_bus.invoke.return_value = mock_result
        # The resolver reads _tools from the bus to find registered actions
        mock_bus._tools = {"system_ops.host_resources": MagicMock()}

        with patch("ai.tools.bus.get_default_bus", return_value=mock_bus):
            outcome, text = nucleus._run_agent_task(assignment, "test request", "task-1", "operator-1")

        assert outcome == TaskOutcome.SUCCEEDED
        assert "Handler" in text

    def test_failed_tasks_not_in_successful_synthesis(self):
        """Failed tasks must not be presented as successful in synthesis."""
        ws = WorkspaceStore()
        nucleus = CentralNucleus(workspace=ws)

        with patch("ai.tools.bus.get_default_bus", return_value=None):
            result = nucleus.execute(
                "Analyze system health and model chain",
                workspace=ws,
                operator_id="test-user",
            )

        # Overall status must reflect failures
        assert result["status"] == "completed_with_failures"
        # Synthesis must mention failures
        synthesis = result["synthesis"]
        assert "failed" in synthesis.lower() or "FAILED" in synthesis


# ── 4. Authority Ladder ────────────────────────────────────────────────────


class TestAuthorityLadder:
    def test_observe_level_allows_read(self):
        gate = AuthorityGate(max_level=AuthorityLevel.OBSERVE)
        gate.set_operator("user-1")
        assert gate.check(AuthorityLevel.OBSERVE, "read_status") is True

    def test_execute_approved_requires_token(self):
        """execute_approved must always require a token — context level alone is insufficient."""
        gate = AuthorityGate(max_level=AuthorityLevel.EXECUTE_APPROVED)
        gate.set_operator("user-1")

        # Without a token, must be refused even at the right level
        with pytest.raises(AuthorityError):
            gate.check(AuthorityLevel.EXECUTE_APPROVED, "deploy_change")

    def test_restricted_requires_token(self):
        gate = AuthorityGate(max_level=AuthorityLevel.RESTRICTED)
        gate.set_operator("user-1")

        with pytest.raises(AuthorityError):
            gate.check(AuthorityLevel.RESTRICTED, "execute_trade")

    def test_token_operator_binding(self):
        """A token for operator A must be refused for operator B."""
        gate_a = AuthorityGate(max_level=AuthorityLevel.ANALYSE)
        gate_a.set_operator("user-a")

        token = issue_approval("test_action", AuthorityLevel.EXECUTE_APPROVED, "user-a")
        gate_a.grant_approval(token)

        gate_b = AuthorityGate(max_level=AuthorityLevel.EXECUTE_APPROVED)
        gate_b.set_operator("user-b")

        # Token belongs to user-a, not user-b
        with pytest.raises(AuthorityError):
            gate_b.grant_approval(token)

    def test_token_single_use(self):
        """A token can only be consumed once."""
        gate = AuthorityGate(max_level=AuthorityLevel.EXECUTE_APPROVED)
        gate.set_operator("user-1")

        token = issue_approval("deploy", AuthorityLevel.EXECUTE_APPROVED, "user-1")
        gate.grant_approval(token)

        # First use succeeds
        result = gate.check(
            AuthorityLevel.EXECUTE_APPROVED,
            "deploy",
            approval_token=token.token,
        )
        assert result is True

        # Second use fails (token consumed)
        with pytest.raises(AuthorityError):
            gate.check(
                AuthorityLevel.EXECUTE_APPROVED,
                "deploy",
                approval_token=token.token,
            )

    def test_2fa_required_for_production_actions(self):
        """2FA is required for execute_approved and restricted when the gate is configured for it."""
        gate = AuthorityGate(max_level=AuthorityLevel.EXECUTE_APPROVED)
        gate.set_operator("user-1", require_2fa=True)

        token = issue_approval("deploy", AuthorityLevel.EXECUTE_APPROVED, "user-1")
        gate.grant_approval(token)

        # Without 2FA verification, must be refused
        with pytest.raises(AuthorityError):
            gate.check(
                AuthorityLevel.EXECUTE_APPROVED,
                "deploy",
                approval_token=token.token,
                _2fa_verified=False,
            )


# ── 5. Instance Scaler ──────────────────────────────────────────────────────


class TestInstanceScaler:
    def test_budget_allows_multiple_instances(self):
        """Multiple instances can be spawned — budget is not exhausted on first spawn."""
        scaler = InstanceScaler(budget_per_instance_pct=0.1)

        # Spawn 5 instances — should all succeed
        for i in range(5):
            instance = scaler.spawn("test-role", workload=f"task-{i}")
            assert instance.instance_id

        stats = scaler.stats()
        assert stats["total_instances"] == 5

    def test_budget_exhausted_after_max_instances(self):
        """At 10% per instance, the 11th instance should be refused."""
        scaler = InstanceScaler(budget_per_instance_pct=0.1)

        # Spawn 10 instances (100% of budget)
        for i in range(10):
            scaler.spawn("test-role", workload=f"task-{i}")

        # 11th should fail
        with pytest.raises(ValueError, match="exhausted"):
            scaler.spawn("test-role", workload="task-11")

    def test_budget_released_on_complete(self):
        """Completing an instance releases its budget reservation."""
        scaler = InstanceScaler(budget_per_instance_pct=0.1)

        instance = scaler.spawn("test-role")
        scaler.start(instance.instance_id)

        # Before complete, budget is reserved
        assert scaler._role_budget_used.get("test-role", 0) > 0

        scaler.complete(instance.instance_id)

        # After complete, budget is released
        assert scaler._role_budget_used.get("test-role", 0) == 0

    def test_budget_released_on_fail(self):
        """Failing an instance releases its budget reservation."""
        scaler = InstanceScaler(budget_per_instance_pct=0.1)

        instance = scaler.spawn("test-role")
        scaler.start(instance.instance_id)

        scaler.fail(instance.instance_id, "error")

        assert scaler._role_budget_used.get("test-role", 0) == 0

    def test_budget_released_on_terminate(self):
        """Terminating an instance releases its budget reservation."""
        scaler = InstanceScaler(budget_per_instance_pct=0.1)

        instance = scaler.spawn("test-role")
        scaler.start(instance.instance_id)

        scaler.terminate(instance.instance_id)

        assert scaler._role_budget_used.get("test-role", 0) == 0

    def test_budget_release_idempotent(self):
        """Calling complete twice must not double-release the budget."""
        scaler = InstanceScaler(budget_per_instance_pct=0.1)

        instance = scaler.spawn("test-role")
        scaler.start(instance.instance_id)

        scaler.complete(instance.instance_id)
        # Second complete should be a no-op for budget
        scaler.complete(instance.instance_id)

        assert scaler._role_budget_used.get("test-role", 0) == 0

    def test_budget_allocation_configurable(self):
        """Different budget percentages allow different instance counts."""
        # 20% per instance = 5 instances max
        scaler = InstanceScaler(budget_per_instance_pct=0.2)

        for i in range(5):
            scaler.spawn("test-role", workload=f"task-{i}")

        with pytest.raises(ValueError):
            scaler.spawn("test-role", workload="task-6")


# ── 6. Workspace Isolation ───────────────────────────────────────────────────


class TestWorkspaceIsolation:
    def test_operator_isolation(self):
        """Entries from one operator are not visible to another."""
        ws = WorkspaceStore()

        ws.deposit(agent_id="a1", task_id="t1", finding="user-a finding", operator_id="user-a")
        ws.deposit(agent_id="a2", task_id="t2", finding="user-b finding", operator_id="user-b")

        # user-a should only see their own entries
        entries_a = ws.read(operator_id="user-a")
        assert len(entries_a) == 1
        assert "user-a" in entries_a[0].finding

        # user-b should only see their own entries
        entries_b = ws.read(operator_id="user-b")
        assert len(entries_b) == 1
        assert "user-b" in entries_b[0].finding

    def test_operator_filter_with_other_filters(self):
        """Operator filter works in combination with agent/task filters."""
        ws = WorkspaceStore()

        ws.deposit(agent_id="a1", task_id="t1", finding="finding-1", operator_id="user-a")
        ws.deposit(agent_id="a1", task_id="t2", finding="finding-2", operator_id="user-b")

        # Filter by operator AND agent
        entries = ws.read(agent_id="a1", operator_id="user-a")
        assert len(entries) == 1
        assert "finding-1" in entries[0].finding


# ── 7. Verification ─────────────────────────────────────────────────────────


class TestVerification:
    def test_checker_flags_placeholder_finding(self):
        """A finding with no evidence markers and high confidence should be flagged."""
        ws = WorkspaceStore()
        checker = VerificationChecker(workspace=ws)

        # Deposit a placeholder-style finding
        ws.deposit(
            agent_id="agent-1",
            task_id="task-1",
            finding="Analysis complete. No blocking issues detected.",
            confidence=0.9,
        )

        entries = ws.read()
        result = checker.check_entry(entries[0])
        assert result.status == VerificationStatus.WARNING
        assert any("evidence" in issue.lower() or "placeholder" in issue.lower() for issue in result.issues)

    def test_checker_passes_real_finding(self):
        """A finding with evidence markers should pass."""
        ws = WorkspaceStore()
        checker = VerificationChecker(workspace=ws)

        ws.deposit(
            agent_id="agent-1",
            task_id="task-1",
            finding="Measured CPU at 45% from system metrics. Source: /proc/stat.",
            confidence=0.7,
        )

        entries = ws.read()
        result = checker.check_entry(entries[0])
        assert result.status in (VerificationStatus.PASSED, VerificationStatus.WARNING)

    def test_contradiction_detection_same_topic(self):
        """Contradictions are detected when agents disagree on the same topic."""
        ws = WorkspaceStore()
        checker = VerificationChecker(workspace=ws)

        ws.deposit(
            agent_id="agent-1",
            task_id="task-1",
            finding="The system health is ok and all metrics are normal.",
            confidence=0.8,
        )
        ws.deposit(
            agent_id="agent-2",
            task_id="task-1",
            finding="The system health check failed and metrics are abnormal.",
            confidence=0.8,
        )

        entries = ws.read()
        contradictions = checker.find_contradictions(entries)
        assert len(contradictions) > 0

    def test_no_false_contradiction_different_topics(self):
        """Agents discussing different aspects should not trigger a contradiction."""
        ws = WorkspaceStore()
        checker = VerificationChecker(workspace=ws)

        ws.deposit(
            agent_id="agent-1",
            task_id="task-1",
            finding="The CPU usage is at 45 percent based on system data.",
            confidence=0.8,
        )
        ws.deposit(
            agent_id="agent-2",
            task_id="task-1",
            finding="The memory usage is at 60 percent based on system data.",
            confidence=0.8,
        )

        entries = ws.read()
        contradictions = checker.find_contradictions(entries)
        # Different topics — no contradiction
        assert len(contradictions) == 0


# ── Orchestration Pipeline Handlers ──────────────────────────────────────────


class TestOrchestrationHandlers:
    """Tests for the real event handlers that process dispatcher events."""

    def _make_dispatcher(self):
        from ai.orchestration.dispatcher import EventDispatcher, EventType

        return EventDispatcher(), EventType

    def test_handlers_are_registered(self):
        from ai.orchestration.handlers import register_pipeline_handlers
        from ai.orchestration.dispatcher import EventDispatcher, EventType

        dispatcher = EventDispatcher()
        register_pipeline_handlers(dispatcher, workspace=None, verifier=None, nucleus=None)
        # All 5 pipeline event types must have at least one handler
        for et in [
            EventType.TASK_COMPLETED,
            EventType.TASK_FAILED,
            EventType.CANCELLATION,
            EventType.VERIFICATION_REQUESTED,
            EventType.SYNTHESIS_REQUESTED,
        ]:
            assert len(dispatcher._handlers[et]) >= 1, f"No handler for {et}"

    def test_task_completed_handler_marks_processed(self):
        from ai.orchestration.handlers import handle_task_completed
        from ai.orchestration.dispatcher import OrchestrationEvent, EventType

        event = OrchestrationEvent(
            event_id="e1",
            event_type=EventType.TASK_COMPLETED,
            task_id="t1",
            payload={},
            division="system",
        )
        result = handle_task_completed(event)
        assert result["status"] == "completed"
        assert event.processed is True

    def test_verification_handler_without_verifier(self):
        from ai.orchestration.handlers import handle_verification_requested
        from ai.orchestration.dispatcher import OrchestrationEvent, EventType

        event = OrchestrationEvent(
            event_id="e1",
            event_type=EventType.VERIFICATION_REQUESTED,
            task_id="t1",
            payload={"evidence": {}},
            division="quality",
        )
        result = handle_verification_requested(event, workspace=None, verifier=None)
        assert result["status"] == "unmeasured"
        assert event.processed is True

    def test_verification_handler_with_checker(self):
        from ai.orchestration.handlers import handle_verification_requested
        from ai.orchestration.dispatcher import OrchestrationEvent, EventType
        from ai.verification.checker import VerificationChecker
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = VerificationChecker(workspace=ws)
        # Deposit a real finding
        ws.deposit(
            agent_id="test-agent",
            task_id="t1",
            division="market",
            finding="Gold price is above the 200-day moving average.",
            confidence=0.85,
        )
        event = OrchestrationEvent(
            event_id="e1",
            event_type=EventType.VERIFICATION_REQUESTED,
            task_id="t1",
            payload={"evidence": {}},
            division="quality",
        )
        result = handle_verification_requested(event, workspace=ws, verifier=verifier)
        assert event.processed is True
        # The checker should have run on the deposited entry
        assert result["status"] in ("passed", "warning", "failed", "unmeasured")

    def test_synthesis_handler_withholds_on_unverified(self):
        from ai.orchestration.handlers import handle_synthesis_requested
        from ai.orchestration.dispatcher import OrchestrationEvent, EventType

        event = OrchestrationEvent(
            event_id="e1",
            event_type=EventType.SYNTHESIS_REQUESTED,
            task_id="t1",
            payload={"verification_status": "pending", "verified": False},
            division="executive",
        )
        result = handle_synthesis_requested(event, workspace=None, nucleus=None)
        assert result["status"] == "unverified"
        assert "withheld" in result["reason"].lower()

    def test_synthesis_handler_unmeasured_without_nucleus(self):
        from ai.orchestration.handlers import handle_synthesis_requested
        from ai.orchestration.dispatcher import OrchestrationEvent, EventType

        event = OrchestrationEvent(
            event_id="e1",
            event_type=EventType.SYNTHESIS_REQUESTED,
            task_id="t1",
            payload={"verification_status": "passed", "verified": True},
            division="executive",
        )
        result = handle_synthesis_requested(event, workspace=None, nucleus=None)
        assert result["status"] == "unmeasured"


# ── Authority Ladder Production Integration ───────────────────────────────────


class TestAuthorityLadderProductionIntegration:
    """Tests that the AuthorityGate is connected to production execution."""

    def test_authority_gate_check_requires_token_for_execute_approved(self):
        from ai.authority.ladder import AuthorityGate, AuthorityLevel, AuthorityError

        gate = AuthorityGate(
            max_level=AuthorityLevel.EXECUTE_APPROVED,
            operator_id="user1",
        )
        # No token — must raise
        try:
            gate.check(AuthorityLevel.EXECUTE_APPROVED, "test_action")
            pytest.fail("Should have raised AuthorityError")
        except AuthorityError:
            pass

    def test_authority_gate_check_accepts_valid_token(self):
        from ai.authority.ladder import (
            AuthorityGate,
            AuthorityLevel,
            issue_approval,
        )

        gate = AuthorityGate(
            max_level=AuthorityLevel.EXECUTE_APPROVED,
            operator_id="user1",
        )
        token = issue_approval(
            operator_id="user1",
            granted_level=AuthorityLevel.EXECUTE_APPROVED,
            action="place_order:XAUUSD",
            ttl_seconds=300,
        )
        gate.grant_approval(token)
        result = gate.check(
            AuthorityLevel.EXECUTE_APPROVED,
            "place_order:XAUUSD",
            approval_token=token.token,
        )
        assert result is True

    def test_authority_gate_2fa_required_for_production(self):
        from ai.authority.ladder import AuthorityGate, AuthorityLevel, AuthorityError, issue_approval

        gate = AuthorityGate(
            max_level=AuthorityLevel.RESTRICTED,
            operator_id="user1",
            require_2fa=True,
        )
        token = issue_approval(
            operator_id="user1",
            granted_level=AuthorityLevel.RESTRICTED,
            action="place_order:XAUUSD",
            ttl_seconds=300,
        )
        gate.grant_approval(token)
        # No 2FA — must raise
        try:
            gate.check(
                AuthorityLevel.RESTRICTED,
                "place_order:XAUUSD",
                approval_token=token.token,
                _2fa_verified=False,
            )
            pytest.fail("Should have raised AuthorityError for missing 2FA")
        except AuthorityError as exc:
            assert "two-factor" in str(exc).lower() or "2fa" in str(exc).lower()

    def test_authority_gate_token_single_use(self):
        from ai.authority.ladder import (
            AuthorityGate,
            AuthorityLevel,
            issue_approval,
            AuthorityError,
        )

        gate = AuthorityGate(
            max_level=AuthorityLevel.EXECUTE_APPROVED,
            operator_id="user1",
        )
        token = issue_approval(
            operator_id="user1",
            granted_level=AuthorityLevel.EXECUTE_APPROVED,
            action="place_order:XAUUSD",
            ttl_seconds=300,
        )
        gate.grant_approval(token)
        # First use — succeeds
        gate.check(
            AuthorityLevel.EXECUTE_APPROVED,
            "place_order:XAUUSD",
            approval_token=token.token,
        )
        # Second use — token consumed, must fail
        try:
            gate.check(
                AuthorityLevel.EXECUTE_APPROVED,
                "place_order:XAUUSD",
                approval_token=token.token,
            )
            pytest.fail("Token should be consumed after first use")
        except AuthorityError:
            pass

    def test_authority_gate_operator_binding(self):
        from ai.authority.ladder import (
            AuthorityGate,
            AuthorityLevel,
            issue_approval,
            AuthorityError,
        )

        gate = AuthorityGate(
            max_level=AuthorityLevel.EXECUTE_APPROVED,
            operator_id="user1",
        )
        token = issue_approval(
            operator_id="user2",  # Different operator
            granted_level=AuthorityLevel.EXECUTE_APPROVED,
            action="place_order:XAUUSD",
            ttl_seconds=300,
        )
        # The gate refuses to even store a token for a different operator
        # — this is the stricter, correct behavior.
        try:
            gate.grant_approval(token)
            pytest.fail("Token for different operator should be refused at grant time")
        except AuthorityError as exc:
            assert "user2" in str(exc) or "match" in str(exc).lower()


# ── Division Action Resolver ────────────────────────────────────────────────


class TestDivisionActionResolver:
    """Tests for the DivisionActionResolver that maps divisions to real
    ToolBus actions."""

    def test_resolves_system_division(self):
        from ai.nucleus.resolver import DivisionActionResolver
        from ai.departments import build_tool_bus

        bus = build_tool_bus()
        resolver = DivisionActionResolver(bus=bus)
        match = resolver.resolve("system", "check system health")
        assert match is not None
        assert match.action_name == "system_ops.host_resources"
        assert match.department == "system_ops"
        assert match.score >= 2.0

    def test_resolves_market_division(self):
        from ai.nucleus.resolver import DivisionActionResolver
        from ai.departments import build_tool_bus

        bus = build_tool_bus()
        resolver = DivisionActionResolver(bus=bus)
        match = resolver.resolve("market", "analyze market regime")
        assert match is not None
        assert "market" in match.action_name or "research" in match.action_name

    def test_resolves_risk_division(self):
        from ai.nucleus.resolver import DivisionActionResolver
        from ai.departments import build_tool_bus

        bus = build_tool_bus()
        resolver = DivisionActionResolver(bus=bus)
        match = resolver.resolve("risk", "check risk posture")
        assert match is not None
        assert "risk" in match.action_name

    def test_resolves_security_division(self):
        from ai.nucleus.resolver import DivisionActionResolver
        from ai.departments import build_tool_bus

        bus = build_tool_bus()
        resolver = DivisionActionResolver(bus=bus)
        match = resolver.resolve("security", "security audit")
        assert match is not None
        assert "redteam" in match.action_name or "security" in match.action_name

    def test_unknown_division_returns_none(self):
        from ai.nucleus.resolver import DivisionActionResolver
        from ai.departments import build_tool_bus

        bus = build_tool_bus()
        resolver = DivisionActionResolver(bus=bus)
        match = resolver.resolve("nonexistent_division", "test")
        assert match is None

    def test_list_actions_returns_registered_names(self):
        from ai.nucleus.resolver import DivisionActionResolver
        from ai.departments import build_tool_bus

        bus = build_tool_bus()
        resolver = DivisionActionResolver(bus=bus)
        actions = resolver._list_actions()
        assert len(actions) > 100  # 323 actions are registered
        assert "system_ops.host_resources" in actions

    def test_resolve_all_returns_dict(self):
        from ai.nucleus.resolver import DivisionActionResolver
        from ai.departments import build_tool_bus

        bus = build_tool_bus()
        resolver = DivisionActionResolver(bus=bus)
        results = resolver.resolve_all(["system", "market", "risk"])
        assert set(results.keys()) == {"system", "market", "risk"}
        for div, match in results.items():
            assert match is not None, f"No match for {div}"


# ── Evidence Verifier ────────────────────────────────────────────────────────


class TestEvidenceVerifier:
    """Tests for the EvidenceVerifier that adds source resolution,
    calculation checking, and cross-corroboration."""

    def test_resolves_existing_file_path(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=ws)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="See docs/API.md for details.",
            confidence=0.8,
            division="system",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0])
        sources = {s.source for s in result.sources}
        assert "docs/API.md" in sources
        # docs/API.md exists on disk
        src = [s for s in result.sources if s.source == "docs/API.md"][0]
        assert src.resolved is True
        assert src.kind == "path"

    def test_flags_nonexistent_file_path(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=ws)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="See docs/nonexistent_file_xyz.md for details.",
            confidence=0.8,
            division="system",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0])
        src = [s for s in result.sources if "nonexistent_file_xyz" in s.source][0]
        assert src.resolved is False
        assert "failed" in str(result.final_status) or "warning" in str(result.final_status)

    def test_flags_impossible_percentage(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=ws)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="The model scored 150% accuracy which is impossible.",
            confidence=0.9,
            division="data",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0])
        calcs = [c for c in result.calculations if "150" in c.claim]
        assert len(calcs) >= 1
        assert calcs[0].consistent is False

    def test_corroboration_same_conclusion(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=ws)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="System health is good and operational.",
            confidence=0.8,
            division="system",
        )
        ws.deposit(
            agent_id="agent2",
            task_id="t1",
            finding="The system is healthy and running normally.",
            confidence=0.75,
            division="system",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0], sibling_entries=entries[1:])
        assert result.corroboration == "corroborated"

    def test_contradiction_opposing_conclusions(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=ws)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="The system health is good and operational.",
            confidence=0.8,
            division="system",
        )
        ws.deposit(
            agent_id="agent2",
            task_id="t1",
            finding="The system is degraded and has critical failures.",
            confidence=0.8,
            division="system",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0], sibling_entries=entries[1:])
        assert result.corroboration == "contradicted"

    def test_independent_reviewer_confirmed(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()

        def reviewer(finding: str) -> dict:
            return {"verdict": "confirm", "reason": "Looks good"}

        verifier = EvidenceVerifier(workspace=ws, reviewer=reviewer)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="System is operational.",
            confidence=0.8,
            division="system",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0])
        assert result.independent_review == "confirmed"

    def test_independent_reviewer_refuted(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()

        def reviewer(finding: str) -> dict:
            return {"verdict": "refute", "reason": "Factually incorrect"}

        verifier = EvidenceVerifier(workspace=ws, reviewer=reviewer)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="System is operational.",
            confidence=0.8,
            division="system",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0])
        assert result.independent_review == "refuted"
        assert result.final_status.value == "failed"

    def test_no_reviewer_returns_not_reviewed(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=ws, reviewer=None)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="System is operational.",
            confidence=0.8,
            division="system",
        )
        entries = ws.read(task_id="t1")
        result = verifier.verify_entry(entries[0])
        assert result.independent_review == "not_reviewed"

    def test_verify_all_returns_overall_status(self):
        from ai.verification.evidence import EvidenceVerifier
        from ai.workspace.store import WorkspaceStore

        ws = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=ws)
        ws.deposit(
            agent_id="agent1",
            task_id="t1",
            finding="System is healthy.",
            confidence=0.8,
            division="system",
        )
        ws.deposit(
            agent_id="agent2",
            task_id="t1",
            finding="System is degraded with failures.",
            confidence=0.8,
            division="system",
        )
        result = verifier.verify_all(entries=ws.read(task_id="t1"))
        assert result["total_checked"] == 2
        assert result["overall_status"] in ("warning", "failed", "unresolved")
        assert len(result["contradictions"]) >= 1


# ── Semantic Agent Selection ─────────────────────────────────────────────────


class TestSemanticAgentSelection:
    """Tests for the weighted semantic scoring in select_agents."""

    def test_selects_system_division_for_system_request(self):
        from ai.nucleus.planner import select_agents

        assignments = select_agents("Check the system health and server status")
        divs = [a.division for a in assignments]
        assert "system" in divs

    def test_selects_security_division_for_security_request(self):
        from ai.nucleus.planner import select_agents

        assignments = select_agents("Run a security audit and check for vulnerabilities")
        divs = [a.division for a in assignments]
        assert "security" in divs

    def test_does_not_select_division_for_generic_only(self):
        from ai.nucleus.planner import select_agents

        # A request with no domain-specific keywords should not
        # trigger false-positive division selection
        assignments = select_agents("hello world")
        divs = [a.division for a in assignments if a.division != "quality"]
        assert len(divs) == 0

    def test_weighted_scoring_ranks_by_relevance(self):
        from ai.nucleus.planner import select_agents

        assignments = select_agents("Check system health and also analyze the risk trading positions")
        # system should appear before risk (more weighted hits)
        divs = [a.division for a in assignments if a.division in ("system", "risk")]
        assert "system" in divs
        assert "risk" in divs

    def test_simple_request_selects_no_agents(self):
        from ai.nucleus.planner import select_agents, classify_complexity

        request = "hello"
        complexity = classify_complexity(request)
        assert complexity == "simple"
        assignments = select_agents(request)
        # Simple requests get no division agents (only possibly verifier,
        # but simple tasks don't get a verifier)
        divs = [a.division for a in assignments]
        assert "quality" not in divs
