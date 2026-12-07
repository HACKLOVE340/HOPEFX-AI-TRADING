"""The second admin can read what they are asked to approve, and approves that.

Supervisor-task list and get are creator-only, so the admin who must approve a
task (`test_supervisor_task_approval_needs_a_second_person.py`) could not see
its prompt, plan or delegation, nor even find its id: the approval was blind.

`GET /supervisor/reviews` lists the tasks the caller may approve, and
`GET /supervisor/reviews/{task_id}` returns one. Each shows the approval
subject (prompt, plan, delegation) and its digest, and nothing else from the
task: no events (they carry research evidence) and no execution results. The
creator and the plan's author are refused, exactly as approve refuses them.

Approve then requires the digest the reviewer was shown, so a delegation or
plan swapped between the review and the approval is refused rather than
approved unseen.
"""

from __future__ import annotations

import types
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

import api.safe_agent_platform as sp

pytestmark = pytest.mark.unit

CREATOR = "operator-1"
REVIEWER = "operator-2"
REVIEWS = "/api/safe-platform/supervisor/reviews"


def _user(sub: str, role: str = "admin") -> Any:
    return types.SimpleNamespace(sub=sub, role=role, totp_verified=True)


@pytest.fixture(autouse=True)
def _clean_state(safe_platform_store) -> Any:
    yield


@pytest.fixture(autouse=True)
def _rate_limit_has_its_own_suite(monkeypatch: pytest.MonkeyPatch) -> None:
    from rate_limiting import advanced

    async def _allowed(*_args: Any, **_kwargs: Any) -> bool:
        return True

    monkeypatch.setattr(advanced, "is_allowed", _allowed)


@pytest_asyncio.fixture
async def client() -> Any:
    app = FastAPI()
    app.include_router(sp.router)
    app.dependency_overrides[sp._admin] = lambda: _user(CREATOR)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://platform") as http:
        http.app = app  # type: ignore[attr-defined]
        yield http


def _as(client: httpx.AsyncClient, sub: str, role: str = "admin") -> None:
    client.app.dependency_overrides[sp._admin] = lambda: _user(sub, role)  # type: ignore[attr-defined]


async def _delegate(client: httpx.AsyncClient, task_id: str, agents: list[str]) -> None:
    _as(client, CREATOR)
    response = await client.post(
        "/api/safe-platform/supervisor/tasks/delegate",
        json={"task_id": task_id, "agent_ids": agents, "rationale": "specialist review"},
    )
    assert response.status_code == 200, response.text


async def _planned_task(client: httpx.AsyncClient, prompt: str = "Review the batch") -> str:
    _as(client, CREATOR)
    created = await client.post("/api/safe-platform/supervisor/tasks", json={"prompt": prompt})
    assert created.status_code == 200, created.text
    task_id = created.json()["task"]["id"]
    planned = await client.post(
        "/api/safe-platform/supervisor/tasks/plan",
        json={
            "task_id": task_id,
            "plan_summary": "Inspect and report",
            "steps": ["Read", "Report"],
            "tools": ["assistant.platform_status"],
            "external_sources": [],
            "requires_approval": True,
        },
    )
    assert planned.status_code == 200, planned.text
    return task_id


def _stored(task_id: str) -> dict[str, Any]:
    from api.state_store import safe_platform_state

    task = safe_platform_state.get_task(task_id)
    assert task is not None
    return task


# ── the reviewer can see the subject ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_second_admin_can_find_and_read_the_task_to_approve(client: httpx.AsyncClient) -> None:
    task_id = await _planned_task(client)
    await _delegate(client, task_id, ["research"])
    _as(client, REVIEWER)

    queue = await client.get(REVIEWS)
    one = await client.get(f"{REVIEWS}/{task_id}")

    assert queue.status_code == 200, queue.text
    assert [item["task_id"] for item in queue.json()["items"]] == [task_id]
    assert one.status_code == 200, one.text
    review = one.json()
    stored = _stored(task_id)
    assert review["prompt"] == "Review the batch"
    assert review["plan"] == stored["plan"]
    assert review["delegation"] == stored["delegation"]
    assert [agent["id"] for agent in review["delegation"]["agents"]] == ["research"]
    assert review["created_by"] == CREATOR
    assert review["approval_digest"] == sp._approval_digest(stored)
    assert queue.json()["items"][0] == review


@pytest.mark.asyncio
async def test_the_review_shows_the_subject_and_nothing_else(client: httpx.AsyncClient) -> None:
    """Events can carry research evidence and are the creator's; the reviewer
    gets the approval subject and the identifiers needed to decide."""
    task_id = await _planned_task(client)
    _as(client, REVIEWER)

    review = (await client.get(f"{REVIEWS}/{task_id}")).json()

    assert set(review) == {
        "task_id",
        "status",
        "created_by",
        "created_at",
        "prompt",
        "plan",
        "delegation",
        "approval_digest",
    }
    assert review["delegation"] is None


