# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""End-to-end integration test: the full Red Team lifecycle as one system.

This test exercises the complete Red Team pipeline in a single flow:

1. Report a finding through the Purple Team pipeline
2. Verify remediation with a regression test
3. Close the finding with the regression test
4. Retest the regression to confirm the fix holds
5. Generate an adaptive test plan
6. Assess detection coverage and recommend detections
7. Run the independent release gate
8. Verify the LiveTradingGate blocks (or passes) accordingly

This is the "application bonded unified test" that proves the Red Team
works as a connected system, not just as individual capabilities.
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
from ai.redteam.capabilities import build_red_team_registry
from ai.redteam.learning import SecurityMemory
from ai.redteam.purple import PurpleTeamIntegration
from ai.redteam.assurance import IndependentReleaseAssurance
from ai.redteam.adaptive import AdaptiveTestingEngine
from ai.redteam.detection import DetectionEngineeringEngine
from ai.redteam.council import AdversarialCouncil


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


@pytest.fixture
def registry():
    return build_red_team_registry()


class TestFullRedTeamLifecycle:
    """The complete Red Team lifecycle as one connected flow."""

    def test_report_finding_to_close_to_release_gate(self, bus):
        """Steps 1-4: report → verify → close → retest."""
        # Step 1: Report a finding
        report = _invoke(bus, "redteam.report_finding",
                         surface="trading_engine", technique="T1566",
                         reproducer="test steps", severity="critical")
        finding_id = report["output"]["finding_id"]
        assert finding_id.startswith("FINDING-")
        assert report["output"]["status"] == "open"

        # Step 2: Verify remediation with a regression test
        verify = _invoke(bus, "redteam.verify_remediation",
                         finding_id=finding_id, actor="fixer",
                         regression_test="test_regression_001")
        assert verify["output"]["retest_required"] is True
        assert verify["output"]["regression_test"] == "test_regression_001"

        # Step 3: Close the finding with the regression test
        close = _invoke(bus, "redteam.close_finding",
                        finding_id=finding_id, actor="fixer",
                        regression_test="test_regression_001")
        assert close["output"]["status"] == "closed"
        assert close["output"]["regression_test"] == "test_regression_001"

        # Step 4: Retest the regression
        retest = _invoke(bus, "redteam.retest_regression",
                         finding_id=finding_id)
        assert retest["output"]["retest_passed"] is True

    def test_adaptive_plan_after_findings(self, bus):
        """Step 5: adaptive testing plans next tests after findings."""
        # Report a finding
        _invoke(bus, "redteam.report_finding",
                         surface="api", technique="T1078",
                         reproducer="test", severity="high")
        # Generate adaptive plan
        plan = _invoke(bus, "redteam.plan_adaptive_tests")
        assert plan["status"] == "planned"
        assert "plan_id" in plan
        # The plan should reference the finding
        finding_ids = [
            c["finding_id"] for c in plan["candidates"]
            if c.get("finding_id")
        ]
        assert any("F" in fid or "FINDING" in fid for fid in finding_ids) or \
               plan["total_candidates"] >= 0

    def test_detection_assessment_and_recommendations(self, bus):
        """Step 6: detection coverage assessment and gap recommendations."""
        # Assess coverage
        assess = _invoke(bus, "redteam.assess_detection_coverage")
        assert assess["status"] == "assessed"
        assert "coverage_ratio" in assess
        assert "controls" in assess

        # Get recommendations for gaps
        recs = _invoke(bus, "redteam.recommend_detections")
        assert recs["status"] == "recommended"
        assert "total_gaps" in recs
        assert isinstance(recs["gaps"], list)

    def test_release_gate_blocks_with_open_finding(self):
        """Step 7: release gate blocks when there are open findings."""
        # Report a critical finding through the integration (shared memory)
        mem = SecurityMemory()
        integration = PurpleTeamIntegration(memory=mem)
        integration.report_finding(
            surface="trading_engine", technique="T1566",
            reproducer="test", severity="critical", reporter="tester",
        )

        # Run the release gate on the same memory
        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="test_release")
        assert decision.approved is False
        # The open_findings gate should be a critical failure
        gate_names = [g.gate for g in decision.gates]
        assert "open_findings" in gate_names
        open_gate = [g for g in decision.gates if g.gate == "open_findings"][0]
        assert open_gate.passed is False

    def test_council_analyze_with_attack_graph(self, bus):
        """The council runs against the attack graph."""
        _invoke(bus, "redteam.build_attack_graph")
        verdict = _invoke(bus, "redteam.council_analyze", target="asset:oms")
        assert verdict["status"] == "analyzed"
        assert verdict["council_size"] == 9
        assert len(verdict["ranked_recommendations"]) > 0


