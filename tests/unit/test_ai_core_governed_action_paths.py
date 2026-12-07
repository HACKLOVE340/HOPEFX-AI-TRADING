"""The governed-action routes' refusal and record paths.

`api/ai_core_actions.py` measured **79.51 %** against the repository's 80 % per-module floor while
sitting at the pushed tip, so any change to the file failed the coverage gate — the routes below had
never been exercised at all. They are not incidental: `/explanation` decides what the model is allowed
to see, and `/review-tasks/{id}/decision` writes the governance record when a human rejects a proposal.

Measured 2026-10-16 with the repository's own gate command
(`scripts/pre_commit_coverage.py api/ai_core_actions.py` → `--cov=api`): missing
`69, 102, 120-144, 158, 178, 181` → this file covers them.

Handlers are called directly, which is how the project's other route tests exercise them and which is
why the query-default defect (F-136) was found at all.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi import HTTPException

from ai.core import review_store
from ai.gateway.client import BudgetExceeded, NoProviderAvailable
from ai.guardrails.output import GuardrailViolation
from api import ai_core_actions as actions
from api.auth import TokenPayload


def _admin() -> TokenPayload:
    return TokenPayload(sub="op-1", role="admin", exp=0)


def _evidence() -> dict[str, Any]:
    """Shaped like the real evidence route's answer, including fields that must NOT project."""
    return {
        "status": "readiness_measured",
        "internal_flag_not_for_the_model": "must not reach the model",
        "evidence": {
            "source": "measured",
            "freshness": "fresh",
            "confidence": "bounded",
            "status": "verified",
            "raw_provider_payload": {"do_not": "leak"},
        },
        "unmeasured": ["a", "b"],
        "agent": {"external_execution": False, "human_approval_required": True},
        "decisions": {"refusal_boundary": "no external execution"},
    }


# ── the projection is an allowlist, not a filter ──────────────────────────────


def test_the_projection_admits_only_the_allowlisted_evidence_fields() -> None:
    """What the model sees is chosen by naming it, never by removing what looks sensitive.

    A denylist fails open the moment the evidence grows a field nobody thought
    about; the allowlist fails closed by construction.
    """
    projection = actions._projection(_evidence())
    flattened = repr(projection)
    assert "must not reach the model" not in flattened
    assert "raw_provider_payload" not in flattened
    assert projection["status"] == "readiness_measured"
    assert projection["evidence"] == {
        "source": "measured",
        "freshness": "fresh",
        "confidence": "bounded",
        "status": "verified",
    }


def test_the_projection_survives_missing_evidence_without_inventing_it() -> None:
    """An absent field stays absent — the platform's rule for an unmeasured value."""
    projection = actions._projection({})
    assert projection["evidence"] == {"source": None, "freshness": None, "confidence": None, "status": None}
    assert projection["unmeasured"] == []


def test_the_prompt_carries_the_projection_and_the_focus_and_forbids_invention() -> None:
    prompt = actions._prompt({"status": "ok"}, "unknowns")
    assert "Focus: unknowns" in prompt
    assert '{"status":"ok"}' in prompt
    assert "Only state facts present in the evidence" in prompt


# ── the explanation route ────────────────────────────────────────────────────


def _run_explanation(monkeypatch, *, providers: list[Any], call_sync: Any = None) -> dict[str, Any]:
    async def _evidence_route(_user: TokenPayload) -> dict[str, Any]:
        return _evidence()

    monkeypatch.setattr(actions, "ai_core_defensive_intelligence", _evidence_route)
    monkeypatch.setattr(actions, "build_providers", lambda: providers)
    if call_sync is not None:
        monkeypatch.setattr(actions.GatewayClient, "call_sync", call_sync)
    body = actions.ExplanationRequest(focus="overall")
    return asyncio.run(actions.generate_explanation(body=body, user=_admin()))


def test_no_reachable_provider_is_a_503_and_never_a_fabricated_answer(monkeypatch) -> None:
    with pytest.raises(HTTPException) as refused:
        _run_explanation(monkeypatch, providers=[])
    assert refused.value.status_code == 503
    assert "No model provider is reachable" in str(refused.value.detail)