# ── who may not see it ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_the_creator_is_not_offered_their_own_task(client: httpx.AsyncClient) -> None:
    task_id = await _planned_task(client)
    _as(client, CREATOR, "superadmin")

    queue = await client.get(REVIEWS)
    one = await client.get(f"{REVIEWS}/{task_id}")

    assert queue.json()["items"] == []
    assert one.status_code == 403, one.text


@pytest.mark.asyncio
async def test_the_plan_author_is_not_offered_it(client: httpx.AsyncClient) -> None:
    from api.state_store import safe_platform_state

    task_id = await _planned_task(client)
    plan = dict(_stored(task_id)["plan"], created_by=REVIEWER)
    safe_platform_state.update_task(task_id, {"plan": plan}, "pytest")
    _as(client, REVIEWER)

    assert (await client.get(REVIEWS)).json()["items"] == []
    assert (await client.get(f"{REVIEWS}/{task_id}")).status_code == 403


@pytest.mark.asyncio
async def test_a_task_with_no_recorded_creator_is_not_offered(client: httpx.AsyncClient) -> None:
    from api.state_store import safe_platform_state

    task_id = await _planned_task(client)
    safe_platform_state.update_task(task_id, {"created_by": ""}, "pytest")
    _as(client, REVIEWER)

    assert (await client.get(REVIEWS)).json()["items"] == []
    assert (await client.get(f"{REVIEWS}/{task_id}")).status_code == 403


@pytest.mark.asyncio
async def test_only_tasks_awaiting_review_are_readable(client: httpx.AsyncClient) -> None:
    """An unplanned, approved or executed task is not a review, so its prompt is
    not shown to anyone but its creator."""
    _as(client, CREATOR)
    created = await client.post("/api/safe-platform/supervisor/tasks", json={"prompt": "Never planned"})
    unplanned = created.json()["task"]["id"]
    _as(client, REVIEWER)

    assert (await client.get(REVIEWS)).json()["items"] == []
    assert (await client.get(f"{REVIEWS}/{unplanned}")).status_code == 409
    assert (await client.get(f"{REVIEWS}/task_nope")).status_code == 404


@pytest.mark.asyncio
async def test_the_routes_keep_the_admin_dependency() -> None:
    """No authz dependency was weakened: both read routes sit behind `_admin`."""
    found = []
    for route in sp.router.routes:
        if getattr(route, "path", "").startswith("/api/safe-platform/supervisor/reviews"):
            calls = {dep.call for dep in route.dependant.dependencies}
            assert sp._admin in calls, route.path
            found.append(route.path)
    # An empty loop would pass vacuously; both routes must exist to be checked.
    assert sorted(found) == [
        "/api/safe-platform/supervisor/reviews",
        "/api/safe-platform/supervisor/reviews/{task_id}",
    ]


# ── approve binds to what was reviewed ────────────────────────────────────────


@pytest.mark.asyncio
async def test_approve_records_the_digest_the_reviewer_was_shown(client: httpx.AsyncClient) -> None:
    task_id = await _planned_task(client)
    await _delegate(client, task_id, ["research"])
    _as(client, REVIEWER)
    digest = (await client.get(f"{REVIEWS}/{task_id}")).json()["approval_digest"]

    response = await client.post(
        f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={"approval_digest": digest}
    )

    assert response.status_code == 200, response.text
    assert _stored(task_id)["approval_digest"] == digest


@pytest.mark.asyncio
async def test_a_delegation_swapped_after_review_is_not_approved(client: httpx.AsyncClient) -> None:
    task_id = await _planned_task(client)
    await _delegate(client, task_id, ["research"])
    _as(client, REVIEWER)
    digest = (await client.get(f"{REVIEWS}/{task_id}")).json()["approval_digest"]

    await _delegate(client, task_id, ["repair"])
    _as(client, REVIEWER)
    response = await client.post(
        f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={"approval_digest": digest}
    )

    assert response.status_code == 409, response.text
    assert "review" in response.json()["detail"].lower()
    task = _stored(task_id)
    assert task["status"] == "awaiting_human_review"
    assert "approved_by" not in task


@pytest.mark.asyncio
async def test_an_approval_without_the_reviewed_digest_is_refused(client: httpx.AsyncClient) -> None:
    task_id = await _planned_task(client)
    _as(client, REVIEWER)

    response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={})

    assert response.status_code == 422, response.text
    assert "reviews" in response.json()["detail"]
    assert _stored(task_id)["status"] == "awaiting_human_review"
