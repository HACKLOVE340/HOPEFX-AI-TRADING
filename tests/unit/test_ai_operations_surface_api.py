"""The supervised-agent workflow, driven the way the operator drives it.

`frontend/src/pages/AIOperations.tsx` is the operator's half of
`api/safe_agent_platform.py`. Fifteen of that module's write routes had **no
caller on any screen** (`audit-2026-10/source/write-route-reachability.json`
read 526 write routes · 335 called · 177 unreferenced at the time): a task could
be planned, approved, executed, cancelled, delegated and researched, a proposal
could be approved, checkpointed, validated, executed and rolled back, an upgrade
could be filed, a model role routed and a disagreement weighed, and evals could
be run — all of it only by curl. All fifteen are now called from that page (the
same artifact reads 526 · 348 · 162), and the last three have their tests here.

These tests drive the real router over ASGI, in the order the page drives it, and
assert the distinctions the page is built on:

  * **approved is not executed** — they are different calls, and each refuses when
    its own precondition is missing, with a named reason rather than a 200;
  * **the phrase is required by the server, not only by the button** — a caller
    that skips the UI still cannot execute without it;
  * **execution is a separate privilege** — without the superadmin second factor
    the route refuses, which is what the page states before the click;
  * **ownership is enforced** — one operator cannot execute another's task, and
    the list is scoped to its creator;
  * **approval is a second person** — the creator cannot approve their own task,
    so `_approve` approves as a different admin;
  * **an eval that cannot run does not report a score** — the 503 is the honest
    answer, and a filed report is what the gate actually reads.

The rendering half lives in
`frontend/src/test/ai_operations_separates_approval_from_execution.test.tsx`.
"""

from __future__ import annotations

import types
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

import api.safe_agent_platform as sp
from ai.evals import runner as eval_runner

OPERATOR = "operator-1"
OTHER = "operator-2"


@pytest.fixture(autouse=True)
def _clean_state(safe_platform_store) -> Any:
    """Give every test an empty safe-platform store.

    The queue, proposals, approvals and routes all live in
    `api.state_store.SafePlatformState` now, so isolation means a fresh store
    rather than clearing module-level lists that no longer exist.
    """
    yield


def _mutate_proposal(proposal_id: str, **changes: Any) -> None:
    """Change a queued proposal through the store the endpoint reads.

    Production keeps proposals in `SafePlatformState`, so a test that edits a
    local list edits something the endpoint never sees. This goes through the
    real accessor.
    """
    from api.state_store import safe_platform_state

    proposals = safe_platform_state.get_proposals()
    for proposal in proposals:
        if proposal["id"] == proposal_id:
            proposal.update(changes)
    safe_platform_state.mutate({safe_platform_state.KEY_PROPOSALS: proposals}, "pytest")


def _user(sub: str, role: str = "admin") -> Any:
    return types.SimpleNamespace(sub=sub, role=role, totp_verified=True)


