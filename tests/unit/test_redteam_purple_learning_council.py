# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for Phase 6: Purple Team + Learning + Council.

Covers:
- SecurityMemory: record/recall findings, test results, lessons, control
  observations; persistence
- VulnerabilityPrioritizer: scoring, ranking, priority tiers
- InstitutionalLearner: pattern derivation, recommendations
- PurpleTeamIntegration: report, verify, close, accept_risk, retest
- PurpleTeamAdapter: all 9 capabilities through the adapter
- AdversarialCouncil: 9-agent analysis, verdict, recommendations
- Department wiring: all 12 purple team + council actions through ToolBus
"""

from __future__ import annotations

import time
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
from ai.redteam.learning import (
    SecurityMemory,
    VulnerabilityPrioritizer,
    InstitutionalLearner,
)
from ai.redteam.purple import (
    PurpleTeamIntegration,
)
from ai.redteam.council import (
    AdversarialCouncil,
    CouncilVerdict,
)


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
    return build_tool_bus()


@pytest.fixture
def registry():
    return build_red_team_registry()


# ── SecurityMemory ─────────────────────────────────────────────────────────


class TestSecurityMemory:
    def test_record_and_recall_finding(self):
        mem = SecurityMemory()
        entry = mem.record_finding(
            finding_id="F1",
            summary="Test finding",
            severity="high",
            surface="api",
            technique="T1566",
        )
        assert entry.kind == "finding"
        assert entry.severity if hasattr(entry, "severity") else entry.detail["severity"] == "high"
        findings = mem.recall(kind="finding")
        assert len(findings) == 1

    def test_record_and_recall_test_result(self):
        mem = SecurityMemory()
        entry = mem.record_test_result(
            result_id="T1",
            adapter_id="redteam.purple_team_remediation",
            operation="close_finding",
            passed=True,
            summary="Test passed",
        )
        assert entry.kind == "test_result"
        results = mem.recall(kind="test_result")
        assert len(results) == 1

    def test_record_and_recall_lesson(self):
        mem = SecurityMemory()
        entry = mem.record_lesson(
            lesson_id="L1",
            lesson="Always verify idempotency",
            context={"context": "duplicate order test"},
        )
        assert entry.kind == "lesson"
        lessons = mem.recall(kind="lesson")
        assert len(lessons) == 1

    def test_record_and_recall_control_observation(self):
        mem = SecurityMemory()
        entry = mem.record_control_observation(
            observation_id="C1",
            control="risk_kernel",
            observation="Risk kernel blocks all routes",
            effectiveness=0.9,
        )
        assert entry.kind == "control_observation"
        obs = mem.recall(kind="control_observation")
        assert len(obs) == 1

    def test_recall_by_tag(self):
        mem = SecurityMemory()
        mem.record_finding(finding_id="F1", summary="test", severity="high", surface="api", technique="T1566")
        mem.record_finding(finding_id="F2", summary="test2", severity="medium", surface="api", technique="T1078")
        # Tag recall
        high_findings = mem.recall(tag="high")
        assert len(high_findings) == 1

    def test_recall_by_adapter(self):
        mem = SecurityMemory()
        mem.record_test_result(result_id="T1", adapter_id="adapter_a", operation="op1", passed=True, summary="test")
        mem.record_test_result(result_id="T2", adapter_id="adapter_b", operation="op2", passed=False, summary="test2")
        a_results = mem.recall(adapter_id="adapter_a")
        assert len(a_results) == 1

    def test_summary(self):
        mem = SecurityMemory()
        mem.record_finding(finding_id="F1", summary="test", severity="high", surface="api", technique="T1566")
        mem.record_test_result(result_id="T1", adapter_id="a", operation="op", passed=True, summary="test")
        summary = mem.summary()
        assert summary["total_entries"] == 2
        assert "finding" in summary["by_kind"]
        assert "test_result" in summary["by_kind"]

    def test_persistent_memory(self, tmp_path):
        root = tmp_path / "memory"
        mem1 = SecurityMemory(root=root)
        mem1.record_finding(finding_id="F1", summary="test", severity="high", surface="api", technique="T1566")

        mem2 = SecurityMemory(root=root)
        assert len(mem2.recall(kind="finding")) == 1


# ── VulnerabilityPrioritizer ────────────────────────────────────────────────


class TestVulnerabilityPrioritizer:
    def test_score_critical_finding(self):
        p = VulnerabilityPrioritizer()
        findings = [
            {
                "finding_id": "F1",
                "severity": "critical",
                "surface": "trading_engine",
                "asset": "trading_engine",
                "status": "open",
                "created_at": time.time(),
                "exploitability": 0.9,
            }
        ]
        asset_crit = {"trading_engine": 1.0}
        scores = p.prioritize(findings, asset_criticality=asset_crit)
        assert len(scores) == 1
        assert scores[0].priority_rank == "P0"
        assert scores[0].total_score >= 0.7

    def test_score_low_finding(self):
        p = VulnerabilityPrioritizer()
        findings = [
            {
                "finding_id": "F1",
                "severity": "low",
                "surface": "docs",
                "asset": "docs",
                "status": "open",
                "created_at": time.time(),
                "exploitability": 0.3,
            }
        ]
        scores = p.prioritize(findings)
        assert scores[0].priority_rank == "P3"

    def test_skip_closed_findings(self):
        p = VulnerabilityPrioritizer()
        findings = [
            {
                "finding_id": "F1",
                "severity": "critical",
                "status": "closed",
                "created_at": time.time(),
            }
        ]
        scores = p.prioritize(findings)
        assert len(scores) == 0

    def test_staleness_increases_score(self):
        p = VulnerabilityPrioritizer()
        now = time.time()
        fresh = [
            {
                "finding_id": "F1",
                "severity": "high",
                "status": "open",
                "created_at": now,
                "exploitability": 0.7,
            }
        ]
        stale = [
            {
                "finding_id": "F2",
                "severity": "high",
                "status": "open",
                "created_at": now - 60 * 86400,  # 60 days ago
                "exploitability": 0.7,
            }
        ]
        fresh_score = p.prioritize(fresh, now=now)[0].total_score
        stale_score = p.prioritize(stale, now=now)[0].total_score
        assert stale_score > fresh_score

    def test_ranking_order(self):
        p = VulnerabilityPrioritizer()
        findings = [
            {
                "finding_id": "F1",
                "severity": "low",
                "status": "open",
                "created_at": time.time(),
                "exploitability": 0.3,
                "asset": "docs",
            },
            {
                "finding_id": "F2",
                "severity": "critical",
                "status": "open",
                "created_at": time.time(),
                "exploitability": 0.9,
                "asset": "trading_engine",
            },
            {
                "finding_id": "F3",
                "severity": "medium",
                "status": "open",
                "created_at": time.time(),
                "exploitability": 0.5,
                "asset": "api",
            },
        ]
        asset_crit = {"trading_engine": 1.0, "api": 0.8, "docs": 0.3}
        scores = p.prioritize(findings, asset_criticality=asset_crit)
        assert scores[0].finding_id == "F2"  # highest severity + critical asset first
        assert scores[0].priority_rank == "P0"


# ── InstitutionalLearner ────────────────────────────────────────────────────


class TestInstitutionalLearner:
    def test_learn_with_findings(self):
        mem = SecurityMemory()
        mem.record_finding(finding_id="F1", summary="test", severity="high", surface="api", technique="T1566")
        mem.record_finding(finding_id="F2", summary="test2", severity="medium", surface="broker", technique="T1078")
        mem.record_test_result(result_id="T1", adapter_id="a", operation="op1", passed=False, summary="fail")
        mem.record_control_observation(
            observation_id="C1", control="risk_kernel", observation="strong", effectiveness=0.9
        )

        learner = InstitutionalLearner()
        insights = learner.learn(mem)
        assert "technique_counts" in insights
        assert "control_strength" in insights
        assert "gap_areas" in insights
        assert "recommendations" in insights
        assert insights["test_failures"] == 1

    def test_learn_empty_memory(self):
        mem = SecurityMemory()
        learner = InstitutionalLearner()
        insights = learner.learn(mem)
        assert insights["test_result_total"] == 0
        assert insights["recommendations"] == []


# ── PurpleTeamIntegration ────────────────────────────────────────────────────


class TestPurpleTeamIntegration:
    def test_report_finding(self):
        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="trading_api",
            technique="T1566",
            reproducer="test reproducer steps",
            severity="high",
            reporter="tester",
        )
        assert report.finding_id.startswith("FINDING-")
        assert report.status == "open"

    def test_verify_remediation_open_finding(self):
        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        verification = integration.verify_remediation(
            finding_id=report.finding_id,
            actor="fixer",
            regression_test="test_regression_001",
        )
        assert verification.verified is False
        assert verification.retest_required is True
        assert verification.regression_test == "test_regression_001"

    def test_close_finding_with_regression_test(self):
        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        finding = integration.close_finding(
            finding_id=report.finding_id,
            actor="fixer",
            regression_test="test_regression_001",
        )
        assert finding.status == "closed"
        assert finding.regression_test == "test_regression_001"

    def test_close_finding_without_regression_test_fails(self):
        from ai.redteam.campaign import CampaignError

        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        with pytest.raises(CampaignError):
            integration.close_finding(
                finding_id=report.finding_id,
                actor="fixer",
                regression_test="",
            )

    def test_reporter_cannot_close_own_finding(self):
        from ai.redteam.campaign import CampaignError

        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        with pytest.raises(CampaignError):
            integration.close_finding(
                finding_id=report.finding_id,
                actor="tester",  # same as reporter
                regression_test="test_regression_001",
            )

    def test_accept_risk(self):
        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        finding = integration.accept_risk(
            finding_id=report.finding_id,
            actor="manager",
            rationale="Low risk, accepted by management",
        )
        assert finding.status == "accepted_risk"

    def test_accept_risk_without_rationale_fails(self):
        from ai.redteam.campaign import CampaignError

        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        with pytest.raises(CampaignError):
            integration.accept_risk(
                finding_id=report.finding_id,
                actor="manager",
                rationale="",
            )

    def test_retest_regression_closed_finding(self):
        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        integration.close_finding(
            finding_id=report.finding_id,
            actor="fixer",
            regression_test="test_regression_001",
        )
        verification = integration.retest_regression(finding_id=report.finding_id)
        assert verification.verified is True
        assert verification.retest_passed is True

    def test_retest_regression_open_finding(self):
        integration = PurpleTeamIntegration()
        report = integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="medium", reporter="tester"
        )
        verification = integration.retest_regression(finding_id=report.finding_id)
        assert verification.verified is False

    def test_open_findings_by_severity(self):
        integration = PurpleTeamIntegration()
        for i in range(3):
            integration.report_finding(
                surface="api", technique=f"T{i}", reproducer="test", severity="high", reporter="tester"
            )
        by_severity = integration.open_findings_by_severity()
        assert by_severity["high"] == 3
        assert by_severity["critical"] == 0

    def test_campaign_summary(self):
        integration = PurpleTeamIntegration()
        integration.report_finding(
            surface="api", technique="T1078", reproducer="test", severity="high", reporter="tester"
        )
        summary = integration.campaign_summary()
        assert summary["total_findings"] == 1
        assert "memory_summary" in summary


# ── PurpleTeamAdapter (all 9 capabilities) ─────────────────────────────────


class TestPurpleTeamAdapter:
    def test_report_finding(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        result = adapter.execute(
            "report_finding",
            {
                "surface": "trading_api",
                "technique": "T1566",
                "reproducer": "test steps",
                "severity": "high",
                "reporter": "tester",
            },
        )
        assert result.success is True
        assert "finding_id" in result.output

    def test_verify_remediation(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        # Report a finding first
        adapter.execute(
            "report_finding",
            {
                "surface": "api",
                "technique": "T1078",
                "reproducer": "test",
                "severity": "medium",
                "reporter": "tester",
            },
        )
        # Get the finding_id from the integration
        finding_id = adapter._integration.campaign._findings and list(adapter._integration.campaign._findings.keys())[0]
        result = adapter.execute("verify_remediation", {"finding_id": finding_id, "actor": "fixer"})
        assert result.success is True
        assert result.output["retest_required"] is True

    def test_retest_regression(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        adapter.execute(
            "report_finding",
            {
                "surface": "api",
                "technique": "T1078",
                "reproducer": "test",
                "severity": "medium",
                "reporter": "tester",
            },
        )
        finding_id = list(adapter._integration.campaign._findings.keys())[0]
        adapter.execute("close_finding", {"finding_id": finding_id, "actor": "fixer", "regression_test": "test_001"})
        result = adapter.execute("retest_regression", {"finding_id": finding_id})
        assert result.success is True
        assert result.output["retest_passed"] is True

    def test_close_finding(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        report = adapter.execute(
            "report_finding",
            {
                "surface": "api",
                "technique": "T1078",
                "reproducer": "test",
                "severity": "medium",
                "reporter": "tester",
            },
        )
        finding_id = report.output["finding_id"]
        result = adapter.execute(
            "close_finding", {"finding_id": finding_id, "actor": "fixer", "regression_test": "test_001"}
        )
        assert result.success is True
        assert result.output["status"] == "closed"

    def test_accept_risk(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        report = adapter.execute(
            "report_finding",
            {
                "surface": "api",
                "technique": "T1078",
                "reproducer": "test",
                "severity": "medium",
                "reporter": "tester",
            },
        )
        finding_id = report.output["finding_id"]
        result = adapter.execute("accept_risk", {"finding_id": finding_id, "actor": "manager", "rationale": "Low risk"})
        assert result.success is True
        assert result.output["status"] == "accepted_risk"

    def test_verify_detection_coverage(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        result = adapter.execute("verify_detection_coverage", {"technique": "T1566"})
        assert result.success is True
        assert "technique" in result.output

    def test_campaign_summary(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        result = adapter.execute("campaign_summary", {})
        assert result.success is True
        assert "open_by_severity" in result.output

    def test_open_findings(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        adapter.execute(
            "report_finding",
            {
                "surface": "api",
                "technique": "T1078",
                "reproducer": "test",
                "severity": "high",
                "reporter": "tester",
            },
        )
        result = adapter.execute("open_findings", {})
        assert result.success is True
        assert result.output["total_open"] >= 1

    def test_prioritize_findings(self, registry):
        adapter = registry["redteam.purple_team_remediation"]
        adapter.execute(
            "report_finding",
            {
                "surface": "trading_engine",
                "technique": "T1566",
                "reproducer": "test",
                "severity": "critical",
                "reporter": "tester",
            },
        )
        result = adapter.execute("prioritize_findings", {})
        assert result.success is True
        assert result.output["total_scored"] >= 1


# ── AdversarialCouncil ───────────────────────────────────────────────────────


class TestAdversarialCouncil:
    def test_council_size(self):
        council = AdversarialCouncil()
        status = council.council_status()
        assert status["council_size"] == 9
        assert len(status["members"]) == 9

    def test_council_status(self):
        council = AdversarialCouncil()
        status = council.council_status()
        assert "Red Team Director" in status["members"]
        assert "Blue Team Observer" in status["members"]
        assert "Independent Evidence Auditor" in status["members"]

    def test_analyze_returns_verdict(self):
        council = AdversarialCouncil()
        verdict = council.analyze(target="test-target")
        assert isinstance(verdict, CouncilVerdict)
        assert verdict.target == "test-target"
        assert len(verdict.members) == 9
        assert len(verdict.ranked_recommendations) > 0
        assert verdict.evidence_digest != ""

    def test_analyze_all_members_present(self):
        council = AdversarialCouncil()
        verdict = council.analyze(target="test-target")
        names = {m.name for m in verdict.members}
        expected = {
            "Red Team Director",
            "Threat Intelligence Analyst",
            "Attack Path Analyst",
            "AI Security Researcher",
            "Infrastructure Specialist",
            "Application Specialist",
            "Financial Security Analyst",
            "Blue Team Observer",
            "Independent Evidence Auditor",
        }
        assert names == expected

    def test_ranked_recommendations_sorted(self):
        council = AdversarialCouncil()
        verdict = council.analyze(target="test-target")
        confs = [r["confidence"] for r in verdict.ranked_recommendations]
        assert confs == sorted(confs, reverse=True)

    def test_blue_team_challenge_present(self):
        council = AdversarialCouncil()
        verdict = council.analyze(target="test-target")
        blue_team = [m for m in verdict.members if m.name == "Blue Team Observer"][0]
        assert blue_team.challenge != ""

    def test_evidence_auditor_challenge_present(self):
        council = AdversarialCouncil()
        verdict = council.analyze(target="test-target")
        auditor = [m for m in verdict.members if m.name == "Independent Evidence Auditor"][0]
        assert auditor.challenge != ""

    def test_verdict_to_dict(self):
        council = AdversarialCouncil()
        verdict = council.analyze(target="test-target")
        d = verdict.to_dict()
        assert "target" in d
        assert "members" in d
        assert "ranked_recommendations" in d

    def test_analyze_with_graph(self):
        from ai.redteam.intelligence import AttackPathGraph, GraphNode, GraphEdge

        council = AdversarialCouncil()
        graph = AttackPathGraph()
        for nid, kind in [("api", "api"), ("oms", "asset"), ("ledger", "database")]:
            graph.add_node(GraphNode(id=nid, kind=kind, name=nid))
        graph.add_edge(
            GraphEdge(source="api", target="oms", relation="routes_to", confidence=1.0, evidence_status="confirmed")
        )
        graph.add_edge(
            GraphEdge(source="oms", target="ledger", relation="records_to", confidence=0.9, evidence_status="confirmed")
        )

        verdict = council.analyze(target="ledger", graph=graph)
        assert verdict.target == "ledger"
        assert len(verdict.ranked_recommendations) > 0


# ── Department wiring ───────────────────────────────────────────────────────


class TestPurpleTeamDepartmentWiring:
    def test_all_actions_registered(self):
        rt = DEPARTMENTS["redteam"]
        pt_actions = [
            a
            for a in rt.actions
            if any(
                x in a.name
                for x in [
                    "report_finding",
                    "verify_remediation",
                    "retest_regression",
                    "close_finding",
                    "accept_risk",
                    "verify_detection",
                    "campaign_summary",
                    "open_findings",
                    "prioritize_findings",
                    "council_analyze",
                    "council_status",
                    "learn_from_history",
                ]
            )
        ]
        assert len(pt_actions) == 12

    def test_all_actions_have_handlers(self):
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if any(
                x in action.name
                for x in [
                    "report_finding",
                    "verify_remediation",
                    "retest_regression",
                    "close_finding",
                    "accept_risk",
                    "verify_detection",
                    "campaign_summary",
                    "open_findings",
                    "prioritize_findings",
                    "council_analyze",
                    "council_status",
                    "learn_from_history",
                ]
            ):
                assert action.handler is not None

    def test_all_in_tool_bus(self):
        bus = build_tool_bus()
        names = [
            "redteam.report_finding",
            "redteam.verify_remediation",
            "redteam.retest_regression",
            "redteam.close_finding",
            "redteam.accept_risk",
            "redteam.verify_detection_coverage",
            "redteam.campaign_summary",
            "redteam.open_findings",
            "redteam.prioritize_findings",
            "redteam.council_analyze",
            "redteam.council_status",
            "redteam.learn_from_history",
        ]
        for name in names:
            assert name in bus._tools

    def test_close_finding_requires_approval(self):
        rt = DEPARTMENTS["redteam"]
        for action in rt.actions:
            if action.name == "redteam.close_finding":
                assert action.requires_approval is True
            if action.name == "redteam.accept_risk":
                assert action.requires_approval is True


class TestPurpleTeamThroughBus:
    def test_report_finding_through_bus(self, bus):
        result = _invoke(
            bus, "redteam.report_finding", surface="api", technique="T1078", reproducer="test", severity="high"
        )
        assert result["status"] == "executed"
        assert result["output"]["finding_id"].startswith("FINDING-")

    def test_council_analyze_through_bus(self, bus):
        _invoke(bus, "redteam.build_attack_graph")
        result = _invoke(bus, "redteam.council_analyze", target="asset:oms")
        assert result["status"] == "analyzed"
        assert result["council_size"] == 9

    def test_council_status_through_bus(self, bus):
        result = _invoke(bus, "redteam.council_status")
        assert result["status"] == "ok"
        assert result["council_size"] == 9

    def test_learn_from_history_through_bus(self, bus):
        result = _invoke(bus, "redteam.learn_from_history")
        assert result["status"] == "learned"

    def test_campaign_summary_through_bus(self, bus):
        result = _invoke(bus, "redteam.campaign_summary")
        assert result["status"] == "executed"
        assert result["output"]["open_by_severity"] is not None

    def test_open_findings_through_bus(self, bus):
        result = _invoke(bus, "redteam.open_findings")
        assert result["status"] == "executed"
        assert result["output"]["total_open"] >= 0

    def test_prioritize_findings_through_bus(self, bus):
        result = _invoke(bus, "redteam.prioritize_findings")
        assert result["status"] == "executed"


# ── Exports ──────────────────────────────────────────────────────────────────


class TestPhase6Exports:
    def test_learning_exports(self):
        from ai.redteam import (
            SecurityMemoryEntry,
            SecurityMemory,
            PriorityScore,
            VulnerabilityPrioritizer,
            InstitutionalLearner,
        )

        assert all(
            cls is not None
            for cls in [
                SecurityMemoryEntry,
                SecurityMemory,
                PriorityScore,
                VulnerabilityPrioritizer,
                InstitutionalLearner,
            ]
        )

    def test_council_exports(self):
        from ai.redteam import CouncilMember, CouncilVerdict, AdversarialCouncil

        assert CouncilMember is not None
        assert CouncilVerdict is not None
        assert AdversarialCouncil is not None

    def test_purple_exports(self):
        from ai.redteam import FindingReport, RemediationVerification, PurpleTeamIntegration

        assert FindingReport is not None
        assert RemediationVerification is not None
        assert PurpleTeamIntegration is not None