def test_a_successful_explanation_reports_the_digest_of_what_was_sent(monkeypatch) -> None:
    """The digest is over the projection, so it identifies the evidence the model saw."""

    class _Response:
        text = "operator explanation"
        provider = "anthropic"
        model = "claude-3-5-sonnet"
        cached = False

    def _call_sync(_self: Any, _request: Any, *, operator: str) -> Any:
        assert operator == "op-1", "the gateway must be called with the authenticated operator"
        return _Response()

    result = _run_explanation(monkeypatch, providers=[object()], call_sync=_call_sync)
    assert result["text"] == "operator explanation"
    assert result["generated"] is True
    # The response names where it came from, so an operator can tell a live answer
    # from a cached one without asking.
    assert result["provider"] == "anthropic"
    assert result["model"] == "claude-3-5-sonnet"
    assert result["cached"] is False
    assert len(result["evidence_digest"]) == 64
    assert result["boundary"] == "defensive explanation only; no external execution"


@pytest.mark.parametrize(
    "raised,expected",
    [
        (GuardrailViolation("refused by the output guardrail"), 400),
        (BudgetExceeded("over the token budget"), 429),
        (NoProviderAvailable("all providers failed"), 503),
    ],
)
def test_each_gateway_refusal_maps_to_its_own_status(monkeypatch, raised: Exception, expected: int) -> None:
    """400/429/503 are three different operator actions, so they are not collapsed into one 500."""

    def _call_sync(_self: Any, _request: Any, *, operator: str) -> Any:
        raise raised

    with pytest.raises(HTTPException) as refused:
        _run_explanation(monkeypatch, providers=[object()], call_sync=_call_sync)
    assert refused.value.status_code == expected


# ── the review-task routes ───────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean_store():
    review_store.reset_for_testing()
    yield
    review_store.reset_for_testing()


def test_listing_review_tasks_returns_only_this_operators_tasks() -> None:
    """The store is keyed by operator, so one operator cannot read another's queue."""
    review_store.create_task("op-1", title="mine", rationale="r", source="s", evidence_digest="d")
    review_store.create_task("op-2", title="theirs", rationale="r", source="s", evidence_digest="d")

    listed = asyncio.run(actions.list_review_tasks(user=_admin()))
    titles = [task["title"] for task in listed["tasks"]] if isinstance(listed, dict) else [t["title"] for t in listed]
    assert "mine" in titles
    assert "theirs" not in titles


def test_deciding_a_task_that_does_not_exist_is_a_404() -> None:
    """An unknown id is refused rather than created, so a typo cannot invent a decision."""
    body = actions.ReviewDecision(decision="accepted")
    with pytest.raises(HTTPException) as refused:
        asyncio.run(actions.decide_review_task(task_id="no-such-task", body=body, user=_admin()))
    assert refused.value.status_code == 404


def test_a_rejected_task_is_recorded_as_a_refusal(monkeypatch) -> None:
    """A human rejection is a governance record, not just a status change.

    `ai.ledger.decisions.refuse` is what makes the rejection citable later, so it is
    asserted through the real call rather than trusted to happen.
    """
    recorded: list[dict[str, Any]] = []

    class _Entry:
        def to_dict(self) -> dict[str, Any]:
            return {"id": "decision-1", "chosen": "rejected"}

    def _refuse(**kwargs: Any) -> Any:
        recorded.append(kwargs)
        return _Entry()

    monkeypatch.setattr(actions.decisions, "refuse", _refuse)
    created = review_store.create_task("op-1", title="t", rationale="r", source="s", evidence_digest="d")
    task_id = created["task"]["id"] if isinstance(created, dict) and "task" in created else created["id"]

    result = asyncio.run(
        actions.decide_review_task(
            task_id=task_id, body=actions.ReviewDecision(decision="rejected", note="no"), user=_admin()
        )
    )
    assert result["decision_record"] == {"id": "decision-1", "chosen": "rejected"}
    assert recorded, "a rejected proposal left no governance record"
    assert recorded[0]["actor"] == "op-1"
    assert recorded[0]["actor_kind"] == "human"
    assert "rejected" in recorded[0]["options"]


def test_an_accepted_task_records_no_refusal(monkeypatch) -> None:
    """The negative direction: acceptance must not be recorded as a refusal."""
    monkeypatch.setattr(actions.decisions, "refuse", lambda **_kw: pytest.fail("acceptance recorded a refusal"))
    created = review_store.create_task("op-1", title="t", rationale="r", source="s", evidence_digest="d")
    task_id = created["task"]["id"] if isinstance(created, dict) and "task" in created else created["id"]
    result = asyncio.run(
        actions.decide_review_task(task_id=task_id, body=actions.ReviewDecision(decision="accepted"), user=_admin())
    )
    assert result is not None