@pytest.fixture(autouse=True)
def _rate_limit_has_its_own_suite(monkeypatch: pytest.MonkeyPatch) -> None:
    """The shared limiter counts per operator per minute and this module makes
    thirty-odd requests as the same two operators, which would make the suite
    order-dependent and fail on a second run inside the window. The limit itself
    is the subject of `test_ai_rate_limit_is_shared_across_workers.py`, which
    walks this module's AST to prove every call site awaits it."""
    from rate_limiting import advanced

    async def _allowed(*_args: Any, **_kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(advanced, "is_allowed", _allowed)


@pytest_asyncio.fixture
async def client() -> Any:
    """The router, mounted, with the two auth gates controllable per test.

    `_admin` is always satisfied (an operator who is signed in); `_superadmin_2fa`
    is only overridden where the test is not about the gate itself.
    """
    app = FastAPI()
    app.include_router(sp.router)
    app.dependency_overrides[sp._admin] = lambda: _user(OPERATOR)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://platform") as http:
        http.app = app  # type: ignore[attr-defined]
        yield http


async def _create_task(client: httpx.AsyncClient, prompt: str = "Review the failed settlement batch") -> str:
    response = await client.post("/api/safe-platform/supervisor/tasks", json={"prompt": prompt})
    assert response.status_code == 200, response.text
    return response.json()["task"]["id"]


async def _plan(client: httpx.AsyncClient, task_id: str, tools: list[str] | None = None) -> dict[str, Any]:
    response = await client.post(
        "/api/safe-platform/supervisor/tasks/plan",
        json={
            "task_id": task_id,
            "plan_summary": "Inspect the batch and report",
            "steps": ["Read the batch", "Report findings"],
            "tools": ["assistant.platform_status"] if tools is None else tools,
            "external_sources": [],
            "requires_approval": True,
        },
    )
    return {"status": response.status_code, "body": response.json() if response.content else {}}


async def _approve(client: httpx.AsyncClient, task_id: str) -> int:
    """Approve as a SECOND admin, then hand the session back to the creator.

    The creator may not approve their own task
    (`test_supervisor_task_approval_needs_a_second_person.py`), so the review
    step is a different person, as it is in production.
    """
    overrides = client.app.dependency_overrides  # type: ignore[attr-defined]
    previous = overrides[sp._admin]
    overrides[sp._admin] = lambda: _user(OTHER)
    try:
        # The reviewer approves the digest the review route showed them.
        review = await client.get(f"/api/safe-platform/supervisor/reviews/{task_id}")
        body = {"approval_digest": review.json()["approval_digest"]} if review.status_code == 200 else {}
        response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json=body)
    finally:
        overrides[sp._admin] = previous
    return response.status_code


# ── the operator's path, end to end ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_operator_path_runs_from_create_to_execution(client: httpx.AsyncClient) -> None:
    """The eleven calls the page makes, in the page's order, over the real router."""
    task_id = await _create_task(client)
    assert (await _plan(client, task_id))["status"] == 200
    assert await _approve(client, task_id) == 200

    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    executed = await client.post(
        "/api/safe-platform/supervisor/tasks/execute",
        json={"task_id": task_id, "confirmation": "EXECUTE APPROVED PLAN", "mode": "dry_run", "deadline_s": 30},
    )
    assert executed.status_code == 200, executed.text
    body = executed.json()
    execution = body["execution"]
    assert execution["trading"] == "not_permitted_by_generic_orchestrator"
    assert execution["executed_by"] == OPERATOR
    assert body["task"]["status"] in {"completed_reviewable_run", "incomplete_reviewable_run"}

    listed = await client.get("/api/safe-platform/supervisor/tasks")
    assert [item["id"] for item in listed.json()["items"]] == [task_id]


@pytest.mark.asyncio
async def test_approval_refuses_a_task_that_was_never_planned(client: httpx.AsyncClient) -> None:
    task_id = await _create_task(client)
    response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={})
    assert response.status_code == 409
    assert response.json()["detail"] == "Task has no reviewable plan"


