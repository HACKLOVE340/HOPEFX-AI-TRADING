"""An approval covers what will run: the prompt, the plan AND the delegation.

`approve_supervisor_task` recorded a bare status flip. After a second admin
approved, the creator could still `POST /supervisor/tasks/delegate` and attach
different specialist agents; the task stayed `approved_for_restricted_execution`
and `execute_supervisor_task` dispatched whatever delegation was present at
execution time. The approval covered the plan the reviewer saw, not the agents
that ran.

The approval now records a digest of the approval subject (prompt + plan +
delegation) and execution recomputes it from the same record it dispatches
from: a missing or different digest is refused with 409 before anything runs.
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
EXECUTE = "/api/safe-platform/supervisor/tasks/execute"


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


class _Dispatch:
    """Stands in for both execution paths and records what reached them."""

    def __init__(self) -> None:
        self.nucleus_prompts: list[str] = []
        self.read_only_calls: list[dict[str, Any]] = []


@pytest.fixture
def dispatch(monkeypatch: pytest.MonkeyPatch) -> _Dispatch:
    seen = _Dispatch()

    class _Nucleus:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def execute(self, prompt: str, **_kwargs: Any) -> dict[str, Any]:
            seen.nucleus_prompts.append(prompt)
            return {"status": "completed", "agents_dispatched": 1, "synthesis": "ok", "cost": 0.0}

    class _Workspace:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

    async def _read_only(**kwargs: Any) -> dict[str, Any]:
        seen.read_only_calls.append(kwargs)
        return {
            "results": {"complete": True},
            "errors": {},
            "tracking": {},
            "plan": {"graph": {}},
            "deadline_s": kwargs.get("deadline_s"),
            "elapsed_s": 0.0,
        }

    from ai.agent import runtime
    from ai.nucleus import planner
    from ai.workspace import store

    monkeypatch.setattr(planner, "CentralNucleus", _Nucleus)
    monkeypatch.setattr(store, "WorkspaceStore", _Workspace)
    monkeypatch.setattr(runtime, "execute_read_only", _read_only)
    return seen


@pytest_asyncio.fixture
async def client() -> Any:
    app = FastAPI()
    app.include_router(sp.router)
    app.dependency_overrides[sp._admin] = lambda: _user(CREATOR)
    app.dependency_overrides[sp._superadmin_2fa] = lambda: _user(CREATOR, "superadmin")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://platform") as http:
        http.app = app  # type: ignore[attr-defined]
        yield http


def _as(client: httpx.AsyncClient, sub: str) -> None:
    client.app.dependency_overrides[sp._admin] = lambda: _user(sub)  # type: ignore[attr-defined]


async def _delegate(client: httpx.AsyncClient, task_id: str, agents: list[str]) -> None:
    _as(client, CREATOR)
    response = await client.post(
        "/api/safe-platform/supervisor/tasks/delegate",
        json={"task_id": task_id, "agent_ids": agents, "rationale": "specialist review"},
    )
    assert response.status_code == 200, response.text


async def _planned_task(client: httpx.AsyncClient, *, agents: list[str] | None = None) -> str:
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
    if agents:
        await _delegate(client, task_id, agents)
    return task_id


async def _approve(client: httpx.AsyncClient, task_id: str) -> httpx.Response:
    """Approve as the second admin, presenting what the review route showed."""
    _as(client, REVIEWER)
    body: dict[str, Any] = {}
    review = await client.get(f"/api/safe-platform/supervisor/reviews/{task_id}")
    if review.status_code == 200:
        body = {"approval_digest": review.json()["approval_digest"]}
    response = await client.post(f"/api/safe-platform/supervisor/tasks/{task_id}/approve", json=body)
    _as(client, CREATOR)
    return response


async def _execute(client: httpx.AsyncClient, task_id: str) -> httpx.Response:
    return await client.post(
        EXECUTE, json={"task_id": task_id, "confirmation": "EXECUTE APPROVED PLAN", "mode": "dry_run"}
    )


def _stored(task_id: str) -> dict[str, Any]:
    from api.state_store import safe_platform_state

    task = safe_platform_state.get_task(task_id)
    assert task is not None
    return task


# ── positive controls: an unchanged approval still executes ──────────────────


@pytest.mark.asyncio
async def test_an_unchanged_delegated_task_executes(client: httpx.AsyncClient, dispatch: _Dispatch) -> None:
    """Without this, a digest that never matched would pass every refusal test."""
    task_id = await _planned_task(client, agents=["research"])
    assert (await _approve(client, task_id)).status_code == 200

    response = await _execute(client, task_id)

    assert response.status_code == 200, response.text
    assert len(dispatch.nucleus_prompts) == 1
    assert dispatch.nucleus_prompts[0].startswith("[research")


@pytest.mark.asyncio
async def test_an_unchanged_tool_only_task_executes(client: httpx.AsyncClient, dispatch: _Dispatch) -> None:
    task_id = await _planned_task(client)
    assert (await _approve(client, task_id)).status_code == 200

    response = await _execute(client, task_id)

    assert response.status_code == 200, response.text
    assert len(dispatch.read_only_calls) == 1
    assert dispatch.read_only_calls[0]["tools"] == ["assistant.platform_status"]


# ── the defect: delegation changed after approval ─────────────────────────────


@pytest.mark.asyncio
async def test_agents_swapped_after_approval_do_not_run(client: httpx.AsyncClient, dispatch: _Dispatch) -> None:
    task_id = await _planned_task(client, agents=["research"])
    assert (await _approve(client, task_id)).status_code == 200

    await _delegate(client, task_id, ["repair", "communications"])
    response = await _execute(client, task_id)

    assert response.status_code == 409, response.text
    assert "approv" in response.json()["detail"].lower()
    assert dispatch.nucleus_prompts == []
    assert dispatch.read_only_calls == []
    assert _stored(task_id)["status"] == "approved_for_restricted_execution"
    assert "last_execution" not in _stored(task_id)


@pytest.mark.asyncio
async def test_a_delegation_added_to_a_tool_only_approval_does_not_run(
    client: httpx.AsyncClient, dispatch: _Dispatch
) -> None:
    """The reviewer approved a tool-only plan; agents attached afterwards would
    switch execution onto the nucleus path the reviewer never saw."""
    task_id = await _planned_task(client)
    assert (await _approve(client, task_id)).status_code == 200

    await _delegate(client, task_id, ["repair"])
    response = await _execute(client, task_id)

    assert response.status_code == 409, response.text
    assert dispatch.nucleus_prompts == []
    assert dispatch.read_only_calls == []


@pytest.mark.asyncio
async def test_a_plan_edited_in_the_store_after_approval_does_not_run(
    client: httpx.AsyncClient, dispatch: _Dispatch
) -> None:
    """The digest covers the plan too, whatever path changed it."""
    from api.state_store import safe_platform_state

    task_id = await _planned_task(client)
    assert (await _approve(client, task_id)).status_code == 200
    plan = dict(_stored(task_id)["plan"], tools=["assistant.platform_status", "repair.apply_patch"])
    safe_platform_state.update_task(task_id, {"plan": plan}, "pytest")

    response = await _execute(client, task_id)

    assert response.status_code == 409, response.text
    assert dispatch.read_only_calls == []


@pytest.mark.asyncio
async def test_an_approval_with_no_recorded_digest_fails_closed(client: httpx.AsyncClient, dispatch: _Dispatch) -> None:
    """A task approved before the digest existed cannot be shown to cover what
    runs now, so it must be re-approved."""
    from api.state_store import safe_platform_state

    task_id = await _planned_task(client)
    assert (await _approve(client, task_id)).status_code == 200
    safe_platform_state.update_task(task_id, {"approval_digest": None}, "pytest")

    response = await _execute(client, task_id)

    assert response.status_code == 409, response.text
    assert dispatch.read_only_calls == []


@pytest.mark.asyncio
async def test_re_planning_and_re_approval_recovers(client: httpx.AsyncClient, dispatch: _Dispatch) -> None:
    """The refusal names a way back: re-plan, have it approved again, execute."""
    task_id = await _planned_task(client, agents=["research"])
    assert (await _approve(client, task_id)).status_code == 200
    await _delegate(client, task_id, ["repair"])
    refused = await _execute(client, task_id)
    assert refused.status_code == 409
    assert "re-approv" in refused.json()["detail"].lower()

    replanned = await client.post(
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
    assert replanned.status_code == 200, replanned.text
    assert (await _approve(client, task_id)).status_code == 200

    response = await _execute(client, task_id)

    assert response.status_code == 200, response.text
    assert [p.split("—")[0].strip() for p in dispatch.nucleus_prompts] == ["[repair"]
