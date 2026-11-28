# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A cheap role must be deliberate, and operator tasks must stay private."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.gateway.task_routing import select_generation_role


def test_auto_role_stays_on_reasoning_for_consequential_or_unknown_tasks():
    assert select_generation_role("auto", "Rewrite this paragraph") == "fast"
    assert select_generation_role("auto", "Rewrite this trade risk report") == "reasoning"
    assert select_generation_role("auto", "Should I execute this XAUUSD position?") == "reasoning"
    assert select_generation_role("auto", "Explain this evidence") == "reasoning"
    assert select_generation_role("fast", "Explain this evidence") == "fast"
    with pytest.raises(ValueError):
        select_generation_role("unknown", "Rewrite this paragraph")


# Tasks live in api.state_store.SafePlatformState (97108ffcf), not in a
# module-level `_TASKS` list. `safe_platform_store` (tests/unit/conftest.py)
# replaces only the config store underneath it, so the ownership filter under
# test is the production one in `SafePlatformState.get_task(created_by=...)`.


@pytest.mark.asyncio
async def test_supervisor_task_list_is_scoped_to_the_creator(safe_platform_store):
    import api.safe_agent_platform as platform
    from api.state_store import SafePlatformState

    stored = [
        {"id": "alice-task", "created_by": "alice", "prompt": "private A"},
        {"id": "bob-task", "created_by": "bob", "prompt": "private B"},
        {"id": "legacy-task", "prompt": "owner unknown"},
    ]
    safe_platform_store[SafePlatformState.KEY_TASKS] = stored
    alice = await platform.list_supervisor_tasks(user=SimpleNamespace(sub="alice"))
    bob = await platform.list_supervisor_tasks(user=SimpleNamespace(sub="bob"))
    assert [task["id"] for task in alice["items"]] == ["alice-task"]
    assert [task["id"] for task in bob["items"]] == ["bob-task"]
    # Returned items are copies: editing the response cannot edit the store.
    alice["items"][0]["prompt"] = "changed"
    assert stored[0]["prompt"] == "private A"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "route",
    [
        "cancel_supervisor_task",
        "plan_supervisor_task",
        "approve_supervisor_task",
        "delegate_supervisor_task",
        "request_external_research",
        "execute_supervisor_task",
    ],
)
async def test_supervisor_mutations_refuse_foreign_tasks(monkeypatch, safe_platform_store, route):
    from unittest.mock import AsyncMock

    from fastapi import HTTPException

    import api.safe_agent_platform as platform
    from api.state_store import SafePlatformState

    task = {"id": "private", "created_by": "bob", "status": "awaiting_plan"}
    safe_platform_store[SafePlatformState.KEY_TASKS] = [task]
    budget = AsyncMock()
    monkeypatch.setattr(platform, "_enforce_rate_limit", AsyncMock())
    monkeypatch.setattr(platform, "_consume_research_budget", budget)
    argument = (
        "private"
        if route in {"cancel_supervisor_task", "approve_supervisor_task"}
        else SimpleNamespace(task_id="private")
    )
    with pytest.raises(HTTPException) as failure:
        await getattr(platform, route)(argument, user=SimpleNamespace(sub="alice"))
    # Approval is the one step that must be a DIFFERENT person than the creator
    # (test_supervisor_task_approval_needs_a_second_person.py), so it is not
    # creator-scoped: it reaches bob's task and refuses it because there is no
    # plan to review. Every other mutation stays invisible to a non-creator.
    expected = 409 if route == "approve_supervisor_task" else 404
    assert failure.value.status_code == expected
    assert safe_platform_store[SafePlatformState.KEY_TASKS] == [
        {"id": "private", "created_by": "bob", "status": "awaiting_plan"}
    ]
    budget.assert_not_awaited()