@pytest.mark.asyncio
async def test_execution_refuses_without_a_current_approval(client: httpx.AsyncClient) -> None:
    task_id = await _create_task(client)
    await _plan(client, task_id)
    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    response = await client.post(
        "/api/safe-platform/supervisor/tasks/execute",
        json={"task_id": task_id, "confirmation": "EXECUTE APPROVED PLAN", "mode": "dry_run"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "Task requires a current human-approved plan"


@pytest.mark.asyncio
async def test_the_confirmation_phrase_is_required_by_the_server(client: httpx.AsyncClient) -> None:
    task_id = await _create_task(client)
    await _plan(client, task_id)
    assert await _approve(client, task_id) == 200
    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    for phrase in ("", "yes", "execute approved plan"):
        response = await client.post(
            "/api/safe-platform/supervisor/tasks/execute",
            json={"task_id": task_id, "confirmation": phrase, "mode": "dry_run"},
        )
        expected_status = 422 if len(phrase) < 8 else 400
        assert response.status_code == expected_status, f"{phrase!r} was accepted: {response.text}"


@pytest.mark.asyncio
async def test_execution_is_a_separate_privilege_from_administration(client: httpx.AsyncClient) -> None:
    """An ordinary admin, signed in and fully authorised for the rest of the
    surface, still cannot execute: the route requires the superadmin second
    factor, which is the gate the page names before the click."""
    task_id = await _create_task(client)
    await _plan(client, task_id)
    assert await _approve(client, task_id) == 200
    response = await client.post(
        "/api/safe-platform/supervisor/tasks/execute",
        json={"task_id": task_id, "confirmation": "EXECUTE APPROVED PLAN", "mode": "dry_run"},
    )
    assert response.status_code == 401, response.text


@pytest.mark.asyncio
async def test_a_plan_cannot_opt_out_of_human_approval(client: httpx.AsyncClient) -> None:
    task_id = await _create_task(client)
    response = await client.post(
        "/api/safe-platform/supervisor/tasks/plan",
        json={
            "task_id": task_id,
            "plan_summary": "skip the human",
            "steps": ["do it"],
            "tools": [],
            "requires_approval": False,
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "All supervisor plans require human approval"


@pytest.mark.asyncio
async def test_one_operator_cannot_see_or_run_another_operators_task_but_can_review_it(
    client: httpx.AsyncClient,
) -> None:
    """The list and execution stay scoped to the creator; approval is the one
    step that must be someone else (it used to be creator-only, which made a
    second-person review impossible)."""
    task_id = await _create_task(client)
    await _plan(client, task_id)
    client.app.dependency_overrides[sp._admin] = lambda: _user(OTHER)  # type: ignore[attr-defined]

    listed = await client.get("/api/safe-platform/supervisor/tasks")
    assert listed.json()["items"] == []
    review = await client.get(f"/api/safe-platform/supervisor/reviews/{task_id}")
    assert review.status_code == 200, review.text
    approve = await client.post(
        f"/api/safe-platform/supervisor/tasks/{task_id}/approve",
        json={"approval_digest": review.json()["approval_digest"]},
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["task"]["approved_by"] == OTHER

    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OTHER, "superadmin")  # type: ignore[attr-defined]
    executed = await client.post(
        "/api/safe-platform/supervisor/tasks/execute",
        json={"task_id": task_id, "confirmation": "EXECUTE APPROVED PLAN", "mode": "dry_run"},
    )
    assert executed.status_code == 404


@pytest.mark.asyncio
async def test_cancelling_a_task_closes_the_path_to_execution(client: httpx.AsyncClient) -> None:
    task_id = await _create_task(client)
    await _plan(client, task_id)
    assert await _approve(client, task_id) == 200
    assert (await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/cancel", json={})).status_code == 200
    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    response = await client.post(
        "/api/safe-platform/supervisor/tasks/execute",
        json={"task_id": task_id, "confirmation": "EXECUTE APPROVED PLAN", "mode": "dry_run"},
    )
    assert response.status_code == 409


# ── change proposals ──────────────────────────────────────────────────────────


async def _proposal(client: httpx.AsyncClient, *, rollback_plan: str | None = None) -> str:
    body: dict[str, Any] = {
        "title": "Repair the feed watchdog",
        "kind": "repair",
        "scope": "data_layer",
        "reason": "The watchdog missed three restarts.",
        "changes": {"note": "no credential material"},
    }
    if rollback_plan is not None:
        body["rollback_plan"] = rollback_plan
    response = await client.post("/api/safe-platform/proposals", json=body)
    assert response.status_code == 200, response.text
    return response.json()["proposal"]["id"]


async def _two_person_approval(client: httpx.AsyncClient, proposal_id: str) -> None:
    """Approve as an admin, then as a superadmin — the quorum rule for a repair."""
    first = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "Reviewed the diff."},
    )
    assert first.status_code == 200, first.text
    client.app.dependency_overrides[sp._admin] = lambda: _user("supervisor-1", "superadmin")  # type: ignore[attr-defined]
    second = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "Second pair of eyes."},
    )
    assert second.status_code == 200, second.text
    client.app.dependency_overrides[sp._admin] = lambda: _user(OPERATOR)  # type: ignore[attr-defined]
    assert second.json()["proposal"]["status"] == "approved_pending_execution"


@pytest.mark.asyncio
async def test_a_proposal_lifecycle_is_a_chain_of_separate_decisions(client: httpx.AsyncClient) -> None:
    proposal_id = await _proposal(
        client, rollback_plan="Restore the previous watchdog configuration and replay the last hour of feeds."
    )

    # One admin's approval is not a human approval for a repair: the quorum rule
    # (plan Part 1B.2) requires a superadmin among the approvers, and the proposal
    # says so rather than sitting silently in `pending`.
    first = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "Reviewed the diff."},
    )
    assert first.status_code == 200, first.text
    assert first.json()["proposal"]["status"] == "pending"
    assert first.json()["proposal"]["quorum_pending"] == "awaiting_superadmin_approval"

    client.app.dependency_overrides[sp._admin] = lambda: _user("supervisor-1", "superadmin")  # type: ignore[attr-defined]
    second = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "Second pair of eyes."},
    )
    assert second.status_code == 200, second.text
    assert second.json()["proposal"]["status"] == "approved_pending_execution"
    client.app.dependency_overrides[sp._admin] = lambda: _user(OPERATOR)  # type: ignore[attr-defined]

    checkpoint = await client.post(f"/api/safe-platform/proposals/{proposal_id}/checkpoint", json={})
    assert checkpoint.status_code == 200, checkpoint.text

    validation = await client.post(
        "/api/safe-platform/proposals/validate", json={"proposal_id": proposal_id, "environment": "sandbox"}
    )
    assert validation.status_code == 200, validation.text
    checks = validation.json()["validation"]["checks"]
    assert set(checks) >= {
        "secrets_redacted",
        "live_trading_disabled",
        "rollback_checkpoint_planned",
        "checkpoint_present",
        "human_approval_present",
    }
    assert all(isinstance(value, bool) for value in checks.values())
    assert checks["checkpoint_present"] is True and checks["human_approval_present"] is True

    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    executed = await client.post(
        "/api/safe-platform/proposals/execute",
        json={"proposal_id": proposal_id, "confirmation": "EXECUTE APPROVED PROPOSAL", "environment": "sandbox"},
    )
    assert executed.status_code == 200, executed.text
    assert "no production" in executed.json()["message"]


