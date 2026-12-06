# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Cycle mechanics of ``ai.redteam.executor.AdaptiveTestingExecutor``.

The executor must never act outside the sandbox it is given, must record every
outcome (pass and fail) back into security memory, must count a candidate it
could not route as SKIPPED rather than passed, and must stop its loop when
there is nothing left to run. A fake sandbox and registry stand in for the real
adapters, so nothing here touches a network or a target.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from ai.redteam.adaptive import AdaptiveTestPlan, TestCandidate
from ai.redteam.executor import AdaptiveTestingExecutor, CycleReport, TestExecutionRecord
from ai.redteam.learning import SecurityMemory
from ai.redteam.sandbox import SandboxResult

pytestmark = pytest.mark.unit


class FakeSandbox:
    """Records each run and answers from a script keyed by operation name."""

    def __init__(self, outcomes: dict[str, Any] | None = None):
        self.outcomes = outcomes or {}
        self.calls: list[dict[str, Any]] = []

    def run(self, *, adapter, operation, params):
        self.calls.append({"adapter": adapter, "operation": operation, "params": params})
        outcome = self.outcomes.get(operation, "executed")
        if isinstance(outcome, Exception):
            raise outcome
        return SandboxResult(
            adapter_id="fake",
            operation=operation,
            status=outcome,
            output={"op": operation},
            evidence_digest=f"digest-{operation}",
        )


def _adapter(*capabilities: str) -> Any:
    return SimpleNamespace(spec=SimpleNamespace(capabilities=list(capabilities)))


def _memory_with_api_finding() -> SecurityMemory:
    mem = SecurityMemory()
    mem.record_finding(finding_id="F1", summary="api issue", severity="high", surface="api", technique="T1")
    return mem


def _candidate(capability: str = "test_api_security", finding_id: str | None = "F1") -> TestCandidate:
    return TestCandidate(
        test_id=f"TEST-{capability}",
        capability=capability,
        rationale="because",
        finding_id=finding_id,
        priority_score=0.5,
        severity="high",
        target="api",
        confidence=0.7,
    )


class TestCycleReport:
    def test_ratio_is_zero_when_nothing_ran_and_ignores_skipped(self):
        plan = AdaptiveTestPlan(plan_id="P")
        assert CycleReport(cycle_id="c", plan=plan).passed_ratio == 0.0
        report = CycleReport(cycle_id="c", plan=plan, passed_count=1, failed_count=3, skipped_count=9)
        assert report.passed_ratio == 0.25

    def test_to_dict_serialises_counts_and_executions(self):
        plan = AdaptiveTestPlan(plan_id="P", candidates=[_candidate()])
        report = CycleReport(
            cycle_id="c",
            plan=plan,
            executions=[
                TestExecutionRecord(
                    test_id="t",
                    capability="cap",
                    finding_id=None,
                    passed=False,
                    output={},
                    evidence_id=None,
                    error="boom",
                    duration_ms=1.2345,
                )
            ],
            passed_count=0,
            failed_count=1,
            started_at=10.0,
            finished_at=10.5,
        )
        d = report.to_dict()
        assert d["duration_ms"] == 500.0
        assert d["total_candidates"] == 1
        assert d["failed_count"] == 1
        assert d["passed_ratio"] == 0.0
        assert d["executions"] == [
            {
                "test_id": "t",
                "capability": "cap",
                "finding_id": None,
                "passed": False,
                "error": "boom",
                "duration_ms": 1.23,
            }
        ]


