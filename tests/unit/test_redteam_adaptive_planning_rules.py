# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Planning rules of ``ai.redteam.adaptive.AdaptiveTestingEngine``.

The engine only RECOMMENDS tests. These tests pin how a recommendation is
derived from security memory: which findings count, when a finding is treated
as already covered, how candidates are ranked and de-duplicated, and what the
helper lookups return for unknown input.
"""

from __future__ import annotations

import pytest

from ai.redteam.adaptive import AdaptiveTestingEngine, AdaptiveTestPlan, TestCandidate
from ai.redteam.learning import SecurityMemory, SecurityMemoryEntry

pytestmark = pytest.mark.unit

NOW = 1_700_000_000.0


def _finding(mem: SecurityMemory, fid: str, surface: str, severity: str = "high") -> None:
    mem.record_finding(finding_id=fid, summary=f"finding {fid}", severity=severity, surface=surface, technique="T1")


def _plan(mem: SecurityMemory, **kw) -> AdaptiveTestPlan:
    return AdaptiveTestingEngine(memory=mem).plan_next_tests(now=NOW, **kw)


class TestPlanBasics:
    def test_plan_id_and_creation_time_come_from_the_supplied_clock(self):
        plan = _plan(SecurityMemory())
        assert plan.plan_id == f"PLAN-{int(NOW)}"
        assert plan.created_at == NOW
        assert plan.candidates == []

    def test_default_engine_owns_its_own_memory(self):
        engine = AdaptiveTestingEngine()
        assert isinstance(engine.memory, SecurityMemory)
        assert engine.memory.all_entries() == []

    def test_rationale_reports_the_counts_it_was_built_from(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "api")
        mem.record_test_result(result_id="R1", adapter_id="a.api", operation="op", passed=True, summary="ok")
        mem.record_control_observation(observation_id="C1", control="mfa", observation="weak", effectiveness=0.2)
        mem.record_control_observation(observation_id="C2", control="waf", observation="strong", effectiveness=0.9)
        plan = _plan(mem)
        assert plan.rationale == "Plan generated from 1 open findings, 1 test results, and 2 control observations."

    def test_to_dict_rounds_priority_and_keeps_fields(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "api")
        d = _plan(mem).to_dict()
        assert d["total_candidates"] == len(d["candidates"]) >= 1
        first = d["candidates"][0]
        assert first["finding_id"] == "F1"
        assert first["priority_score"] == round(first["priority_score"], 4)
        assert set(first) == {
            "test_id",
            "capability",
            "rationale",
            "finding_id",
            "priority_score",
            "severity",
            "target",
            "confidence",
            "covered_by",
        }


class TestFindingCandidates:
    def test_closed_findings_produce_no_candidates(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "api")
        mem.update_finding_status(finding_id="F1", status="closed", regression_test="tests/test_x.py")
        plan = _plan(mem)
        assert plan.candidates == []
        assert "0 open findings" in plan.rationale

    def test_fixing_findings_are_still_planned(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "api")
        mem.update_finding_status(finding_id="F1", status="fixing")
        plan = _plan(mem)
        assert [c.finding_id for c in plan.candidates] == ["F1"]

    def test_candidate_is_tied_to_its_finding_surface_and_capability(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "trading", severity="critical")
        (cand,) = _plan(mem).candidates
        assert isinstance(cand, TestCandidate)
        assert cand.capability == "test_order_authorization"
        assert cand.finding_id == "F1"
        assert cand.target == "trading"
        assert cand.severity == "critical"
        assert cand.test_id == f"TEST-F1-{int(NOW)}"
        assert cand.confidence == min(1.0, cand.priority_score + 0.2)
        assert "F1" in cand.rationale and "test_order_authorization" in cand.rationale

    def test_finding_candidate_beats_gap_candidate_for_the_same_capability(self):
        # Both the finding and the coverage gap resolve to the same capability;
        # only one test per capability is recommended and it must be the
        # finding-based one.
        mem = SecurityMemory()
        _finding(mem, "F1", "trading")
        cands = _plan(mem).candidates
        assert len(cands) == 1
        assert cands[0].finding_id == "F1"

    def test_higher_severity_ranks_first_among_finding_candidates(self):
        mem = SecurityMemory()
        _finding(mem, "LOW", "data", severity="low")
        _finding(mem, "CRIT", "trading", severity="critical")
        cands = _plan(mem).candidates
        assert [c.finding_id for c in cands] == ["CRIT", "LOW"]
        assert cands[0].priority_score > cands[1].priority_score

    def test_max_candidates_truncates_after_ranking(self):
        mem = SecurityMemory()
        _finding(mem, "LOW", "data", severity="low")
        _finding(mem, "CRIT", "trading", severity="critical")
        (only,) = _plan(mem, max_candidates=1).candidates
        assert only.finding_id == "CRIT"


class TestCoverage:
    # Regression: coverage and surface detection read detail['summary'], but
    # SecurityMemory.record_test_result stores the summary on entry.summary, never in
    # entry.detail, so a passing test that names a finding never marked it covered.
    def test_a_passing_test_that_names_the_finding_covers_it(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "api")
        mem.record_test_result(
            result_id="R1", adapter_id="redteam.api", operation="op", passed=True, summary="regression for F1 passes"
        )
        # Covered finding is dropped, and the passing "api" surface suppresses the gap candidate too.
        assert _plan(mem).candidates == []

    def test_a_passing_test_on_the_surface_suppresses_only_the_gap_candidate(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "api")
        mem.record_test_result(
            result_id="R1", adapter_id="redteam.api", operation="op", passed=True, summary="unrelated pass"
        )
        cands = _plan(mem).candidates
        # The finding itself is not named by the test, so it is still recommended.
        assert [c.finding_id for c in cands] == ["F1"]

    def test_a_failing_test_naming_the_finding_does_not_cover_it(self):
        mem = SecurityMemory()
        _finding(mem, "F1", "api")
        mem.record_test_result(
            result_id="R1", adapter_id="redteam.api", operation="op", passed=False, summary="F1 still reproduces"
        )
        ids = [c.finding_id for c in _plan(mem).candidates]
        assert "F1" in ids

    def test_find_covering_test_returns_the_entry_id_or_none(self):
        # Entries shaped the way SecurityMemory.record_test_result writes them:
        # the summary on entry.summary, never in entry.detail.
        passing = SecurityMemoryEntry(
            entry_id="R-pass",
            kind="test_result",
            summary="checks F9 closed",
            detail={"passed": True},
        )
        failing = SecurityMemoryEntry(
            entry_id="R-fail",
            kind="test_result",
            summary="checks F8 closed",
            detail={"passed": False},
        )
        engine = AdaptiveTestingEngine()
        results = [passing, failing]
        assert engine._find_covering_test("F9", results) == "R-pass"
        assert engine._find_covering_test("F8", results) is None
        assert engine._find_covering_test("F-none", results) is None


class TestRetestCandidates:
    def test_failed_test_is_recommended_again_with_fixed_weights(self):
        mem = SecurityMemory()
        mem.record_test_result(
            result_id="R1", adapter_id="redteam.data", operation="op", passed=False, summary="leak found"
        )
        (cand,) = _plan(mem).candidates
        assert cand.test_id == f"TEST-RETEST-R1-{int(NOW)}"
        assert cand.finding_id is None
        assert cand.priority_score == 0.6
        assert cand.confidence == 0.8
        assert cand.target == "data"
        assert "Retest" in cand.rationale

    def test_failed_test_with_no_adapter_or_surface_is_not_retested(self):
        mem = SecurityMemory()
        # No adapter id and a summary with no known capability word: no surface.
        mem.record_test_result(result_id="R1", adapter_id="", operation="op", passed=False, summary="something odd")
        # A single-segment adapter id has no surface either.
        mem.record_test_result(result_id="R2", adapter_id="flat", operation="op", passed=False, summary="")
        assert _plan(mem).candidates == []

    def test_empty_adapter_with_capability_word_in_summary_still_yields_no_retest(self):
        # The surface can be read from the summary, but a capability cannot be
        # derived from an empty adapter id, so there is nothing to recommend.
        mem = SecurityMemory()
        mem.record_test_result(
            result_id="R1", adapter_id="", operation="op", passed=False, summary="scan_open_ports timed out"
        )
        assert _plan(mem).candidates == []


class TestHelpers:
    @pytest.mark.parametrize(
        ("surface", "capability"),
        [
            ("trading", "test_order_authorization"),
            ("TRADING_ENGINE", "test_ledger_integrity"),
            ("api", "test_api_security"),
            ("kubernetes_cluster", "check_kubernetes_config"),
            ("my_container_runtime", "check_container_security"),
            ("supply_chain", "check_dependencies"),
        ],
    )
    def test_surface_to_capability_exact_and_partial_matches(self, surface, capability):
        assert AdaptiveTestingEngine()._find_capability_for_surface(surface) == capability

    def test_unknown_surface_falls_back_to_the_first_catalogue_capability(self):
        engine = AdaptiveTestingEngine()
        first = next(iter(engine._CAPABILITY_MAP))
        assert engine._find_capability_for_surface("zzz-unknown") == first

    def test_surface_from_adapter_prefers_the_adapter_id_then_the_summary(self):
        engine = AdaptiveTestingEngine()
        assert engine._surface_from_adapter("redteam.llm_input", "ignored") == "llm_input"
        assert engine._surface_from_adapter("flat", "ran scan_open_ports today") == "scan_open_ports"
        assert engine._surface_from_adapter("flat", "no capability here") is None
        assert engine._surface_from_adapter("", "") is None

    def test_capability_from_adapter_is_none_without_an_adapter(self):
        engine = AdaptiveTestingEngine()
        assert engine._capability_from_adapter("") is None
        assert engine._capability_from_adapter("redteam.anything") == "test_api_security"
