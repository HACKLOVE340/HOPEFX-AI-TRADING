# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Adaptive testing execution loop — self-improving test cycle.

The :class:`AdaptiveTestingEngine` (in ``adaptive.py``) *recommends*
what to test next. This module *executes* those recommendations
through the Red Team sandbox and feeds the results back into security
memory, creating a closed loop:

    plan → execute → record → re-plan → re-execute → ...

Each cycle:

1. **Plans** the next tests from current risk state (via
   :class:`~ai.redteam.adaptive.AdaptiveTestingEngine`).
2. **Executes** each recommended capability through the
   :class:`~ai.redteam.sandbox.RedTeamSandbox` — isolated, bounded,
   with evidence collection.
3. **Records** the outcome (pass/fail, output, evidence) into
   security memory as a test result.
4. **Re-plans** based on the updated memory, so the next cycle
   accounts for what was just tested.

The loop is **bounded** — it stops after ``max_cycles`` or when no
more candidates remain. It never executes anything outside the
sandbox, and every execution produces evidence.

This is the engine that makes the Red Team self-improving: each
cycle learns from the previous one's results.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from ai.redteam.adaptive import AdaptiveTestingEngine, AdaptiveTestPlan, TestCandidate
from ai.redteam.learning import SecurityMemory
from ai.redteam.sandbox import RedTeamSandbox, SandboxResult

logger = logging.getLogger(__name__)


@dataclass
class TestExecutionRecord:
    """The result of executing a single test candidate."""

    test_id: str
    capability: str
    finding_id: str | None
    passed: bool
    output: dict[str, Any]
    evidence_id: str | None
    error: str | None = None
    duration_ms: float = 0.0


@dataclass
class CycleReport:
    """The result of one full execution cycle."""

    cycle_id: str
    plan: AdaptiveTestPlan
    executions: list[TestExecutionRecord] = field(default_factory=list)
    passed_count: int = 0
    failed_count: int = 0
    skipped_count: int = 0
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0

    @property
    def duration_ms(self) -> float:
        return (self.finished_at - self.started_at) * 1000

    @property
    def passed_ratio(self) -> float:
        executed = self.passed_count + self.failed_count
        if executed == 0:
            return 0.0
        return self.passed_count / executed

    def to_dict(self) -> dict[str, Any]:
        return {
            "cycle_id": self.cycle_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": round(self.duration_ms, 2),
            "passed_count": self.passed_count,
            "failed_count": self.failed_count,
            "skipped_count": self.skipped_count,
            "passed_ratio": round(self.passed_ratio, 4),
            "total_candidates": len(self.plan.candidates),
            "executions": [
                {
                    "test_id": e.test_id,
                    "capability": e.capability,
                    "finding_id": e.finding_id,
                    "passed": e.passed,
                    "error": e.error,
                    "duration_ms": round(e.duration_ms, 2),
                }
                for e in self.executions
            ],
        }