class TestRunCycle:
    def test_properties_expose_the_injected_memory_and_sandbox(self):
        mem, box = SecurityMemory(), FakeSandbox()
        ex = AdaptiveTestingExecutor(memory=mem, sandbox=box, registry={})
        assert ex.memory is mem
        assert ex.sandbox is box

    def test_empty_memory_yields_an_empty_finished_cycle_and_runs_nothing(self):
        box = FakeSandbox()
        ex = AdaptiveTestingExecutor(memory=SecurityMemory(), sandbox=box, registry={})
        report = ex.run_cycle()
        assert report.plan.candidates == []
        assert report.executions == []
        assert box.calls == []
        assert report.finished_at >= report.started_at > 0

    def test_a_passing_execution_runs_in_the_sandbox_and_is_recorded(self):
        mem = _memory_with_api_finding()
        box = FakeSandbox()
        adapter = _adapter("test_api_security")
        ex = AdaptiveTestingExecutor(memory=mem, sandbox=box, registry={"redteam.api": adapter})

        report = ex.run_cycle()

        assert (report.passed_count, report.failed_count, report.skipped_count) == (1, 0, 0)
        (call,) = box.calls
        assert call["adapter"] is adapter
        assert call["operation"] == "test_api_security"
        assert call["params"] == {"target": "api"}
        (rec,) = report.executions
        assert rec.passed is True
        assert rec.evidence_id == "digest-test_api_security"
        assert rec.output == {"op": "test_api_security"}
        assert rec.error is None
        # The outcome is fed back into memory as a test result, with no lesson for a pass.
        results = mem.recall(kind="test_result")
        assert len(results) == 1
        assert results[0].detail["passed"] is True
        assert results[0].detail["operation"] == "test_api_security"
        assert results[0].summary == "Executed test_api_security on api — passed"
        assert mem.recall(kind="lesson") == []

    def test_a_sandbox_refusal_counts_as_failed_and_records_a_lesson(self):
        mem = _memory_with_api_finding()
        box = FakeSandbox({"test_api_security": "refused"})
        ex = AdaptiveTestingExecutor(memory=mem, sandbox=box, registry={"redteam.api": _adapter("test_api_security")})

        report = ex.run_cycle()

        assert (report.passed_count, report.failed_count) == (0, 1)
        assert report.executions[0].passed is False
        (lesson,) = mem.recall(kind="lesson")
        assert lesson.detail["finding_id"] == "F1"
        assert lesson.detail["capability"] == "test_api_security"
        assert "test failed" in lesson.summary

    def test_a_raising_sandbox_is_contained_and_reported_not_propagated(self):
        mem = _memory_with_api_finding()
        box = FakeSandbox({"test_api_security": RuntimeError("sandbox crashed")})
        ex = AdaptiveTestingExecutor(memory=mem, sandbox=box, registry={"redteam.api": _adapter("test_api_security")})

        report = ex.run_cycle()

        (rec,) = report.executions
        assert rec.passed is False
        assert rec.error == "sandbox crashed"
        assert rec.evidence_id is None
        assert report.failed_count == 1
        (result,) = mem.recall(kind="test_result")
        assert result.detail["passed"] is False
        assert "(error: sandbox crashed)" in result.summary
        (lesson,) = mem.recall(kind="lesson")
        assert "sandbox crashed" in lesson.summary

    def test_a_candidate_with_no_adapter_is_skipped_not_passed(self):
        mem = _memory_with_api_finding()
        box = FakeSandbox()
        ex = AdaptiveTestingExecutor(memory=mem, sandbox=box, registry={})

        report = ex.run_cycle()

        assert report.skipped_count == 1
        assert (report.passed_count, report.failed_count) == (0, 0)
        assert report.executions == []
        assert box.calls == []
        assert mem.recall(kind="test_result") == []

    def test_adapter_id_restricts_routing_to_that_registry_entry(self):
        mem = _memory_with_api_finding()
        box = FakeSandbox()
        chosen = _adapter()  # advertises no capability at all
        ex = AdaptiveTestingExecutor(
            memory=mem,
            sandbox=box,
            registry={"redteam.api": _adapter("test_api_security"), "redteam.other": chosen},
        )
        report = ex.run_cycle(adapter_id="redteam.other")
        assert box.calls[0]["adapter"] is chosen
        assert report.passed_count == 1

        # An unknown adapter id routes nowhere.
        report = ex.run_cycle(adapter_id="redteam.missing")
        assert report.skipped_count >= 1

    def test_registry_is_built_lazily_once_when_not_injected(self, monkeypatch):
        built: list[int] = []
        registry = {"redteam.api": _adapter("test_api_security")}

        def fake_build():
            built.append(1)
            return registry

        monkeypatch.setattr("ai.redteam.capabilities.build_red_team_registry", fake_build)
        ex = AdaptiveTestingExecutor(memory=_memory_with_api_finding(), sandbox=FakeSandbox())
        assert ex._get_registry() is registry
        assert ex._get_registry() is registry
        assert built == [1]