@pytest.mark.asyncio
async def test_the_boilerplate_rollback_plan_is_not_a_plan(client: httpx.AsyncClient) -> None:
    """`rollback_plan` has a server-side default, so a proposal that never states
    one looks like it has one. The validator says otherwise, names the check, and
    execution refuses while that check is false — which is what the screen's
    rollback field is for."""
    proposal_id = await _proposal(client)  # no rollback plan written
    await _two_person_approval(client, proposal_id)
    await client.post(f"/api/safe-platform/proposals/{proposal_id}/checkpoint", json={})

    validation = await client.post(
        "/api/safe-platform/proposals/validate", json={"proposal_id": proposal_id, "environment": "sandbox"}
    )
    body = validation.json()["validation"]
    assert body["status"] == "failed:rollback_checkpoint_planned"
    assert body["checks"]["rollback_checkpoint_planned"] is False

    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    executed = await client.post(
        "/api/safe-platform/proposals/execute",
        json={"proposal_id": proposal_id, "confirmation": "EXECUTE APPROVED PROPOSAL", "environment": "sandbox"},
    )
    assert executed.status_code == 409
    assert executed.json()["detail"] == "Proposal requires a passed validation in the selected environment"


@pytest.mark.asyncio
async def test_canary_validation_requires_a_checkpoint(client: httpx.AsyncClient) -> None:
    proposal_id = await _proposal(client)
    await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "Reviewed the diff."},
    )
    response = await client.post(
        "/api/safe-platform/proposals/validate", json={"proposal_id": proposal_id, "environment": "canary"}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "A last-known-good checkpoint is required before canary validation"


@pytest.mark.asyncio
async def test_an_expired_window_is_refused_rather_than_approved(client: httpx.AsyncClient) -> None:
    proposal_id = await _proposal(client)
    _mutate_proposal(proposal_id, expires_at=(datetime.now(UTC) - timedelta(minutes=1)).isoformat())
    response = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "Too late."},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "Proposal approval window has expired"


