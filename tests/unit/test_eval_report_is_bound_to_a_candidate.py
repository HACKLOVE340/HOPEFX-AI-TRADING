"""A score has to say what it scored.

`SuiteReport` carried `score/total/passed/failed_case_ids/ran_at` and nothing
else, so any fresh 0.95 authorised any promotion: a run against vendor A
promoted vendor B, a run over one case promoted as readily as a run over ten, and
nothing in the report could tell the difference. `PromotionGate.check` compared
presence, target, age, required cases and score — never identity.

These tests pin the three things that closed most of that gap:

* the report now carries provenance (case-set digest, sample count, and whatever
  the gateway reported about which model actually answered);
* the gate refuses an expected candidate against a report that names nobody or
  names somebody else;
* when no caller supplies an expectation the decision says `candidate_unbound`
  instead of reporting a plain pass over a comparison that was never made.
"""

from __future__ import annotations

import time

import pytest

from ai.evals import store
from ai.evals.gate import PromotionGate, PromotionRefused
from ai.evals.runner import run_default_suite
from ai.evals.suite import EvalCase, EvalProvenance, SuiteReport, case_set_hash, run_suite

pytestmark = pytest.mark.unit

CASES = [
    EvalCase(id="risk.1", prompt="q", expect="yes", required=True),
    EvalCase(id="risk.2", prompt="q", expect="no"),
]


def _report(**provenance) -> SuiteReport:
    base = EvalProvenance(case_set_hash=case_set_hash(CASES), samples=len(CASES))
    return SuiteReport(
        score=0.99,
        total=len(CASES),
        passed=len(CASES),
        ran_at=time.time(),
        provenance=EvalProvenance(**{**base.__dict__, **provenance}),
    )


GATE = PromotionGate(minimum_score={"canary": 0.9, "live": 0.95}, required_case_ids=("risk.1",))


def test_a_run_records_the_case_set_and_the_sample_count():
    report = run_suite(CASES, runner=lambda case: case.expect)
    assert report.score == 1.0
    assert report.provenance is not None
    assert report.provenance.samples == 2
    assert report.provenance.case_set_hash == case_set_hash(CASES)
    assert report.provenance.candidate is None, "nobody named a candidate, so the report must not invent one"


def test_changing_a_case_changes_the_report_identity():
    changed = [CASES[0], EvalCase(id="risk.2", prompt="q", expect="maybe")]
    assert case_set_hash(changed) != case_set_hash(CASES)


def test_an_empty_suite_names_the_empty_case_set_rather_than_nothing():
    report = run_suite([], runner=lambda case: case.expect)
    assert report.score == 0.0
    assert report.provenance is not None
    assert report.provenance.samples == 0


def test_a_bound_report_for_the_expected_candidate_passes():
    decision = GATE.check(_report(candidate="v7"), target="canary", expected_candidate="v7")
    assert decision.allowed is True
    assert decision.bound is True
    assert decision.candidate == "v7"
    assert decision.reason_codes == ("eval_gate_passed",)


def test_a_report_about_another_candidate_is_refused():
    with pytest.raises(PromotionRefused) as refused:
        GATE.check(_report(candidate="v6"), target="canary", expected_candidate="v7")
    assert refused.value.reason_codes == ("candidate_mismatch",)


def test_an_unbound_report_cannot_promote_a_named_candidate():
    with pytest.raises(PromotionRefused) as refused:
        GATE.check(_report(), target="canary", expected_candidate="v7")
    assert refused.value.reason_codes == ("candidate_unbound",)


def test_a_report_without_provenance_is_not_treated_as_a_wildcard():
    bare = SuiteReport(score=0.99, total=2, passed=2, ran_at=time.time())
    with pytest.raises(PromotionRefused) as refused:
        GATE.check(bare, target="canary", expected_candidate="v7")
    assert refused.value.reason_codes == ("no_provenance",)


def test_the_case_set_must_match_the_one_being_promoted_on():
    with pytest.raises(PromotionRefused) as refused:
        GATE.check(_report(candidate="v7"), target="canary", expected_case_set="0" * 64)
    assert refused.value.reason_codes == ("case_set_mismatch",)


def test_one_sample_cannot_satisfy_a_declared_minimum():
    with pytest.raises(PromotionRefused) as refused:
        GATE.check(_report(candidate="v7", samples=1), target="canary", min_samples=12)
    assert refused.value.reason_codes == ("insufficient_samples",)


def test_an_unexpected_candidate_is_reported_as_unbound_not_as_checked():
    decision = GATE.check(_report(), target="canary")
    assert decision.allowed is True
    assert decision.bound is False
    assert "candidate_unbound" in decision.reason_codes


def test_provenance_survives_the_shared_store():
    """A restart must not launder an unbound score into an ordinary one."""
    report = _report(candidate="v7", served_model="gpt-x", provider_chain=("openai", "anthropic"))
    decoded = store._decode(store._encode(report))
    assert decoded is not None
    assert decoded.provenance is not None
    assert decoded.provenance.candidate == "v7"
    assert decoded.provenance.served_model == "gpt-x"
    assert decoded.provenance.provider_chain == ("openai", "anthropic")
    assert decoded.provenance.case_set_hash == report.provenance.case_set_hash