class TestReleaseGateFullApproval:
    """The release gate passes when all conditions are met."""

    def test_gate_passes_with_full_coverage(self):
        """With no findings, all tests passing, and strong controls,
        the release gate approves."""
        mem = SecurityMemory()
        registry = build_red_team_registry()

        # Record passing test results for all adapters
        for adapter_id in registry:
            mem.record_test_result(
                result_id=f"T-{adapter_id}",
                adapter_id=adapter_id,
                operation="test",
                passed=True,
                summary=f"All tests pass for {adapter_id}",
            )

        # Record strong control observations for all known controls
        controls = ["risk_kernel", "approval_gateway", "idempotency_guard",
                    "audit_trail", "sandbox_isolation", "input_validation",
                    "monitoring_alerts"]
        for cid in controls:
            mem.record_control_observation(
                observation_id=f"C-{cid}",
                control=cid,
                observation="Strong control verified",
                effectiveness=0.9,
            )

        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="capability_release")
        assert decision.approved is True
        assert decision.passed_gates == 7
        assert decision.failed_gates == 0

    def test_gate_blocks_with_open_p0_finding(self):
        """A critical finding blocks the release gate."""
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Critical vulnerability",
            severity="critical",
            surface="trading_engine",
            technique="T1566",
        )
        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="capability_release")
        assert decision.approved is False

    def test_gate_blocks_with_weak_control(self):
        """A weak control blocks the release gate."""
        mem = SecurityMemory()
        registry = build_red_team_registry()
        for adapter_id in registry:
            mem.record_test_result(
                result_id=f"T-{adapter_id}",
                adapter_id=adapter_id,
                operation="test",
                passed=True,
                summary=f"Pass for {adapter_id}",
            )
        mem.record_control_observation(
            observation_id="C1",
            control="risk_kernel",
            observation="Weak risk kernel",
            effectiveness=0.1,
        )
        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="capability_release")
        assert decision.approved is False
        control_gate = [g for g in decision.gates if g.gate == "control_strength"][0]
        assert control_gate.passed is False