@pytest.mark.asyncio
async def test_executing_and_rolling_back_a_proposal_need_the_second_factor(client: httpx.AsyncClient) -> None:
    proposal_id = await _proposal(client)
    execute = await client.post(
        "/api/safe-platform/proposals/execute",
        json={"proposal_id": proposal_id, "confirmation": "EXECUTE APPROVED PROPOSAL", "environment": "sandbox"},
    )
    rollback = await client.post(f"/api/safe-platform/proposals/{proposal_id}/rollback", json={})
    assert execute.status_code in {401, 403}, execute.text
    assert rollback.status_code in {401, 403}, rollback.text


@pytest.mark.asyncio
async def test_a_double_approval_by_the_same_operator_is_refused(client: httpx.AsyncClient) -> None:
    proposal_id = await _proposal(client)
    first = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "First decision."},
    )
    assert first.status_code == 200
    second = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal_id, "decision": "approve", "reason": "Again, as the same human."},
    )
    assert second.status_code == 409
    assert "already decided" in second.json()["detail"]


# ── the eval gate ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_eval_that_cannot_run_reports_that_rather_than_a_score(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _explode(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("no provider is configured")

    monkeypatch.setattr(eval_runner, "run_and_publish", _explode)
    response = await client.post("/api/safe-platform/evals/run", json={})
    assert response.status_code == 503
    assert "eval suite could not run" in response.json()["detail"]
    assert "score" not in response.json()