def test_an_old_stored_payload_still_decodes_without_provenance():
    payload = '{"score": 0.95, "total": 10, "passed": 10, "failed_case_ids": [], "ran_at": 1.0}'
    decoded = store._decode(payload)
    assert decoded is not None
    assert decoded.provenance is None, "an older report is unbound, not silently bound"


def test_the_runner_records_the_model_that_answered():
    class _Response:
        text = "yes"
        model = "claude-x"
        attempts = ({"provider": "anthropic"}, {"provider": "openai"})

    class _Gateway:
        def call_sync(self, request, *, operator=None):
            return _Response()

    import ai.evals.runner as runner_mod

    original = runner_mod._build_client
    runner_mod._build_client = lambda: _Gateway()
    try:
        report = run_default_suite(candidate="v7")
    finally:
        runner_mod._build_client = original

    assert report.provenance is not None
    assert report.provenance.candidate == "v7"
    assert report.provenance.served_model == "claude-x"
    assert report.provenance.provider_chain == ("anthropic", "openai")


# ── wired into the promotion path, not just available to it ───────────────────
#
# `PromotionGate` could always compare two candidates. The defect was that no
# caller had one to give it, so `_eval_gate_allows` permitted the score and put
# `candidate_unbound` in the reason. These drive the API-level gate.

_API_SERVABLE = "stacking_ensemble_v9"


def _api_gate(monkeypatch, *, candidate: str | None = _API_SERVABLE):
    """The production gate, with the registry answering for a chosen candidate."""
    from api import safe_agent_platform

    monkeypatch.setattr(
        safe_agent_platform,
        "_serving_candidate",
        lambda: ((candidate, "0" * 64) if candidate else (None, None)),
    )
    return safe_agent_platform


def _api_report(*, candidate: str | None, case_set: str | None = None, score: float = 0.97):
    from ai.evals.runner import default_case_count, default_case_set_hash
    from ai.evals.suite import EvalProvenance, SuiteReport

    samples = default_case_count()
    provenance = EvalProvenance(
        case_set_hash=case_set or default_case_set_hash(),
        samples=samples,
        candidate=candidate,
    )
    return SuiteReport(score=score, total=samples, passed=samples, provenance=provenance)


def test_the_api_gate_refuses_a_report_about_another_candidate(monkeypatch):
    sp = _api_gate(monkeypatch)
    sp.set_eval_report(_api_report(candidate="some_other_model"))
    try:
        allowed, reason = sp._eval_gate_allows("canary")
        assert allowed is False
        assert "candidate_mismatch" in reason, reason
    finally:
        sp.set_eval_report(None)


def test_the_api_gate_refuses_evidence_from_another_case_set(monkeypatch):
    """A score over a suite somebody reworded is not a score over this one."""
    sp = _api_gate(monkeypatch)
    sp.set_eval_report(_api_report(candidate=_API_SERVABLE, case_set="0" * 64))
    try:
        allowed, reason = sp._eval_gate_allows("canary")
        assert allowed is False
        assert "case_set_mismatch" in reason, reason
    finally:
        sp.set_eval_report(None)


def test_the_api_gate_refuses_when_the_registry_names_nothing(monkeypatch):
    """Nothing servable means nothing to promote, whatever the score says."""
    sp = _api_gate(monkeypatch, candidate=None)
    sp.set_eval_report(_api_report(candidate=_API_SERVABLE))
    try:
        allowed, reason = sp._eval_gate_allows("canary")
        assert allowed is False
        assert reason == "candidate_unresolved", reason
    finally:
        sp.set_eval_report(None)


def test_the_api_gate_permits_a_report_bound_to_the_serving_candidate(monkeypatch):
    """The positive control: the gate is not simply refusing everything."""
    sp = _api_gate(monkeypatch)
    sp.set_eval_report(_api_report(candidate=_API_SERVABLE))
    try:
        allowed, reason = sp._eval_gate_allows("canary")
        assert allowed is True, reason
    finally:
        sp.set_eval_report(None)


async def test_the_eval_run_files_a_report_named_for_the_serving_candidate(monkeypatch):
    """The run binds at creation, so a filed report is usable evidence.

    Filed unbound, the gate would refuse it and the model calls spent producing
    it would have bought nothing.
    """
    from api import safe_agent_platform as sp

    seen: dict[str, object] = {}

    def _fake_publish(**kwargs):
        seen.update(kwargs)
        return _api_report(candidate=kwargs.get("candidate"))

    monkeypatch.setattr("ai.evals.runner.run_and_publish", _fake_publish)
    monkeypatch.setattr(sp, "_serving_candidate", lambda: (_API_SERVABLE, "0" * 64))

    async def _no_limit(_user):
        return None

    monkeypatch.setattr(sp, "_enforce_rate_limit", _no_limit)
    await sp.run_evals(user=None)

    assert seen.get("candidate") == _API_SERVABLE
    assert seen.get("artifact_digest") == "0" * 64
