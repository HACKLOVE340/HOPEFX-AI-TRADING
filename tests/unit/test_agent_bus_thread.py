# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The agent bus keeps a thread a person can read, scoped per operator.

BOPS row 6's second half. The bus documented that "nothing records that the
handoff happened" as the reason the bus exists at all; it then recorded the
handoff only in the subscribers' own state, so the UI half had nothing to read.

The tests that matter here are the refusals and the scope, not the happy path:
a thread that leaks across operators is the P0 shape this repository already hit
once in `ai/jobs/runner.py`, and a ring that records a rejected message would
show a handoff that never happened.
"""

from __future__ import annotations

from typing import Any

import pytest

from ai.bus.agent_bus import AgentBus, reset_for_testing
from ai.hub.contracts import AgentMessage


def _message(**overrides) -> AgentMessage:
    fields = {
        "task_id": "task-1",
        "sender": "risk_compliance",
        "recipient": "markets_execution",
        "confidence": 0.7,
        "evidence": ("audit:call-9",),
        "recommended_action": "reduce exposure",
    }
    fields.update(overrides)
    return AgentMessage(**fields)


@pytest.fixture(autouse=True)
def _clean_bus():
    reset_for_testing()
    yield
    reset_for_testing()


def test_a_published_message_appears_in_the_thread():
    bus = AgentBus()
    bus.publish(_message(), operator="operator-a")

    rows = bus.thread(operator="operator-a")
    assert len(rows) == 1
    row = rows[0]
    assert row["sender"] == "risk_compliance"
    assert row["recipient"] == "markets_execution"
    assert row["evidence"] == ["audit:call-9"]
    assert row["task_id"] == "task-1"
    assert row["status"] == "queued"


def test_the_thread_is_scoped_by_operator():
    """Operator first, like the subscriptions: a lookup that forgets it finds nothing."""
    bus = AgentBus()
    bus.publish(_message(), operator="operator-a")

    assert bus.thread(operator="operator-a")
    assert bus.thread(operator="operator-b") == []


def test_an_empty_thread_is_an_answer_not_a_failure():
    assert AgentBus().thread(operator="operator-a") == []


def test_an_operator_is_required_for_the_read_too():
    with pytest.raises(ValueError, match="operator"):
        AgentBus().thread(operator="  ")


def test_a_non_positive_limit_is_refused():
    with pytest.raises(ValueError, match="positive"):
        AgentBus().thread(operator="operator-a", limit=0)


def test_only_the_last_limit_rows_are_returned_oldest_first():
    bus = AgentBus()
    for i in range(5):
        bus.publish(_message(task_id=f"task-{i}"), operator="operator-a")

    rows = bus.thread(operator="operator-a", limit=2)
    assert [row["task_id"] for row in rows] == ["task-3", "task-4"]


def test_an_expired_message_is_not_recorded_as_a_handoff():
    """A rejected publish delivered nothing; showing it would invent a handoff."""
    message = _message(timestamp=1.0, expires_at=2.0)
    bus = AgentBus()
    delivery = bus.publish(message, operator="operator-a")

    assert delivery.accepted is False
    assert bus.thread(operator="operator-a") == []


def test_the_row_says_how_many_subscribers_actually_received_it():
    """`delivered` is a measurement, so a silent bus is visible as 0 not absent."""
    bus = AgentBus()
    bus.publish(_message(), operator="operator-a")
    assert bus.thread(operator="operator-a")[0]["delivered"] == 0

    seen: list[AgentMessage] = []
    bus.subscribe("markets_execution", subscriber="spy", operator="operator-a", callback=seen.append)
    bus.publish(_message(), operator="operator-a")
    assert bus.thread(operator="operator-a")[-1]["delivered"] == 1


def test_a_failing_subscriber_is_listed_and_not_counted():
    bus = AgentBus()

    def boom(_message: AgentMessage) -> None:
        raise RuntimeError("subscriber on fire")

    bus.subscribe("markets_execution", subscriber="boom", operator="operator-a", callback=boom)
    bus.publish(_message(), operator="operator-a")
    row = bus.thread(operator="operator-a")[0]
    assert row["delivered"] == 0
    assert row["failed"] == ["boom"]


def test_a_message_received_from_another_worker_joins_the_thread():
    """The conversation is the thread, not this process's half of it."""
    bus = AgentBus()
    payload = {"type": "agent_message", **_message().as_dict()}
    bus.deliver_remote(payload, operator="operator-a")

    rows = bus.thread(operator="operator-a")
    assert len(rows) == 1
    assert rows[0]["sender"] == "risk_compliance"
    assert "another worker" in rows[0]["fanout"]


def test_the_ring_is_bounded():
    """Bounded on purpose: an operator's traffic must not grow the process."""
    from ai.bus.agent_bus import THREAD_LIMIT

    bus = AgentBus()
    for i in range(THREAD_LIMIT + 5):
        bus.publish(_message(task_id=f"task-{i}"), operator="operator-a")

    rows = bus.thread(operator="operator-a", limit=THREAD_LIMIT)
    assert len(rows) == THREAD_LIMIT
    assert rows[-1]["task_id"] == f"task-{THREAD_LIMIT + 4}"


# ── the read surface ────────────────────────────────────────────────────────


def _client(role: str = "admin"):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.ai_core_thread import router
    from api.auth import require_role

    app = FastAPI()
    app.include_router(router)

    class _Token:
        sub = "operator-a"
        role = "admin"

    def _dep() -> Any:
        return _Token()

    app.dependency_overrides[require_role("admin")] = _dep
    return TestClient(app)


def test_the_route_returns_this_operators_thread():
    from ai.bus.agent_bus import get_agent_bus

    get_agent_bus().publish(_message(), operator="operator-a")
    body = _client().get("/api/ai-core/agent-thread").json()

    assert body["operator"] == "operator-a"
    assert body["count"] == 1
    assert body["messages"][0]["sender"] == "risk_compliance"
    assert body["scope"] == "in-process"


def test_the_route_says_an_empty_thread_is_empty_rather_than_broken():
    body = _client().get("/api/ai-core/agent-thread").json()
    assert body == {"operator": "operator-a", "limit": 50, "scope": "in-process", "count": 0, "messages": []}


def test_the_route_refuses_a_limit_above_the_ring():
    from ai.bus.agent_bus import THREAD_LIMIT

    response = _client().get("/api/ai-core/agent-thread", params={"limit": THREAD_LIMIT + 1})
    assert response.status_code == 422