@pytest.mark.asyncio
async def test_a_failing_report_is_filed_and_the_gate_reads_it(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gate must refuse on a failing report, and the reply must carry the
    reason — the page renders `gate_reason` rather than inferring a verdict."""
    import time

    from ai.evals import store as eval_store
    from ai.evals.suite import SuiteReport

    monkeypatch.setattr(eval_store, "save", lambda report: None)
    report = SuiteReport(score=0.0, total=1, passed=0, failed_case_ids=("case-1",), ran_at=time.time())
    monkeypatch.setattr(eval_runner, "run_and_publish", lambda **_: sp.set_eval_report(report) or report)

    response = await client.post("/api/safe-platform/evals/run", json={})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["passed"] == 0 and body["total"] == 1 and body["failed_case_ids"] == ["case-1"]
    assert body["canary_promotion_allowed"] is False
    assert body["gate_reason"]
    assert sp._EVAL_REPORT is report


# ── the second population in the same queue ───────────────────────────────────
#
# `ai/awareness` raises an observation into the same queue a human's proposal goes
# into (`queue_observation_proposal`), deliberately: one place to look. On this
# deployment fifteen of the fifteen queued rows were observations, and three
# endpoints could not handle them — validating one reached `changes.items()` on a
# sentence and answered 500, approving one read a `required_approvals` key that
# observations do not carry and answered 500, and checking point/rolling back
# answered 200 for a row with neither.


def _observation(proposal_id: str = "observation-system_ops-resource_pressure-1") -> dict[str, Any]:
    """The exact shape `ai/awareness/watchers._raise_proposal` queues."""
    return {
        "id": proposal_id,
        "title": "[warning] system_ops: resource_pressure",
        "kind": "observation",
        "scope": "system_ops",
        "reason": "cpu is at 100%. A machine this close to its limit is worth a look.",
        "changes": "None. This is an observation; no change has been prepared.",
        "evidence_ids": [],
        "rollback_plan": "Not applicable — nothing was changed.",
        "status": "pending",
        "created_by": "awareness:system_ops",
        "created_at": datetime.now(UTC).isoformat(),
        # No `expires_at`. `watchers._raise_proposal` does not set one — the keys
        # it queues are exactly these — and reading the missing key made the
        # decision path raise KeyError and answer 500 for every machine-raised row
        # on the deployment (F-96). An approval window belongs to a change.
        "severity": "warning",
    }


@pytest.fixture
def queued_observation(safe_platform_store) -> str:
    from api.state_store import safe_platform_state

    safe_platform_state.add_proposal(_observation(), "pytest")
    return "observation-system_ops-resource_pressure-1"


@pytest.mark.asyncio
async def test_an_observation_can_be_decided_by_one_person(client: httpx.AsyncClient, queued_observation: str) -> None:
    response = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": queued_observation, "decision": "approve", "reason": "Triage: seen, no action needed."},
    )
    assert response.status_code == 200, response.text
    proposal = response.json()["proposal"]
    assert proposal["status"] == "acknowledged"
    # Not `approved_pending_execution`: there is nothing waiting to run, and a
    # status saying otherwise is an instruction to look for a missing execution.
    assert proposal.get("quorum_pending") is None


@pytest.mark.asyncio
async def test_an_observation_can_be_dismissed_in_one_call(client: httpx.AsyncClient, queued_observation: str) -> None:
    response = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": queued_observation, "decision": "reject", "reason": "Known condition, not actionable."},
    )
    assert response.status_code == 200, response.text
    assert response.json()["proposal"]["status"] == "rejected"


@pytest.mark.asyncio
async def test_an_observation_is_refused_by_name_where_a_change_would_be_validated(
    client: httpx.AsyncClient, queued_observation: str
) -> None:
    """A sentence cannot be validated, and a 500 is not a refusal."""
    response = await client.post(
        "/api/safe-platform/proposals/validate", json={"proposal_id": queued_observation, "environment": "sandbox"}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "This is an observation, not a change: there is nothing to validate. Decide it or dismiss it."
    )


@pytest.mark.asyncio
async def test_an_observation_has_nothing_to_checkpoint_or_roll_back(
    client: httpx.AsyncClient, queued_observation: str
) -> None:
    checkpoint = await client.post(f"/api/safe-platform/proposals/{queued_observation}/checkpoint", json={})
    rollback = await client.post(f"/api/safe-platform/proposals/{queued_observation}/rollback", json={})
    assert checkpoint.status_code == 409
    assert "no state to checkpoint" in checkpoint.json()["detail"]
    # Rollback used to answer 200 with "Rollback recorded for the restricted
    # change runner" for a row whose own rollback plan says nothing was changed.
    assert rollback.status_code in {401, 403, 409}, rollback.text
    if rollback.status_code == 409:
        assert "nothing to roll back" in rollback.json()["detail"]


@pytest.mark.asyncio
async def test_an_observation_has_nothing_to_execute(client: httpx.AsyncClient, queued_observation: str) -> None:
    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    response = await client.post(
        "/api/safe-platform/proposals/execute",
        json={"proposal_id": queued_observation, "confirmation": "EXECUTE APPROVED PROPOSAL", "environment": "sandbox"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "This is an observation, not a change: there is nothing to execute."


def test_a_sentence_saying_nothing_was_changed_is_not_a_rollback_plan() -> None:
    """The check exists to catch a plan nobody wrote. The observation queue's own
    plan is such a string, and a person can type the same sentence."""
    assert sp._rollback_plan_is_real({"rollback_plan": "Not applicable — nothing was changed."}) is False
    assert sp._rollback_plan_is_real({"rollback_plan": sp._DEFAULT_ROLLBACK_PLAN}) is False
    assert sp._rollback_plan_is_real({"rollback_plan": "n/a"}) is False
    assert (
        sp._rollback_plan_is_real(
            {"rollback_plan": "Restore the previous watchdog configuration and replay the last hour of feeds."}
        )
        is True
    )


def test_a_non_mapping_changes_field_is_scanned_rather_than_crashed_on() -> None:
    """`changes` is a mapping for a human's proposal and a sentence for an
    observation. Both are scanned; neither raises."""
    assert sp._changes_are_redacted({"note": "no credential material"}) is True
    assert sp._changes_are_redacted("None. This is an observation; no change has been prepared.") is True
    assert sp._changes_are_redacted("set the api key to sk-live-ABCDEFGHIJKLMNOP") is False
    assert sp._changes_are_redacted({"api_key": "sk-live-ABCDEFGHIJKLMNOP"}) is False


@pytest.mark.asyncio
async def test_a_change_with_no_window_cannot_be_validated_or_executed(client: httpx.AsyncClient) -> None:
    """The mirror of the observation case. An approval window is what stops a
    decision being taken now and applied later, so a change that has no recorded
    window cannot be shown to be inside one — refused by name, both places."""
    proposal_id = await _proposal(
        client, rollback_plan="Restore the previous watchdog configuration and replay the last hour of feeds."
    )
    from api.state_store import safe_platform_state

    proposals = safe_platform_state.get_proposals()
    for proposal in proposals:
        if proposal["id"] == proposal_id:
            proposal.pop("expires_at", None)
    safe_platform_state.mutate({safe_platform_state.KEY_PROPOSALS: proposals}, "pytest")

    validated = await client.post(
        "/api/safe-platform/proposals/validate", json={"proposal_id": proposal_id, "environment": "sandbox"}
    )
    assert validated.status_code == 409
    assert validated.json()["detail"] == (
        "Proposal has no approval window recorded, so it cannot be validated or executed."
    )

    _mutate_proposal(
        proposal_id,
        status="approved_pending_execution",
        checkpoints=[{"id": "checkpoint-1"}],
    )
    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    executed = await client.post(
        "/api/safe-platform/proposals/execute",
        json={"proposal_id": proposal_id, "confirmation": "EXECUTE APPROVED PROPOSAL", "environment": "sandbox"},
    )
    assert executed.status_code == 409
    assert executed.json()["detail"] == "Proposal has no approval window recorded, so it cannot be executed."


# ── the three writes that had no caller on any screen ─────────────────────────
# `POST /models/route`, `POST /supervisor/conflicts/resolve` and
# `POST /upgrades/propose` are now driven from the AI Operations page. Each is
# reachable only through the route below, so each is asserted here on the terms
# the screen states: a route is a record and not a provider call, a disagreement
# is weighed and may honestly come back unresolved, and an upgrade is filed as a
# change needing two approvers rather than installed.


@pytest.mark.asyncio
async def test_recording_a_model_route_is_a_record_not_a_provider_call(client: httpx.AsyncClient) -> None:
    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]

    refused = await client.post(
        "/api/safe-platform/models/route",
        json={"role": "reasoning", "model_id": "not-a-namespace/model", "reason": "probe"},
    )
    assert refused.status_code == 400
    assert refused.json()["detail"] == "Model must use an approved provider namespace"

    recorded = await client.post(
        "/api/safe-platform/models/route",
        json={"role": "reasoning", "model_id": "gateway/hope-1", "reason": "default reasoning role"},
    )
    assert recorded.status_code == 200, recorded.text
    body = recorded.json()
    assert body["route"]["status"] == "pending_health_check"
    assert body["route"]["side_effects"] == "none"
    assert body["route"]["changed_by"] == OPERATOR
    # The message is the claim the screen repeats: nothing was called.
    assert "no provider call or secret change was performed" in body["message"]
    assert body["message"].startswith("Route recorded as pending verification")

    listed = await client.get("/api/safe-platform/models/routes")
    assert listed.status_code == 200
    assert [route["model_id"] for route in listed.json()["items"]] == ["gateway/hope-1"]
    # A recorded route is not a measured one.
    assert listed.json()["status"] == "pending_health_check"
    health = await client.get("/api/safe-platform/models/health")
    assert health.json()["status"] == "configuration_only"
    assert all(model["provider_call"] == "not_performed" for model in health.json()["items"])


@pytest.mark.asyncio
async def test_a_second_route_for_the_same_role_replaces_the_first(client: httpx.AsyncClient) -> None:
    """Two routes for one role is an ambiguity, not a preference order."""
    client.app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(OPERATOR, "superadmin")  # type: ignore[attr-defined]
    for model_id in ("gateway/hope-1", "openai/gpt-x"):
        response = await client.post(
            "/api/safe-platform/models/route",
            json={"role": "fast", "model_id": model_id, "reason": "reason for the change"},
        )
        assert response.status_code == 200, response.text

    listed = await client.get("/api/safe-platform/models/routes")
    assert [route["role"] for route in listed.json()["items"]] == ["fast"]
    assert [route["model_id"] for route in listed.json()["items"]] == ["openai/gpt-x"]


@pytest.mark.asyncio
async def test_a_disagreement_is_weighed_and_may_come_back_unresolved(client: httpx.AsyncClient) -> None:
    """The endpoint the page offers as "weigh the positions" — and the answer it
    is allowed to give. Two positions carrying the same stance is one stance, and
    the platform says so instead of scoring it as agreement."""
    one_stance = await client.post(
        "/api/safe-platform/supervisor/conflicts/resolve",
        json={
            "subject": "Is the feed stale?",
            "positions": [
                {"agent": "first", "stance": "stale", "argument": "The feed stopped.", "evidence": []},
                {"agent": "second", "stance": "stale", "argument": "It stopped for me too.", "evidence": []},
            ],
        },
    )
    assert one_stance.status_code == 200, one_stance.text
    result = one_stance.json()["result"]
    assert result["outcome"] == "unresolved"
    assert result["leading"] is None
    assert "Only one stance was offered" in result["unresolved_reason"]
    assert one_stance.json()["side_effects"] == "none"

    weighed = await client.post(
        "/api/safe-platform/supervisor/conflicts/resolve",
        json={
            "subject": "Is the feed stale?",
            "positions": [
                {
                    "agent": "data-agent",
                    "stance": "stale",
                    "argument": "The feed stopped.",
                    "evidence": [
                        {"claim": "no ticks for 40m", "source": "metric:feed_lag", "quality": "measured"},
                        {"claim": "lag alert fired", "source": "alert:feed", "quality": "measured"},
                    ],
                },
                {
                    "agent": "ops-agent",
                    "stance": "fresh",
                    "argument": "A display artefact.",
                    "evidence": [{"claim": "dashboard cache", "source": "guess", "quality": "recalled"}],
                },
            ],
        },
    )
    assert weighed.status_code == 200, weighed.text
    outcome = weighed.json()["result"]
    assert outcome["outcome"] == "resolved"
    assert outcome["leading"] == "stale"
    assert outcome["weights"]["stale"] > outcome["weights"]["fresh"]
    # Every position is shown with what it rests on, weighted by source quality.
    by_stance = {position["stance"]: position for position in outcome["positions"]}
    assert [entry["quality"] for entry in by_stance["stale"]["evidence"]] == ["measured", "measured"]
    assert by_stance["fresh"]["evidence"][0]["weight"] < by_stance["stale"]["evidence"][0]["weight"]


@pytest.mark.asyncio
async def test_a_disagreement_needs_two_positions(client: httpx.AsyncClient) -> None:
    """One position dressed as a debate implies an opposing view was sought."""
    response = await client.post(
        "/api/safe-platform/supervisor/conflicts/resolve",
        json={
            "subject": "Is the feed stale?",
            "positions": [{"agent": "only", "stance": "stale", "argument": "It is.", "evidence": []}],
        },
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_an_upgrade_is_filed_as_a_change_that_needs_two_approvers(client: httpx.AsyncClient) -> None:
    """Proposing an upgrade installs nothing: it lands in the same queue as any
    other change, with a window and a rollback plan, and it takes two people."""
    filed = await client.post(
        "/api/safe-platform/upgrades/propose",
        json={
            "component": "data_layer",
            "target": "1.4.2",
            "compatibility_checks": ["schema forward-compatible", "no lock-file change"],
            "migration_plan": "Run the additive migration, then replay the last hour of feeds.",
        },
    )
    assert filed.status_code == 200, filed.text
    proposal = filed.json()["proposal"]
    assert proposal["kind"] == "upgrade"
    assert proposal["status"] == "pending"
    assert proposal["required_approvals"] == 2
    assert proposal["expires_at"] and proposal["created_by"] == OPERATOR
    assert "Compatibility checks and human approvals are required" in filed.json()["message"]

    queue = await client.get("/api/safe-platform/proposals")
    assert [row["id"] for row in queue.json()["items"]] == [proposal["id"]]

    # One approval is not enough, and the queue says who it is waiting on.
    first = await client.post(
        "/api/safe-platform/approvals",
        json={"proposal_id": proposal["id"], "decision": "approve", "reason": "Read the checks and the plan."},
    )
    assert first.status_code == 200, first.text
    assert first.json()["proposal"]["status"] == "pending"
    # One approval is recorded and the queue says who is still needed: a
    # versioned upgrade needs a superadmin among its approvers.
    assert first.json()["proposal"]["quorum_pending"] == "awaiting_superadmin_approval"

    incomplete = await client.post(
        "/api/safe-platform/upgrades/propose",
        json={"component": "data_layer", "target": "1.4.2", "compatibility_checks": [], "migration_plan": "short"},
    )
    assert incomplete.status_code == 422
