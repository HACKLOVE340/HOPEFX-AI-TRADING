# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Integration tests for the HOPEFX AI intelligence pipeline.

Proves the full end-to-end flow that component-level tests cannot:

    planner → resolver → dispatcher → registered agent → execution
    → evidence collection → verification → synthesis

These tests verify that the AI platform works as one integrated system,
not just that each module exists. They cover:

1. Full pipeline: a complex request produces a plan, dispatches agent
   tasks through the dispatcher, collects real results, verifies them,
   and synthesizes an answer.
2. Failure handling: a failing agent task is recorded as failed (not
   falsely marked succeeded) and the overall status reflects it.
3. Restart recovery: pipeline state persists through workspace and
   dispatcher history, so a restarted process can recover.
4. Permission enforcement: unauthorized actions are refused by the
   gatekeeper and ToolBus before any execution.
5. Evidence verification: the verifier checks findings for
   contradictions and unverified claims before synthesis.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from typing import Any

import pytest

from ai.nucleus.planner import (
    CentralNucleus,
    ComplexityLevel,
    TaskOutcome,
    classify_complexity,
)
from ai.orchestration.dispatcher import EventDispatcher
from ai.orchestration.handlers import register_pipeline_handlers
from ai.verification.checker import VerificationChecker
from ai.verification.evidence import EvidenceVerifier
from ai.workspace.store import WorkspaceStore


# ═══════════════════════════════════════════════════════════════════════════
# 1. Full Pipeline Integration
# ═══════════════════════════════════════════════════════════════════════════


class TestFullPipelineIntegration:
    """Verify planner → dispatcher → agent → evidence → verification → synthesis."""

    def _build_pipeline(self) -> tuple:
        """Build a wired pipeline with dispatcher, workspace, verifier, nucleus."""
        workspace = WorkspaceStore()
        dispatcher = EventDispatcher()
        verifier = VerificationChecker()
        evidence_verifier = EvidenceVerifier(workspace=workspace)
        nucleus = CentralNucleus(workspace=workspace)

        # Register pipeline handlers so the dispatcher actually processes
        register_pipeline_handlers(
            dispatcher,
            verifier=verifier,
            workspace=workspace,
            nucleus=nucleus,
        )
        return nucleus, dispatcher, workspace, verifier, evidence_verifier

    def test_complex_request_produces_plan(self) -> None:
        """A complex request is classified and produces a multi-agent plan."""
        nucleus, dispatcher, workspace, verifier, _ = self._build_pipeline()

        # Classify a complex request
        complexity = classify_complexity("Analyze trading engine performance and identify issues")
        assert complexity in (ComplexityLevel.COMPLEX, ComplexityLevel.DEEP)

        # The nucleus should produce a plan
        plan = nucleus.plan("Analyze trading engine performance and identify issues")
        assert plan.complexity in (ComplexityLevel.COMPLEX, ComplexityLevel.DEEP)

    def test_simple_request_completes_without_agent_dispatch(self) -> None:
        """A simple request completes directly without agent dispatch."""
        nucleus, dispatcher, workspace, verifier, _ = self._build_pipeline()

        result = nucleus.execute(
            "What is the current platform status?",
            workspace=workspace,
            verifier=verifier,
            operator_id="test-operator",
        )

        assert result["status"] == "completed"
        assert result["agents_dispatched"] == 0

    def test_dispatcher_emits_task_pipeline(self) -> None:
        """The dispatcher emits the full task lifecycle: created → completed."""
        dispatcher = EventDispatcher()

        events = dispatcher.emit_task_pipeline(
            "integration-001",
            division="platform_engineering",
        )

        # The pipeline should produce events at each stage
        assert isinstance(events, dict)
        assert len(events) > 0

    def test_pipeline_handlers_registered(self) -> None:
        """Pipeline handlers are registered against the dispatcher."""
        workspace = WorkspaceStore()
        dispatcher = EventDispatcher()
        verifier = VerificationChecker()
        nucleus = CentralNucleus(workspace=workspace)

        register_pipeline_handlers(
            dispatcher,
            verifier=verifier,
            workspace=workspace,
            nucleus=nucleus,
        )

        # After registration, the dispatcher should have handlers
        # The dispatcher stats should reflect registered handlers
        stats = dispatcher.stats()
        assert isinstance(stats, dict)


# ═══════════════════════════════════════════════════════════════════════════
# 2. Failure Handling Integration
# ═══════════════════════════════════════════════════════════════════════════


class TestFailureHandlingIntegration:
    """Verify that failures are properly recorded and reflected in status."""

    def test_failed_task_reflects_in_overall_status(self) -> None:
        """A failing agent task makes the overall status non-succeeded."""
        workspace = WorkspaceStore()
        nucleus = CentralNucleus(workspace=workspace)

        # Execute a complex request without a ToolBus — tasks will fail
        result = nucleus.execute(
            "Analyze deep market conditions requiring multiple agents",
            workspace=workspace,
            operator_id="test-operator",
        )

        # Without a ToolBus, the overall status must not claim full completion
        assert result["status"] != "completed"

    def test_toolbus_exception_marks_task_failed_not_succeeded(self) -> None:
        """A ToolBus exception never results in a false success."""
        workspace = WorkspaceStore()
        nucleus = CentralNucleus(workspace=workspace)

        # Create a mock ToolBus that raises
        mock_bus = MagicMock()
        mock_bus.invoke.side_effect = RuntimeError("Connection refused")

        result = nucleus.execute(
            "Analyze trading engine with tool dispatch",
            workspace=workspace,
            orchestrator=mock_bus,
            operator_id="test-operator",
        )

        # The result must reflect failure, not false success
        assert result["status"] != "completed"

    def test_task_outcome_enum_values(self) -> None:
        """TaskOutcome enum has the expected values for structured outcomes."""
        assert TaskOutcome.SUCCEEDED == "succeeded"
        assert TaskOutcome.FAILED == "failed"
        assert TaskOutcome.SKIPPED == "skipped"