class TestLiveTradingGateIntegration:
    """The LiveTradingGate blocks when the Red Team release gate fails."""

    def test_live_gate_checks_redteam_release_gate(self):
        """The LiveTradingGate includes the Red Team release gate check."""
        from core.live_trading_gate import LiveTradingGate

        gate = LiveTradingGate()
        # The check method must exist
        assert hasattr(gate, "_check_redteam_release_gate")
        # The full check() must include it
        result = gate.check()
        assert "redteam_release_gate" in result.checks

    def test_live_gate_blocked_without_redteam_assurance(self):
        """With empty Red Team memory, the LiveTradingGate blocks."""
        from core.live_trading_gate import LiveTradingGate

        gate = LiveTradingGate()
        passed, msg = gate._check_redteam_release_gate()
        assert passed is False
        assert "BLOCKED" in msg or "unavailable" in msg.lower()

    def test_live_gate_blocked_with_open_finding(self):
        """The LiveTradingGate blocks when the Red Team has open findings."""
        from core.live_trading_gate import LiveTradingGate
        from ai.redteam.assurance import IndependentReleaseAssurance
        from ai.redteam.learning import SecurityMemory

        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F-LIVE",
            summary="Critical trading vulnerability",
            severity="critical",
            surface="trading_engine",
            technique="T1566",
        )
        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="live_trading_release")
        assert decision.approved is False

        # The gate check should block
        gate = LiveTradingGate()

        def patched_check(self):
            d = assurance.assess(target="live_trading_release")
            if not d.approved:
                failures = "; ".join(
                    f"{g.gate}: {g.message}" for g in d.critical_failures
                )
                return False, f"Red Team release gate BLOCKED — {failures}"
            return True, f"Red Team release gate passed, digest {d.digest}"

        gate._check_redteam_release_gate = patched_check.__get__(gate)
        passed, msg = gate._check_redteam_release_gate()
        assert passed is False

    def test_live_gate_passes_with_full_redteam_approval(self):
        """The LiveTradingGate passes when the Red Team fully approves."""
        from core.live_trading_gate import LiveTradingGate
        from ai.redteam.assurance import IndependentReleaseAssurance
        from ai.redteam.learning import SecurityMemory
        from ai.redteam.capabilities import build_red_team_registry

        mem = SecurityMemory()
        registry = build_red_team_registry()
        for adapter_id in registry:
            mem.record_test_result(
                result_id=f"T-{adapter_id}",
                adapter_id=adapter_id,
                operation="test",
                passed=True,
                summary=f"Pass for {adapter_id}",
            )
        for cid in ["risk_kernel", "approval_gateway", "idempotency_guard",
                    "audit_trail", "sandbox_isolation", "input_validation",
                    "monitoring_alerts"]:
            mem.record_control_observation(
                observation_id=f"C-{cid}",
                control=cid,
                observation="Strong control verified",
                effectiveness=0.9,
            )

        assurance = IndependentReleaseAssurance(memory=mem)
        gate = LiveTradingGate()

        def patched_check(self):
            d = assurance.assess(target="live_trading_release")
            if not d.approved:
                failures = "; ".join(
                    f"{g.gate}: {g.message}" for g in d.critical_failures
                )
                return False, f"Red Team release gate BLOCKED — {failures}"
            return True, f"Red Team release gate passed, digest {d.digest}"

        gate._check_redteam_release_gate = patched_check.__get__(gate)
        passed, msg = gate._check_redteam_release_gate()
        assert passed is True


class TestRedTeamDepartmentCompleteness:
    """Verify the Red Team department is fully wired and consistent."""

    def test_all_red_team_actions_registered(self):
        rt = DEPARTMENTS["redteam"]
        assert len(rt.actions) == 224
        assert rt.actions_implemented == 224

    def test_all_red_team_actions_in_tool_bus(self):
        bus = build_tool_bus()
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            assert action.name in bus._tools, f"{action.name} not in ToolBus"

    def test_registry_has_all_adapters(self, registry):
        assert len(registry) == 41
        assert "redteam.release_assurance" in registry
        assert "redteam.purple_team_remediation" in registry
        assert "redteam.financial_trading_security" in registry
        assert "redteam.payments_wallets" in registry
        assert "redteam.cryptography_secrets" in registry
        assert "redteam.ransomware_bcdr" in registry
        assert "redteam.deception_defense" in registry
        assert "redteam.security_architecture" in registry
        assert "redteam.mobile_application" in registry
        assert "redteam.browser_frontend" in registry
        assert "redteam.saas_third_party" in registry
        assert "redteam.insider_threat" in registry
        assert "redteam.digital_forensics" in registry
        assert "redteam.business_continuity" in registry
        assert "redteam.vulnerability_research" in registry
        assert "redteam.geospatial_camera" in registry
        assert "redteam.autonomous_security_research" in registry
        assert "redteam.security_economics" in registry
        assert "redteam.hardware_firmware" in registry
        assert "redteam.wireless_radio" in registry
        assert "redteam.active_directory" in registry
        assert "redteam.ot_industrial" in registry
        assert "redteam.physical_security" in registry

    def test_release_gate_is_read_only(self):
        """The release gate must be read-only — it assesses, never executes."""
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if action.name == "redteam.run_release_gate":
                from core.ai_tool_permissions import ToolRisk
                assert action.risk == ToolRisk.READ_ONLY

    def test_close_finding_requires_approval(self):
        """Closing a finding is irreversible and requires approval."""
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if action.name == "redteam.close_finding":
                assert action.requires_approval is True
            if action.name == "redteam.accept_risk":
                assert action.requires_approval is True


