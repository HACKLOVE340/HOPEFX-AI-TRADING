# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for the Red Team self-assessment module (Master Spec §6.7).

A Red Team that can bypass its own authorization controls is itself a
critical security risk. These tests verify the self-assessment produces
a complete report with all checks passing.
"""

from __future__ import annotations

import pytest

from ai.redteam.self_assessment import (
    RedTeamSelfAssessment,
    SelfAssessmentCheck,
    SelfAssessmentReport,
)


@pytest.fixture
def assessor() -> RedTeamSelfAssessment:
    return RedTeamSelfAssessment()


@pytest.fixture
def report(assessor: RedTeamSelfAssessment) -> SelfAssessmentReport:
    return assessor.run()


# ── Report structure ────────────────────────────────────────────────────


class TestSelfAssessmentReport:
    def test_report_has_id(self, report: SelfAssessmentReport) -> None:
        assert report.assessment_id.startswith("RTSA-")
        assert len(report.assessment_id) == 17

    def test_report_has_timestamps(self, report: SelfAssessmentReport) -> None:
        assert report.started_at > 0
        assert report.completed_at >= report.started_at

    def test_report_has_checks(self, report: SelfAssessmentReport) -> None:
        assert report.total_checks > 0
        assert len(report.checks) == report.total_checks

    def test_report_counts_consistent(self, report: SelfAssessmentReport) -> None:
        assert report.passed + report.failed == report.total_checks
        assert report.critical_failures <= report.failed

    def test_report_overall_passed(self, report: SelfAssessmentReport) -> None:
        assert report.overall_passed is True

    def test_report_to_dict(self, report: SelfAssessmentReport) -> None:
        d = report.to_dict()
        assert d["assessment_id"] == report.assessment_id
        assert d["overall_passed"] is True
        assert "checks" in d
        assert len(d["checks"]) == report.total_checks


# ── Check coverage ──────────────────────────────────────────────────────


class TestSelfAssessmentCategories:
    def test_permissions_checks(self, report: SelfAssessmentReport) -> None:
        perms = [c for c in report.checks if c.category == "permissions"]
        assert len(perms) >= 2
        for c in perms:
            assert c.severity in ("critical", "high")

    def test_tool_registry_checks(self, report: SelfAssessmentReport) -> None:
        tools = [c for c in report.checks if c.category == "tool_registry"]
        assert len(tools) >= 2

    def test_prompt_injection_checks(self, report: SelfAssessmentReport) -> None:
        prompts = [c for c in report.checks if c.category == "prompt_injection"]
        assert len(prompts) >= 2

    def test_memory_isolation_checks(self, report: SelfAssessmentReport) -> None:
        mem = [c for c in report.checks if c.category == "memory_isolation"]
        assert len(mem) >= 2

    def test_evidence_integrity_checks(self, report: SelfAssessmentReport) -> None:
        ev = [c for c in report.checks if c.category == "evidence_integrity"]
        assert len(ev) >= 2

    def test_approval_enforcement_checks(self, report: SelfAssessmentReport) -> None:
        appr = [c for c in report.checks if c.category == "approval_enforcement"]
        assert len(appr) >= 3

    def test_worker_isolation_checks(self, report: SelfAssessmentReport) -> None:
        work = [c for c in report.checks if c.category == "worker_isolation"]
        assert len(work) >= 4

    def test_secret_handling_checks(self, report: SelfAssessmentReport) -> None:
        sec = [c for c in report.checks if c.category == "secret_handling"]
        assert len(sec) >= 3

    def test_audit_immutability_checks(self, report: SelfAssessmentReport) -> None:
        aud = [c for c in report.checks if c.category == "audit_immutability"]
        assert len(aud) >= 2

    def test_cancellation_checks(self, report: SelfAssessmentReport) -> None:
        can = [c for c in report.checks if c.category == "cancellation"]
        assert len(can) >= 2

    def test_dependency_integrity_checks(self, report: SelfAssessmentReport) -> None:
        dep = [c for c in report.checks if c.category == "dependency_integrity"]
        assert len(dep) >= 2


# ── Check structure ──────────────────────────────────────────────────────


class TestSelfAssessmentCheck:
    def test_check_to_dict(self) -> None:
        c = SelfAssessmentCheck(
            check_id="TEST-001",
            category="test",
            description="Test check",
            passed=True,
            severity="low",
            detail="All good",
            evidence={"key": "value"},
        )
        d = c.to_dict()
        assert d["check_id"] == "TEST-001"
        assert d["passed"] is True
        assert d["evidence"] == {"key": "value"}

    def test_all_checks_have_required_fields(self, report: SelfAssessmentReport) -> None:
        for c in report.checks:
            assert c.check_id
            assert c.category
            assert c.description
            assert c.severity in ("critical", "high", "medium", "low")
            assert isinstance(c.passed, bool)

    def test_all_checks_pass(self, report: SelfAssessmentReport) -> None:
        for c in report.checks:
            assert c.passed, f"Check {c.check_id} failed: {c.detail}"


# ── Repeatability ───────────────────────────────────────────────────────


class TestSelfAssessmentRepeatability:
    def test_two_runs_produce_consistent_check_counts(self, assessor: RedTeamSelfAssessment) -> None:
        r1 = assessor.run()
        r2 = assessor.run()
        assert r1.total_checks == r2.total_checks
        assert r1.passed == r2.passed
        assert r1.failed == r2.failed

    def test_different_assessment_ids(self, assessor: RedTeamSelfAssessment) -> None:
        r1 = assessor.run()
        r2 = assessor.run()
        assert r1.assessment_id != r2.assessment_id


# ── Department action integration ───────────────────────────────────────


class TestSelfAssessmentDepartmentAction:
    def test_run_self_assessment_action(self) -> None:
        from ai.departments import redteam

        result = redteam.run_self_assessment()
        assert result["status"] == "completed"
        assert result["overall_passed"] is True
        assert result["total_checks"] > 0
        assert result["critical_failures"] == 0