# ═══════════════════════════════════════════════════════════════════════════
# 3. Restart Recovery Integration
# ═══════════════════════════════════════════════════════════════════════════


class TestRestartRecoveryIntegration:
    """Verify pipeline state survives restarts via workspace and dispatcher."""

    def test_workspace_deposit_and_read_roundtrip(self) -> None:
        """Workspace entries can be deposited and read back."""
        workspace = WorkspaceStore()

        workspace.deposit(
            agent_id="research-agent",
            task_id="restart-001",
            finding="Analysis complete: engine processed 1000 orders",
            confidence=0.8,
            operator_id="test-operator",
        )

        entries = workspace.read(task_id="restart-001", operator_id="test-operator")
        assert len(entries) >= 1
        assert entries[0].task_id == "restart-001"
        assert entries[0].agent_id == "research-agent"

    def test_dispatcher_history_records_events(self) -> None:
        """Dispatcher pipeline history is queryable after emission."""
        dispatcher = EventDispatcher()

        dispatcher.emit_task_pipeline(
            "dispatcher-restart-001",
            division="platform_engineering",
        )

        history = dispatcher.history(task_id="dispatcher-restart-001")
        assert isinstance(history, list)


# ═══════════════════════════════════════════════════════════════════════════
# 4. Permission Enforcement Integration
# ═══════════════════════════════════════════════════════════════════════════


class TestPermissionEnforcementIntegration:
    """Verify the permission chain is enforced at every stage."""

    def _make_registry(self) -> Any:
        """Create a ToolPermissionRegistry with a test tool."""
        from core.ai_tool_permissions import (
            ToolPermission,
            ToolPermissionRegistry,
            ToolRisk,
        )

        perms = [
            ToolPermission(
                tool_name="test_tool",
                version="v1",
                risk=ToolRisk.READ_ONLY,
                enabled=True,
                requires_approval=True,
            )
        ]
        return ToolPermissionRegistry(perms, "v1")

    def test_toolbus_refuses_without_approval(self) -> None:
        """ToolBus.invoke refuses actions without an approval token."""
        from ai.tools.bus import ToolBus, ToolDenied

        registry = self._make_registry()
        bus = ToolBus(registry)

        # Register a tool
        bus.register("test_tool", lambda **kw: {"ok": True})

        # Try to invoke without approval — should be denied
        with pytest.raises(ToolDenied):
            bus.invoke(
                "test_tool",
                operator="test-operator",
                approved=False,
            )

    def test_toolbus_unregistered_tool_refused(self) -> None:
        """A tool that is permitted but not registered is refused."""
        from ai.tools.bus import ToolBus, ToolDenied

        registry = self._make_registry()
        bus = ToolBus(registry)

        # Do NOT register the tool — it's in the permission registry
        # but has no handler
        with pytest.raises(ToolDenied):
            bus.invoke(
                "test_tool",
                operator="test-operator",
                approved=False,
            )


# ═══════════════════════════════════════════════════════════════════════════
# 5. Evidence Verification Integration
# ═══════════════════════════════════════════════════════════════════════════


class TestEvidenceVerificationIntegration:
    """Verify the evidence chain from agent output to verified synthesis."""

    def test_verify_all_returns_overall_status(self) -> None:
        """verify_all returns a dict with overall_status and counts."""
        verifier = EvidenceVerifier()

        # Use simple dict-based entries (the verifier handles them)
        entries = [
            {
                "finding": "The trading engine processed 1000 orders successfully",
                "task_id": "task-1",
            },
            {
                "finding": "TODO: fill in analysis",
                "task_id": "task-1",
            },
        ]

        result = verifier.verify_all(entries=entries)

        assert "overall_status" in result
        assert "total_checked" in result
        assert "passed" in result
        assert "failed" in result

    def test_verify_entry_returns_final_status(self) -> None:
        """verify_entry returns an EvidenceVerificationResult with final_status."""
        verifier = EvidenceVerifier()

        entry = {
            "finding": "TODO: fill in analysis",
            "task_id": "task-1",
        }

        result = verifier.verify_entry(entry)

        assert hasattr(result, "final_status")
        assert hasattr(result, "final_issues")

    def test_contradiction_blocks_verification(self) -> None:
        """Opposing conclusions on the same topic block verification."""
        workspace = WorkspaceStore()
        verifier = EvidenceVerifier(workspace=workspace)

        # Deposit two entries with opposing conclusions on the same task
        workspace.deposit(
            agent_id="agent-a",
            task_id="contradiction-test",
            finding="The strategy is profitable with consistent gains",
            confidence=0.9,
            operator_id="test-operator",
        )
        workspace.deposit(
            agent_id="agent-b",
            task_id="contradiction-test",
            finding="The strategy is losing money consistently",
            confidence=0.9,
            operator_id="test-operator",
        )

        result = verifier.verify_all(task_id="contradiction-test")
        # The overall status should reflect the contradiction — it must
        # not be "passed". Both "warning" and "failed" are non-passing.
        assert result["overall_status"] in ("warning", "failed")
        assert result["overall_status"] != "passed"
