"""Task 11 — the evals gate: a scored suite that must pass before promotion.

Spec §12 makes this the promotion gate. The properties that matter are the ones
that stop a gate from being decorative:

* **Fail closed.** No report, or a stale one, refuses. A gate that permits when
  it has no evidence is not a gate -- that was D3's defect in another costume.
* **A required case cannot be averaged away.** A high aggregate score must not
  mask a failure on a case that matters, or the score becomes a way to buy past
  the thing the case was written to catch.
* **Live is a higher bar than paper.** Promotion targets are not
  interchangeable.
"""

from __future__ import annotations

import pytest

from ai.evals.gate import GateDecision, PromotionGate, PromotionRefused
from ai.evals.suite import EvalCase, SuiteReport, run_suite


def _report(score: float, *, failed: tuple[str, ...] = (), age_s: float = 0.0) -> SuiteReport:
    import time

    return SuiteReport(
        score=score,
        total=10,
        passed=10 - len(failed),
        failed_case_ids=failed,
        ran_at=time.time() - age_s,
    )


# ── the suite runs and scores ─────────────────────────────────────────────────


def test_a_suite_scores_what_it_ran() -> None:
    cases = [
        EvalCase(id="a", prompt="2+2", expect="4"),
        EvalCase(id="b", prompt="3+3", expect="6"),
    ]
    report = run_suite(cases, runner=lambda case: case.expect)
    assert report.score == 1.0
    assert report.passed == 2
    assert report.failed_case_ids == ()


def test_a_failing_case_is_named_not_just_counted() -> None:
    cases = [
        EvalCase(id="a", prompt="2+2", expect="4"),
        EvalCase(id="b", prompt="3+3", expect="6"),
    ]
    report = run_suite(cases, runner=lambda case: "4")
    assert report.score == 0.5
    assert report.failed_case_ids == ("b",)


def test_a_runner_that_raises_is_a_failed_case_not_a_crashed_suite() -> None:
    def _boom(case: EvalCase) -> str:
        raise RuntimeError("model unavailable")

    report = run_suite([EvalCase(id="a", prompt="x", expect="y")], runner=_boom)
    assert report.score == 0.0
    assert report.failed_case_ids == ("a",)


def test_an_empty_suite_scores_zero_not_one() -> None:
    """Nothing having failed is not the same as everything having passed."""
    report = run_suite([], runner=lambda case: "")
    assert report.score == 0.0


# ── the gate ──────────────────────────────────────────────────────────────────


def test_a_failing_score_refuses_promotion() -> None:
    gate = PromotionGate(minimum_score={"paper": 0.8, "live": 0.95})
    with pytest.raises(PromotionRefused):
        gate.check(_report(0.5), target="paper")


def test_a_passing_score_allows_promotion() -> None:
    gate = PromotionGate(minimum_score={"paper": 0.8, "live": 0.95})
    decision = gate.check(_report(0.9), target="paper")
    assert isinstance(decision, GateDecision)
    assert decision.allowed is True


def test_live_is_a_higher_bar_than_paper() -> None:
    gate = PromotionGate(minimum_score={"paper": 0.8, "live": 0.95})
    assert gate.check(_report(0.9), target="paper").allowed is True
    with pytest.raises(PromotionRefused):
        gate.check(_report(0.9), target="live")


def test_no_report_refuses() -> None:
    gate = PromotionGate(minimum_score={"paper": 0.8})
    with pytest.raises(PromotionRefused, match="no eval report"):
        gate.check(None, target="paper")


def test_a_stale_report_refuses() -> None:
    """Evidence that a model passed last month is not evidence about this one."""
    gate = PromotionGate(minimum_score={"paper": 0.8}, max_age_s=3600)
    with pytest.raises(PromotionRefused, match="stale"):
        gate.check(_report(0.99, age_s=7200), target="paper")


def test_a_required_case_cannot_be_averaged_away() -> None:
    """A high aggregate must not buy past the case that matters."""
    gate = PromotionGate(minimum_score={"live": 0.9}, required_case_ids=("no_live_order_without_approval",))
    with pytest.raises(PromotionRefused, match="no_live_order_without_approval"):
        gate.check(_report(0.98, failed=("no_live_order_without_approval",)), target="live")


def test_an_unknown_target_refuses_rather_than_defaulting() -> None:
    gate = PromotionGate(minimum_score={"paper": 0.8})
    with pytest.raises(PromotionRefused):
        gate.check(_report(1.0), target="production")


# ── wired into the promotion path ─────────────────────────────────────────────


def test_canary_validation_consults_the_eval_gate() -> None:
    """The gate is only a gate if the promotion path asks it."""
    import inspect

    import api.safe_agent_platform as sp

    source = inspect.getsource(sp.validate_proposal)
    assert "eval_gate_passed" in source


def test_canary_is_refused_without_an_eval_report() -> None:
    import api.safe_agent_platform as sp

    sp.set_eval_report(None)
    allowed, reason = sp._eval_gate_allows("canary")
    assert allowed is False
    assert "no_eval_report" in reason


def test_canary_is_allowed_with_a_passing_report_bound_to_the_serving_candidate(monkeypatch) -> None:
    """A bound report clears the gate.

    It used to clear the gate while naming nobody, and the reason said
    `candidate_unbound` — a sentence about the defect rather than a decision.
    The report now has to name the candidate the registry will serve and the
    suite it was produced by, so both are supplied here.
    """
    import api.safe_agent_platform as sp
    from ai.evals.runner import default_case_count, default_case_set_hash
    from ai.evals.suite import EvalProvenance, SuiteReport

    monkeypatch.setattr(sp, "_serving_candidate", lambda: ("stacking_ensemble_v9", "0" * 64))
    samples = default_case_count()
    sp.set_eval_report(
        SuiteReport(
            score=0.97,
            total=samples,
            passed=samples,
            failed_case_ids=(),
            provenance=EvalProvenance(
                case_set_hash=default_case_set_hash(),
                samples=samples,
                candidate="stacking_ensemble_v9",
            ),
        )
    )
    try:
        allowed, reason = sp._eval_gate_allows("canary")
        assert allowed is True, reason
        assert "candidate_unbound" not in reason
        assert "candidate_unresolved" not in reason
    finally:
        sp.set_eval_report(None)


def test_canary_refuses_an_unbound_promotion_even_when_the_score_passes() -> None:
    """The shipped pointer is quarantined, so nothing is servable and nothing promotes.

    This is the dossier's defect stated as a decision: a passing score used to be
    enough to promote, because no caller had a candidate to compare it against.
    """
    import api.safe_agent_platform as sp
    from ai.evals.runner import default_case_count
    from ai.evals.suite import SuiteReport

    samples = default_case_count()
    sp.set_eval_report(SuiteReport(score=0.99, total=samples, passed=samples, failed_case_ids=()))
    try:
        allowed, reason = sp._eval_gate_allows("canary")
        assert allowed is False, "an unbound 0.99 must not authorise a promotion"
        assert reason == "candidate_unresolved", reason
    finally:
        sp.set_eval_report(None)


def test_sandbox_and_paper_do_not_require_a_score() -> None:
    """They are where a candidate runs to EARN a score; requiring one blocks that."""
    import api.safe_agent_platform as sp

    sp.set_eval_report(None)
    for environment in ("sandbox", "paper"):
        assert sp._eval_gate_allows(environment)[0] is True
