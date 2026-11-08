"""§4.11 experience-to-skill learning: verified sources, separation, no inherited permissions."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.skills_learning import (
    APPROVED,
    EVALUATED,
    REJECTED,
    EvaluationReport,
    SkillLearningRefused,
    SkillRegistry,
)


class _Reader:
    def __init__(self, events):
        self._e = events

    def get_event(self, event_id):
        return self._e.get(event_id)


def _ev(verification=None, agent="agent-1"):
    payload = {"agent_id": agent}
    if verification is not None:
        payload["verification"] = verification
    return SimpleNamespace(payload=payload)


READER = _Reader(
    {
        "good": _ev({"status": "verified", "by": "reviewer"}),
        "raw": _ev(),
        "self": _ev({"status": "verified", "by": "agent-1"}),
        "pending": _ev({"status": "pending", "by": "reviewer"}),
    }
)


def _propose(reg, ids=("good",), **kw):
    args = dict(
        proposer="alice",
        owner="ml-team",
        purpose="summarise a drawdown alert",
        steps=["read risk snapshot", "compose text"],
        experience_ids=ids,
        permission_requirements={"read:risk"},
    )
    args.update(kw)
    return reg.propose(**args)


def _passing(skill, held):
    return EvaluationReport(True, 0.9, held)


@pytest.mark.parametrize("eid", ["raw", "self", "pending", "missing"])
def test_unverified_experience_refused_as_source(eid):
    with pytest.raises(SkillLearningRefused, match="refused as a source"):
        _propose(SkillRegistry(READER), ids=("good", eid))


def test_approval_requires_someone_other_than_proposer():
    reg = SkillRegistry(READER)
    s = _propose(reg)
    reg.evaluate(s.id, _passing, ["held-1"])
    with pytest.raises(SkillLearningRefused, match="other than the proposer"):
        reg.approve(s.id, approver="alice", grant={"read:risk"})
    assert reg.approve(s.id, approver="bob", grant={"read:risk"}).status == APPROVED


def test_unevaluated_candidate_cannot_be_approved():
    reg = SkillRegistry(READER)
    s = _propose(reg)
    with pytest.raises(SkillLearningRefused):
        reg.approve(s.id, approver="bob", grant={"read:risk"})


def test_permissions_never_inherited_from_executing_agent():
    reg = SkillRegistry(READER)
    s = _propose(reg, executing_agent_permissions={"trade:execute", "read:risk", "admin:*"})
    assert s.permission_requirements == frozenset({"read:risk"})
    assert s.granted_permissions == frozenset()
    reg.evaluate(s.id, _passing, ["held-1"])
    approved = reg.approve(s.id, approver="bob", grant={"read:risk", "trade:execute"})
    assert approved.granted_permissions == frozenset({"read:risk"})  # granted extra is not taken


def test_failed_evaluation_recorded_not_deleted():
    reg = SkillRegistry(READER)
    s = _propose(reg)
    out = reg.evaluate(s.id, lambda sk, h: EvaluationReport(False, 0.2, h, ("2/5 held-out tasks wrong",)), ["h1"])
    assert out.status == REJECTED and out.reasons == ("2/5 held-out tasks wrong",)
    assert reg.get(s.id).evaluation.score == 0.2
    assert [h["action"] for h in reg.get(s.id).history] == ["proposed", "evaluation_failed"]
    assert len(reg.all()) == 1


def test_rejected_by_reviewer_kept_with_reason():
    reg = SkillRegistry(READER)
    s = _propose(reg)
    reg.evaluate(s.id, _passing, ["h1"])
    assert reg.get(s.id).status == EVALUATED
    out = reg.reject(s.id, reviewer="bob", reason="too narrow")
    assert out.status == REJECTED and "too narrow" in out.reasons and reg.get(s.id) is out


def test_held_out_must_not_overlap_training():
    reg = SkillRegistry(READER)
    s = _propose(reg)
    with pytest.raises(SkillLearningRefused, match="overlap"):
        reg.evaluate(s.id, _passing, ["good"])