class AdaptiveTestingExecutor:
    """Executes adaptive test plans through the sandbox in a loop.

    The executor is the bridge between *recommendation* and
    *execution*: it takes an :class:`AdaptiveTestPlan`, runs each
    candidate through the :class:`RedTeamSandbox`, records the
    outcome, and feeds it back into security memory. The next plan
    generated from that memory will account for what was just tested.

    The loop is **bounded** by ``max_cycles`` and stops early when
    no candidates remain.
    """

    def __init__(
        self,
        *,
        memory: SecurityMemory | None = None,
        sandbox: RedTeamSandbox | None = None,
        registry: dict[str, Any] | None = None,
    ) -> None:
        self._memory = memory or SecurityMemory()
        self._sandbox = sandbox or RedTeamSandbox()
        self._registry = registry  # adapter registry, lazy-loaded

    @property
    def memory(self) -> SecurityMemory:
        return self._memory

    @property
    def sandbox(self) -> RedTeamSandbox:
        return self._sandbox

    def _get_registry(self) -> dict[str, Any]:
        if self._registry is None:
            from ai.redteam.capabilities import build_red_team_registry

            self._registry = build_red_team_registry()
        return self._registry

    def run_cycle(
        self,
        *,
        adapter_id: str | None = None,
        max_candidates: int = 5,
    ) -> CycleReport:
        """Run one full cycle: plan → execute → record.

        Parameters
        ----------
        adapter_id:
            If provided, only test candidates whose capability maps to
            this adapter are executed. Otherwise, all candidates are
            attempted (mapped to the best-matching adapter).
        max_candidates:
            Maximum number of tests to execute in this cycle.
        """
        cycle_id = f"CYCLE-{int(time.time())}-{uuid.uuid4().hex[:6]}"
        engine = AdaptiveTestingEngine(memory=self._memory)
        plan = engine.plan_next_tests(max_candidates=max_candidates)

        report = CycleReport(
            cycle_id=cycle_id,
            plan=plan,
            started_at=time.time(),
        )

        if not plan.candidates:
            report.finished_at = time.time()
            logger.info("Adaptive testing cycle %s: no candidates, nothing to execute", cycle_id)
            return report

        registry = self._get_registry()

        for candidate in plan.candidates:
            # Find the adapter for this candidate's capability
            target_adapter = self._find_adapter_for_capability(
                candidate.capability,
                registry,
                adapter_id,
            )
            if target_adapter is None:
                report.skipped_count += 1
                continue

            execution = self._execute_candidate(candidate, target_adapter)
            report.executions.append(execution)

            if execution.passed:
                report.passed_count += 1
            else:
                report.failed_count += 1

            # Record the result in security memory
            self._record_result(execution, candidate)

        report.finished_at = time.time()

        logger.info(
            "Adaptive testing cycle %s: %d passed, %d failed, %d skipped (%.1f%% pass rate)",
            cycle_id,
            report.passed_count,
            report.failed_count,
            report.skipped_count,
            report.passed_ratio * 100,
        )

        return report

    def run_cycle_with_plan(
        self,
        *,
        plan: Any,
        max_candidates: int = 5,
    ) -> CycleReport:
        """Execute a pre-built plan (e.g., from CouncilActionPipeline).

        Unlike :meth:`run_cycle` which generates its own plan from
        risk state, this method accepts an externally-built plan
        (such as a :class:`CouncilActionPlan` or
        :class:`AdaptiveTestPlan`) and executes its candidates
        through the sandbox.

        Parameters
        ----------
        plan:
            Any object with a ``candidates`` attribute (list of
            :class:`TestCandidate` or compatible objects).
        max_candidates:
            Maximum number of tests to execute in this cycle.
        """
        cycle_id = f"CYCLE-{int(time.time())}-{uuid.uuid4().hex[:6]}"

        # Extract candidates from the plan
        candidates = list(plan.candidates)[:max_candidates]

        report = CycleReport(
            cycle_id=cycle_id,
            plan=plan if isinstance(plan, AdaptiveTestPlan) else _plan_wrapper(plan),
            started_at=time.time(),
        )

        if not candidates:
            report.finished_at = time.time()
            logger.info("Adaptive testing cycle %s: plan has no candidates", cycle_id)
            return report

        registry = self._get_registry()

        for candidate in candidates:
            target_adapter = self._find_adapter_for_capability(
                candidate.capability,
                registry,
                None,
            )
            if target_adapter is None:
                report.skipped_count += 1
                continue

            execution = self._execute_candidate(candidate, target_adapter)
            report.executions.append(execution)

            if execution.passed:
                report.passed_count += 1
            else:
                report.failed_count += 1

            self._record_result(execution, candidate)

        report.finished_at = time.time()

        logger.info(
            "Adaptive testing cycle %s: %d passed, %d failed, %d skipped (%.1f%% pass rate)",
            cycle_id,
            report.passed_count,
            report.failed_count,
            report.skipped_count,
            report.passed_ratio * 100,
        )

        return report

    def run_loop(
        self,
        *,
        max_cycles: int = 3,
        adapter_id: str | None = None,
        max_candidates_per_cycle: int = 5,
    ) -> list[CycleReport]:
        """Run multiple cycles until no candidates remain or max_cycles.

        Each cycle's results feed back into memory, so subsequent
        plans account for what was just tested. The loop stops early
        if a cycle produces no candidates (all risks addressed).
        """
        reports: list[CycleReport] = []

        for cycle_num in range(1, max_cycles + 1):
            report = self.run_cycle(
                adapter_id=adapter_id,
                max_candidates=max_candidates_per_cycle,
            )
            reports.append(report)

            # Stop if no candidates were found (all risks addressed)
            if not report.plan.candidates:
                logger.info(
                    "Adaptive testing loop: cycle %d produced no candidates, stopping early",
                    cycle_num,
                )
                break

            # Stop if nothing was executed (all skipped)
            if report.passed_count == 0 and report.failed_count == 0:
                logger.info(
                    "Adaptive testing loop: cycle %d had no executions, stopping early",
                    cycle_num,
                )
                break

        logger.info(
            "Adaptive testing loop complete: %d cycle(s) run, %d total tests executed",
            len(reports),
            sum(r.passed_count + r.failed_count for r in reports),
        )

        return reports

    def _find_adapter_for_capability(
        self,
        capability: str,
        registry: dict[str, Any],
        adapter_id: str | None,
    ) -> Any | None:
        """Find the adapter that provides a given capability.

        Tries exact adapter_id match first, then falls back to
        capability name matching across all registered adapters.
        """
        if adapter_id:
            return registry.get(adapter_id)

        # Try to match by capability name
        for adapter in registry.values():
            if capability in adapter.spec.capabilities:
                return adapter

        # If no exact match, try the capability as an adapter ID suffix
        for adapter_id_key, adapter in registry.items():
            if capability in adapter_id_key:
                return adapter

        return None

    def _execute_candidate(
        self,
        candidate: TestCandidate,
        adapter: Any,
    ) -> TestExecutionRecord:
        """Execute a single test candidate through the sandbox."""
        start = time.time()
        try:
            # Execute through the sandbox with the candidate's target
            result: SandboxResult = self._sandbox.run(
                adapter=adapter,
                operation=candidate.capability,
                params={"target": candidate.target},
            )

            duration_ms = (time.time() - start) * 1000

            return TestExecutionRecord(
                test_id=candidate.test_id,
                capability=candidate.capability,
                finding_id=candidate.finding_id,
                passed=result.success,
                output=result.output if hasattr(result, "output") else {},
                evidence_id=result.evidence_digest if hasattr(result, "evidence_digest") else None,
                error=None,
                duration_ms=duration_ms,
            )
        except Exception as exc:
            duration_ms = (time.time() - start) * 1000
            logger.warning(
                "Adaptive testing: candidate %s failed with exception: %s",
                candidate.test_id,
                exc,
            )
            return TestExecutionRecord(
                test_id=candidate.test_id,
                capability=candidate.capability,
                finding_id=candidate.finding_id,
                passed=False,
                output={},
                evidence_id=None,
                error=str(exc),
                duration_ms=duration_ms,
            )

    def _record_result(
        self,
        execution: TestExecutionRecord,
        candidate: TestCandidate,
    ) -> None:
        """Record the execution outcome in security memory."""
        result_id = f"EXEC-{uuid.uuid4().hex[:12]}"
        summary = (
            f"Executed {execution.capability} on {candidate.target} — {'passed' if execution.passed else 'failed'}"
        )
        if execution.error:
            summary += f" (error: {execution.error})"

        self._memory.record_test_result(
            result_id=result_id,
            adapter_id="redteam.adaptive_executor",
            operation=execution.capability,
            passed=execution.passed,
            summary=summary,
            mission_id="",
        )

        # If the test relates to a finding, also record a lesson if it failed
        if execution.finding_id and not execution.passed:
            lesson_id = f"LESSON-{uuid.uuid4().hex[:12]}"
            self._memory.record_lesson(
                lesson_id=lesson_id,
                lesson=f"{execution.capability} failed on {candidate.target}: {execution.error or 'test failed'}",
                context={
                    "finding_id": execution.finding_id,
                    "capability": execution.capability,
                    "target": candidate.target,
                },
            )


def _plan_wrapper(plan: Any) -> AdaptiveTestPlan:
    """Wrap an external plan in an AdaptiveTestPlan for the CycleReport."""
    candidates = list(plan.candidates) if hasattr(plan, "candidates") else []
    return AdaptiveTestPlan(
        plan_id=getattr(plan, "plan_id", f"EXTERNAL-{int(time.time())}"),
        candidates=candidates,
        rationale=getattr(plan, "rationale", "Externally-built plan"),
    )


__all__ = [
    "TestExecutionRecord",
    "CycleReport",
    "AdaptiveTestingExecutor",
]
