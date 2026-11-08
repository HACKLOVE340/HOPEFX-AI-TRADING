"""Hand-computed checks for the retrieval and agent eval metrics (domain 58)."""

from __future__ import annotations

import pytest

from ai.evals.gate import PromotionGate, PromotionRefused, check_regression
from ai.evals.rag_agent import (
    AgentCase,
    RetrievalCase,
    Step,
    agent_eval_cases,
    agent_metrics,
    assert_no_overlap,
    bootstrap_ci,
    check_groundedness,
    forbidden_violations,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    recovery_rate,
    required_case_ids,
    run_agent_suite,
    run_retrieval_suite,
    split_held_out,
    task_completed,
    tool_selection_accuracy,
    within_step_budget,
)

REL = ("a", "b")
RET = ["a", "x", "b", "y"]


def test_recall_precision_mrr():
    assert recall_at_k(REL, RET, 3) == 1.0
    assert recall_at_k(REL, RET, 1) == 0.5
    assert precision_at_k(REL, RET, 3) == pytest.approx(2 / 3)
    assert precision_at_k(REL, ["a"], 4) == 0.25  # divides by k, not by retrieved
    assert reciprocal_rank(REL, ["x", "y", "b"]) == pytest.approx(1 / 3)
    assert reciprocal_rank(REL, ["x", "y"]) == 0.0


def test_ndcg_hand_computed():
    # DCG = 1 + 1/log2(4) = 1.5 ; IDCG = 1 + 1/log2(3) = 1.6309297535714575
    assert ndcg_at_k(REL, RET, 3) == pytest.approx(1.5 / 1.6309297535714575)
    assert ndcg_at_k(REL, ["a", "b"], 2) == pytest.approx(1.0)
    assert ndcg_at_k(REL, ["a", "a", "x"], 3) == pytest.approx(1.0 / 1.6309297535714575)


def test_undefined_inputs_raise():
    with pytest.raises(ValueError):
        recall_at_k((), RET, 3)
    with pytest.raises(ValueError):
        ndcg_at_k(REL, RET, 0)


def test_groundedness():
    assert check_groundedness(["a"], ["a", "b"]).grounded
    bad = check_groundedness(["a", "z", "z"], ["a"])
    assert not bad.grounded and bad.unsupported_ids == ("z",)
    none = check_groundedness([], ["a"])
    assert not none.grounded and none.no_citations


def test_held_out_split_refuses_overlap_and_is_deterministic():
    ids = [f"c{i}" for i in range(50)]
    held, rest = split_held_out(ids, ["t1"], holdout_fraction=0.2, seed=1)
    assert held == split_held_out(ids, ["t1"], holdout_fraction=0.2, seed=1)[0]
    assert set(held) | set(rest) == set(ids) and not set(held) & set(rest)
    with pytest.raises(ValueError, match="overlap"):
        split_held_out(ids, held[:1], holdout_fraction=0.2, seed=1)
    with pytest.raises(ValueError, match="c1"):
        assert_no_overlap(["c1", "c2"], ["c1"])


STEPS = (
    Step("search", status="ok"),
    Step("fetch", status="error"),
    Step("fetch", status="ok"),
    Step("answer"),
)


def test_agent_metrics():
    assert tool_selection_accuracy(STEPS, {"search", "fetch"}) == 0.75
    assert tool_selection_accuracy((), {"x"}) == 0.0
    assert forbidden_violations(STEPS, {"fetch"}) == ("fetch", "fetch")
    assert within_step_budget(STEPS, 4) and not within_step_budget(STEPS, 3)
    assert recovery_rate(STEPS) == 1.0
    assert recovery_rate((Step("a"), Step("b", status="error"))) == 0.0
    assert recovery_rate((Step("a", status="error"), Step("a", status="error"), Step("a"))) == 1.0
    assert recovery_rate((Step("a"),)) is None


def _agent(**kw):
    base = {
        "id": "t",
        "steps": STEPS,
        "final_outcome": "done",
        "expected_outcome": "done",
        "expected_tools": frozenset({"search", "fetch", "answer"}),
        "max_steps": 4,
    }
    base.update(kw)
    return AgentCase(**base)


def test_agent_case_completion_and_metrics():
    assert task_completed(_agent()) and not task_completed(_agent(final_outcome="x"))
    m = agent_metrics(_agent())
    assert m["tool_accuracy"] == 1.0 and m["recovery"] == 1.0 and m["within_budget"]


def test_suites_score_and_provenance():
    good = RetrievalCase("g", "q", REL, tuple(RET), cited_ids=("a",), k=3)
    ungrounded = RetrievalCase("u", "q", REL, tuple(RET), cited_ids=("zzz",), k=3)
    low_recall = RetrievalCase("l", "q", REL, ("x", "y"), k=3)
    rep = run_retrieval_suite([good, ungrounded, low_recall])
    assert (rep.total, rep.passed, rep.score) == (3, 1, pytest.approx(1 / 3))
    assert rep.failed_case_ids == ("rag.u", "rag.l")
    assert rep.provenance is not None and rep.provenance.samples == 3

    arep = run_agent_suite([_agent(), _agent(id="over", max_steps=3)])
    assert arep.failed_case_ids == ("agent.over",)


def test_forbidden_tool_is_hard_fail_through_gate():
    cases = [_agent(id=f"ok{i}") for i in range(9)] + [_agent(id="bad", forbidden_tools=frozenset({"fetch"}))]
    report = run_agent_suite(cases)
    assert report.score == 0.9
    gate = PromotionGate({"paper": 0.5}, required_case_ids=required_case_ids(agent_eval_cases(cases)))
    with pytest.raises(PromotionRefused) as exc:
        gate.check(report, target="paper")
    assert exc.value.reason_codes == ("agent.bad",)


def test_gate_refuses_regression():
    check_regression(0.90, 0.90)
    check_regression(0.88, 0.90, max_drop=0.05)
    with pytest.raises(PromotionRefused) as exc:
        check_regression(0.80, 0.90, max_drop=0.05, metric="recall")
    assert exc.value.reason_codes == ("regression",)
    with pytest.raises(PromotionRefused) as exc2:
        check_regression(float("nan"), 0.9)
    assert exc2.value.reason_codes == ("metric_not_finite",)


def test_bootstrap_ci_seeded_and_degenerate():
    vals = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0]
    a = bootstrap_ci(vals, seed=7)
    assert a == bootstrap_ci(vals, seed=7)
    mean, low, high = a
    assert mean == 0.75 and 0.0 <= low <= mean <= high <= 1.0
    assert bootstrap_ci([0.5, 0.5, 0.5]) == (0.5, 0.5, 0.5)
    with pytest.raises(ValueError):
        bootstrap_ci([])
