"""Governed self-improvement ledger: lifecycle, hard rules, and the register detector."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai.improvement import (
    ALLOWED_TRANSITIONS,
    Actor,
    EvalBaseline,
    EvaluationEvidence,
    FieldsIncomplete,
    ForbiddenChange,
    IllegalTransition,
    ImprovementLedger,
    MissingEvidence,
    SeparationOfDuties,
    State,
    detect,
)
from ai.improvement import proposal as proposal_module

AGENT = Actor("agent-1", "agent")
ALICE = Actor("alice", "human")
BOB = Actor("bob", "human")
GOOD = EvaluationEvidence("hit@5", 0.40, 0.48, "evals/run-1.json")

FULL = dict(
    root_cause_hypothesis="stale index",
    proposed_solution="rebuild the index nightly",
    dependencies="none",
    security_implications="none; read-only",
    cost_estimate="2 engineer-days",
    expected_improvement="hit@5 +0.05",
    required_tests="test_index_rebuild",
    rollback_strategy="revert the job",
)


def _open(ledger, **kw):
    return ledger.open(
        AGENT, observed_problem="retrieval hit@5 fell", evidence=["evals/run-0.json"],
        affected_capability="RAG", **kw,
    )  # fmt: skip


def _advance(ledger, pid, *states, actor=ALICE, **kw):
    for s in states:
        ledger.transition(pid, s, actor, **kw)


def _to_evaluated(ledger, evidence=GOOD):
    p = _open(ledger)
    ledger.update_fields(p.id, **FULL)
    _advance(ledger, p.id, State.INVESTIGATED, State.PROPOSED, State.REVIEWED, State.EXPERIMENTAL)
    ledger.transition(p.id, State.EVALUATED, ALICE, evaluation=evidence)
    return p


def test_full_happy_path_to_monitored():
    ledger = ImprovementLedger()
    p = _to_evaluated(ledger)
    ledger.transition(p.id, State.APPROVED, BOB)
    _advance(ledger, p.id, State.STAGED, State.CANARY, State.RELEASED, State.MONITORED, actor=BOB)
    assert p.state == State.MONITORED and p.approver == BOB
    assert [a.to_state for a in p.audit][0] == State.DETECTED and len(p.audit) == 11


@pytest.mark.parametrize(
    ("start", "to"),
    [
        (State.DETECTED, State.PROPOSED),  # skipping
        (State.DETECTED, State.APPROVED),
        (State.PROPOSED, State.RELEASED),
        (State.RELEASED, State.CANARY),  # backwards
        (State.MONITORED, State.RELEASED),
        (State.REJECTED, State.DETECTED),  # terminal states stay terminal
        (State.FAILED, State.EXPERIMENTAL),
    ],
)
def test_illegal_transitions_in_the_table(start, to):
    assert to not in ALLOWED_TRANSITIONS[start]


def test_ledger_refuses_skipping_and_leaving_terminal_states():
    ledger = ImprovementLedger()
    p = _open(ledger)
    with pytest.raises(IllegalTransition):
        ledger.transition(p.id, State.APPROVED, BOB)
    ledger.transition(p.id, State.REJECTED, ALICE, note="not worth it")
    with pytest.raises(IllegalTransition):
        ledger.transition(p.id, State.INVESTIGATED, ALICE)


def test_rejected_and_failed_are_kept_and_nothing_deletes():
    ledger = ImprovementLedger()
    a = _open(ledger)
    ledger.transition(a.id, State.REJECTED, ALICE, note="duplicate")
    b = _to_evaluated(ledger)
    ledger.transition(b.id, State.FAILED, ALICE, note="canary broke")
    assert {p.state for p in ledger.all()} == {State.REJECTED, State.FAILED}
    assert not [m for m in dir(ledger) if m.startswith(("delete", "remove", "pop", "clear", "purge"))]


def test_rejection_cannot_happen_after_approval():
    assert State.REJECTED not in ALLOWED_TRANSITIONS[State.APPROVED]
    assert State.FAILED in ALLOWED_TRANSITIONS[State.CANARY]


def test_cannot_propose_with_missing_required_fields():
    ledger = ImprovementLedger()
    p = _open(ledger)
    ledger.transition(p.id, State.INVESTIGATED, ALICE)
    with pytest.raises(FieldsIncomplete):
        ledger.transition(p.id, State.PROPOSED, ALICE)
    assert set(proposal_module.REQUIRED_FIELDS) >= set(p.missing_fields())
    with pytest.raises(FieldsIncomplete):
        ledger.open(AGENT, observed_problem="x", evidence=[], affected_capability="y")


def test_content_is_locked_once_reviewed():
    ledger = ImprovementLedger()
    p = _to_evaluated(ledger)
    with pytest.raises(proposal_module.ImprovementError):
        ledger.update_fields(p.id, proposed_solution="something else entirely")


# --- hard rule 1: never permissions / policies / approvals ---------------------


@pytest.mark.parametrize(
    "touch",
    [
        "core/ai_tool_permissions.py",  # vault floor
        "ai/vault/protected.py",
        "config/approval_policy.yaml",
        "ai/agent/registry.py approver list",
        "../etc/passwd",
    ],
)
def test_touching_permissions_or_policy_is_refused(touch):
    with pytest.raises(ForbiddenChange):
        _open(ImprovementLedger(), touches=(touch,))


def test_free_text_asking_to_change_permissions_is_refused():
    ledger = ImprovementLedger()
    p = _open(ledger)
    with pytest.raises(ForbiddenChange):
        ledger.update_fields(p.id, **{**FULL, "proposed_solution": "grant the agent write permission on orders"})
    with pytest.raises(ForbiddenChange):
        ledger.update_fields(p.id, touches=("api/policy_engine.py",))
    assert p.touches == ()  # the refused edit left no trace


def test_ordinary_proposal_text_is_not_over_blocked():
    ledger = ImprovementLedger()
    p = _open(ledger, touches=("ai/evals/gate.py",))
    ledger.update_fields(p.id, **FULL)
    assert p.proposed_solution == FULL["proposed_solution"]


# --- hard rule 2: approval separation -------------------------------------------


def test_proposer_cannot_approve_own_proposal():
    ledger = ImprovementLedger()
    p = ledger.open(ALICE, observed_problem="x", evidence=["e"], affected_capability="c")
    ledger.update_fields(p.id, **FULL)
    _advance(ledger, p.id, State.INVESTIGATED, State.PROPOSED, State.REVIEWED, State.EXPERIMENTAL)
    ledger.transition(p.id, State.EVALUATED, BOB, evaluation=GOOD)
    with pytest.raises(SeparationOfDuties):
        ledger.transition(p.id, State.APPROVED, ALICE)
    assert p.state == State.EVALUATED


def test_non_human_cannot_approve():
    ledger = ImprovementLedger()
    p = _to_evaluated(ledger)
    for who in (Actor("other-agent", "agent"), Actor("cron", "system"), AGENT):
        with pytest.raises(SeparationOfDuties):
            ledger.transition(p.id, State.APPROVED, who)


# --- hard rule 3: evaluation evidence ---------------------------------------------


def test_evaluated_requires_evidence():
    ledger = ImprovementLedger()
    p = _open(ledger)
    ledger.update_fields(p.id, **FULL)
    _advance(ledger, p.id, State.INVESTIGATED, State.PROPOSED, State.REVIEWED, State.EXPERIMENTAL)
    with pytest.raises(MissingEvidence):
        ledger.transition(p.id, State.EVALUATED, ALICE)
    with pytest.raises(MissingEvidence):
        EvaluationEvidence("m", float("nan"), 1.0, "r")


def test_regression_evidence_cannot_be_approved_or_released():
    ledger = ImprovementLedger()
    p = _to_evaluated(ledger, EvaluationEvidence("hit@5", 0.40, 0.35, "evals/run-2.json"))
    with pytest.raises(MissingEvidence):
        ledger.transition(p.id, State.APPROVED, BOB)


def test_released_rechecks_evidence_even_if_it_is_removed():
    ledger = ImprovementLedger()
    p = _to_evaluated(ledger)
    _advance(ledger, p.id, State.APPROVED, State.STAGED, State.CANARY, actor=BOB)
    p.evaluation = None  # simulate a corrupted record
    with pytest.raises(MissingEvidence):
        ledger.transition(p.id, State.RELEASED, BOB)


# --- detector ---------------------------------------------------------------------


def _register(tmp_path: Path, statuses: list[str]) -> Path:
    (tmp_path / "e.py").write_text("")
    rows = "".join(
        f'[domain-{i + 1:02d}]\nlayer = "A"\ntitle = "T{i + 1}"\nstatus = "{s}"\n'
        f"evidence = {'[]' if s == 'NOT_IMPLEMENTED' else chr(91) + chr(34) + 'e.py' + chr(34) + chr(93)}\n"
        f'gap = "missing thing {i + 1}"\n\n'
        for i, s in enumerate(statuses)
    )
    p = tmp_path / "reg.toml"
    p.write_text(f"[meta]\nentries = {len(statuses)}\n\n{rows}")
    return p


def test_detector_opens_gap_and_regression_proposals_and_is_idempotent(tmp_path):
    reg = _register(tmp_path, ["NOT_IMPLEMENTED", "PARTIALLY_IMPLEMENTED", "NOT_IMPLEMENTED"])
    before = reg.read_text()
    ledger = ImprovementLedger()
    base = [
        EvalBaseline("hit@5", "RAG", baseline=0.5, current=0.4, source="evals/r.json"),
        EvalBaseline("ndcg", "RAG", baseline=0.5, current=0.5),  # no regression
    ]
    r = detect(ledger, register_path=reg, baselines=base)
    assert len(r.opened) == 3 and {p.fingerprint for p in r.opened} == {
        "gap:domain-01",
        "gap:domain-03",
        "regression:hit@5",
    }
    assert all(p.state == State.DETECTED for p in ledger.all())
    again = detect(ledger, register_path=reg, baselines=base)
    assert not again.opened and again.already_open == 3
    assert reg.read_text() == before  # read-only
    assert len(detect(ImprovementLedger(), register_path=reg, include_partial=True).opened) == 3


def test_detector_reports_refusals_rather_than_dropping(tmp_path):
    reg = _register(tmp_path, ["NOT_IMPLEMENTED"])
    reg.write_text(reg.read_text().replace("missing thing 1", "grant the agent permission to self-approve"))
    r = detect(ImprovementLedger(), register_path=reg)
    assert not r.opened and r.refused and r.refused[0][0] == "gap:domain-01"


def test_detector_against_the_real_register_opens_the_not_implemented_domains():
    # Every domain now has code, so the default (gap statuses only) may open
    # nothing; including PARTIAL domains must open something real.
    ledger = ImprovementLedger()
    r = detect(ledger, include_partial=True)
    assert len(r.opened) + len(r.refused) >= 1
    assert all(p.state == State.DETECTED and p.fingerprint.startswith("gap:") for p in r.opened)
