"""A supervisor task cannot be approved by the admin who created it.

`api/safe_agent_platform.py::approve_supervisor_task` loaded the task with
`created_by=user.sub`, so the only person who could ever approve a task was its
creator: separation of duties was impossible by construction, with an `admin`
role, no fresh 2FA and no `self_approved` marker. The owner's self-approval path
(`docs/security/OWNER_SELF_APPROVAL.md`: superadmin + fresh TOTP + marker) is a
design that is not implemented, so there is nothing to reuse: self-approval is
refused outright, and a different admin approves.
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


async def _planned_task(client: httpx.AsyncClient) -> str:
    _as(client, CREATOR)
    created = await client.post("/api/safe-platform/supervisor/tasks", json={"prompt": "Review the batch"})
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


@pytest.mark.asyncio
async def test_the_creator_cannot_approve_their_own_task(client: httpx.AsyncClient) -> None:
    task_id = await _planned_task(client)
    _as(client, CREATOR)

    response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={})

    assert response.status_code == 403, response.text
    assert "approve" in response.json()["detail"].lower()
    task = _stored(task_id)
    assert task["status"] == "awaiting_human_review"
    assert "approved_by" not in task


@pytest.mark.asyncio
async def test_a_superadmin_creator_is_refused_too(client: httpx.AsyncClient) -> None:
    """No self-approval path exists yet, so the role does not unlock one."""
    task_id = await _planned_task(client)
    _as(client, CREATOR, "superadmin")

    response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={})

    assert response.status_code == 403, response.text
    assert _stored(task_id)["status"] == "awaiting_human_review"


@pytest.mark.asyncio
async def test_a_different_admin_approves(client: httpx.AsyncClient) -> None:
    task_id = await _planned_task(client)
    _as(client, REVIEWER)
    review = await client.get(f"/api/safe-platform/supervisor/reviews/{task_id}")
    assert review.status_code == 200, review.text

    response = await client.post(
        f"/api/safe-platform/supervisor/tasks/{task_id}/approve",
        json={"approval_digest": review.json()["approval_digest"]},
    )

    assert response.status_code == 200, response.text
    task = response.json()["task"]
    assert task is not None
    assert task["status"] == "approved_for_restricted_execution"
    assert task["approved_by"] == REVIEWER
    assert task["created_by"] == CREATOR
    assert task["events"][-1] == {"type": "human_approval", "actor": REVIEWER}


@pytest.mark.asyncio
async def test_a_task_with_no_recorded_creator_is_refused(client: httpx.AsyncClient) -> None:
    """Separation cannot be checked without a creator, so it fails closed."""
    from api.state_store import safe_platform_state

    task_id = await _planned_task(client)
    safe_platform_state.update_task(task_id, {"created_by": ""}, "pytest")
    _as(client, REVIEWER)

    response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={})

    assert response.status_code == 403, response.text
    assert _stored(task_id)["status"] == "awaiting_human_review"


@pytest.mark.asyncio
async def test_the_plan_author_cannot_approve_it(client: httpx.AsyncClient) -> None:
    """A plan whose author is the would-be approver is refused even if the task's
    creator is someone else."""
    from api.state_store import safe_platform_state

    task_id = await _planned_task(client)
    task = _stored(task_id)
    plan = dict(task["plan"], created_by=REVIEWER)
    safe_platform_state.update_task(task_id, {"plan": plan}, "pytest")
    _as(client, REVIEWER)

    response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json={})

    assert response.status_code == 403, response.text


@pytest.mark.asyncio
async def test_an_unknown_task_is_still_404(client: httpx.AsyncClient) -> None:
    _as(client, REVIEWER)
    response = await client.post("/api/safe-platform/supervisor/tasks/task_nope/approve", json={})
    assert response.status_code == 404