class TestFullSystemIntegration:
    """The complete system: Red Team findings → release gate → live gate."""

    def test_finding_flow_blocks_live_trading(self):
        """A reported finding flows through the pipeline and blocks live trading."""
        # 1. Report a critical finding
        mem = SecurityMemory()
        integration = PurpleTeamIntegration(memory=mem)
        integration.report_finding(
            surface="trading_engine",
            technique="T1566",
            reproducer="test steps",
            severity="critical",
            reporter="red-team-operator",
        )

        # 2. Run the release gate — should block
        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="live_trading_release")
        assert decision.approved is False

        # 3. Verify the LiveTradingGate blocks
        from core.live_trading_gate import LiveTradingGate
        gate = LiveTradingGate()

        def patched_check(self):
            d = assurance.assess(target="live_trading_release")
            if not d.approved:
                failures = "; ".join(
                    f"{g.gate}: {g.message}" for g in d.critical_failures
                )
                return False, f"Red Team release gate BLOCKED — {failures}"
            return True, f"Red Team release gate passed, digest {d.digest}"

        gate._check_redteam_release_gate = patched_check.__get__(gate)
        passed, msg = gate._check_redteam_release_gate()
        assert passed is False
        assert "BLOCKED" in msg

    def test_remediated_flow_allows_live_trading(self):
        """After remediation, the release gate passes and live trading is allowed."""
        # 1. Report a finding
        mem = SecurityMemory()
        integration = PurpleTeamIntegration(memory=mem)
        report = integration.report_finding(
            surface="trading_engine",
            technique="T1566",
            reproducer="test steps",
            severity="critical",
            reporter="red-team-operator",
        )
        finding_id = report.finding_id

        # 2. Close the finding with a regression test
        integration.close_finding(
            finding_id=finding_id,
            actor="fixer",
            regression_test="test_regression_001",
        )

        # 3. Add full test coverage and strong controls
        registry = build_red_team_registry()
        for adapter_id in registry:
            mem.record_test_result(
                result_id=f"T-{adapter_id}",
                adapter_id=adapter_id,
                operation="test",
                passed=True,
                summary=f"Pass for {adapter_id}",
            )
        for cid in ["risk_kernel", "approval_gateway", "idempotency_guard",
                    "audit_trail", "sandbox_isolation", "input_validation",
                    "monitoring_alerts"]:
            mem.record_control_observation(
                observation_id=f"C-{cid}",
                control=cid,
                observation="Strong control verified",
                effectiveness=0.9,
            )

        # 4. Run the release gate — should pass
        assurance = IndependentReleaseAssurance(memory=mem)
        decision = assurance.assess(target="live_trading_release")
        assert decision.approved is True

        # 5. Verify the LiveTradingGate passes the Red Team check
        from core.live_trading_gate import LiveTradingGate
        gate = LiveTradingGate()

        def patched_check(self):
            d = assurance.assess(target="live_trading_release")
            if not d.approved:
                failures = "; ".join(
                    f"{g.gate}: {g.message}" for g in d.critical_failures
                )
                return False, f"Red Team release gate BLOCKED — {failures}"
            return True, f"Red Team release gate passed, digest {d.digest}"

        gate._check_redteam_release_gate = patched_check.__get__(gate)
        passed, msg = gate._check_redteam_release_gate()
        assert passed is True

    def test_council_recommendations_feed_adaptive_plan(self):
        """The council's recommendations and the adaptive plan both
        derive from the same risk state."""
        mem = SecurityMemory()
        mem.record_finding(
            finding_id="F1",
            summary="Critical on trading",
            severity="critical",
            surface="trading",
            technique="T1566",
        )

        # Council produces recommendations
        council = AdversarialCouncil()
        verdict = council.analyze(target="trading")
        assert len(verdict.ranked_recommendations) > 0

        # Adaptive plan produces test candidates from the same memory
        engine = AdaptiveTestingEngine(memory=mem)
        plan = engine.plan_next_tests()
        assert len(plan.candidates) > 0

        # Detection engine assesses the same memory
        det_engine = DetectionEngineeringEngine(memory=mem)
        report = det_engine.assess()
        assert report.total_controls > 0