class TestAdapterLookup:
    def test_capability_match_wins_then_adapter_id_substring_then_none(self):
        ex = AdaptiveTestingExecutor(memory=SecurityMemory(), sandbox=FakeSandbox(), registry={})
        by_capability = _adapter("test_api_security")
        by_name = _adapter("something_else")
        registry = {"x.y": by_capability, "x.test_ledger_integrity": by_name}

        assert ex._find_adapter_for_capability("test_api_security", registry, None) is by_capability
        assert ex._find_adapter_for_capability("test_ledger_integrity", registry, None) is by_name
        assert ex._find_adapter_for_capability("test_unknown", registry, None) is None


class TestRunCycleWithPlan:
    def test_external_plan_object_is_wrapped_and_executed(self):
        mem = SecurityMemory()
        box = FakeSandbox()
        ex = AdaptiveTestingExecutor(memory=mem, sandbox=box, registry={"a": _adapter("test_api_security")})
        external = SimpleNamespace(plan_id="COUNCIL-1", rationale="from council", candidates=[_candidate()])

        report = ex.run_cycle_with_plan(plan=external)

        assert isinstance(report.plan, AdaptiveTestPlan)
        assert report.plan.plan_id == "COUNCIL-1"
        assert report.plan.rationale == "from council"
        assert report.passed_count == 1
        assert len(mem.recall(kind="test_result")) == 1

    def test_adaptive_plan_is_used_as_is_and_max_candidates_limits_execution(self):
        box = FakeSandbox()
        ex = AdaptiveTestingExecutor(
            memory=SecurityMemory(),
            sandbox=box,
            registry={"a": _adapter("test_api_security", "test_jailbreak")},
        )
        plan = AdaptiveTestPlan(
            plan_id="P1",
            candidates=[_candidate("test_api_security"), _candidate("test_jailbreak")],
        )

        report = ex.run_cycle_with_plan(plan=plan, max_candidates=1)

        assert report.plan is plan
        assert [c["operation"] for c in box.calls] == ["test_api_security"]

    def test_plan_without_candidates_returns_an_empty_report(self):
        box = FakeSandbox()
        ex = AdaptiveTestingExecutor(memory=SecurityMemory(), sandbox=box, registry={})
        report = ex.run_cycle_with_plan(plan=AdaptiveTestPlan(plan_id="EMPTY"))
        assert report.executions == []
        assert box.calls == []
        assert report.finished_at >= report.started_at > 0

    def test_external_plan_defaults_when_it_has_no_id_or_rationale(self):
        ex = AdaptiveTestingExecutor(memory=SecurityMemory(), sandbox=FakeSandbox(), registry={})
        report = ex.run_cycle_with_plan(plan=SimpleNamespace(candidates=[]))
        assert report.plan.plan_id.startswith("EXTERNAL-")
        assert report.plan.rationale == "Externally-built plan"

    def test_failures_skips_and_lessons_are_handled_like_run_cycle(self):
        mem = SecurityMemory()
        box = FakeSandbox({"test_api_security": "error"})
        ex = AdaptiveTestingExecutor(memory=mem, sandbox=box, registry={"a": _adapter("test_api_security")})
        plan = AdaptiveTestPlan(
            plan_id="P1",
            candidates=[_candidate("test_api_security"), _candidate("test_unrouteable")],
        )

        report = ex.run_cycle_with_plan(plan=plan)

        assert (report.passed_count, report.failed_count, report.skipped_count) == (0, 1, 1)
        assert len(mem.recall(kind="lesson")) == 1


class TestRunLoop:
    def test_loop_stops_immediately_when_there_is_nothing_to_test(self):
        ex = AdaptiveTestingExecutor(memory=SecurityMemory(), sandbox=FakeSandbox(), registry={})
        reports = ex.run_loop(max_cycles=5)
        assert len(reports) == 1
        assert reports[0].plan.candidates == []

    def test_loop_stops_when_every_candidate_is_skipped(self):
        ex = AdaptiveTestingExecutor(memory=_memory_with_api_finding(), sandbox=FakeSandbox(), registry={})
        reports = ex.run_loop(max_cycles=5)
        assert len(reports) == 1
        assert reports[0].skipped_count == 1

    def test_loop_is_bounded_by_max_cycles(self):
        # A passing test on this finding does not close it, so every cycle still has work.
        ex = AdaptiveTestingExecutor(
            memory=_memory_with_api_finding(),
            sandbox=FakeSandbox(),
            registry={"a": _adapter("test_api_security")},
        )
        reports = ex.run_loop(max_cycles=2)
        assert len(reports) == 2
        assert all(r.passed_count >= 1 for r in reports)
