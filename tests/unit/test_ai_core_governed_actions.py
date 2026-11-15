from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.policy import roles as policy
from api.ai_core_actions import router
from api.auth import TokenPayload, get_current_user


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-admin", role="admin")
    return TestClient(app)


def test_review_task_lifecycle_persists_a_decision(monkeypatch):
    from ai.core import review_store

    review_store.reset_for_testing()
    monkeypatch.setattr(review_store, "db_get", lambda key: None)
    monkeypatch.setattr(review_store, "db_set", lambda key, value, changed_by: False)
    client = _client()

    created = client.post(
        "/api/ai-core/review-tasks",
        json={"title": "Review degraded detector", "rationale": "Calibration is unmeasured", "source": "AI Core"},
    )
    assert created.status_code == 201
    task = created.json()["task"]
    assert task["status"] == "open"

    decided = client.post(
        f"/api/ai-core/review-tasks/{task['id']}/decision",
        json={"decision": "deferred", "note": "Collect a calibration window"},
    )
    assert decided.status_code == 200
    assert decided.json()["task"]["status"] == "deferred"
    assert decided.json()["decision_record"]["actor_kind"] == "human"
    assert decided.json()["decision_record"]["refused"] is False
    assert decided.json()["durable"] is False


def test_unallowlisted_tool_is_refused_and_presence_is_explicit():
    client = _client()
    denied = client.post("/api/ai-core/tools/shell")
    assert denied.status_code == 403
    presence = client.get("/api/ai-core/presence-capabilities")
    assert presence.status_code == 200
    body = presence.json()
    assert body["speech"]["auto_start"] is False
    assert body["haptics"]["opt_in"] is True
    assert body["avatar"]["biometric_likeness"] is False


def test_policy_rows_cover_governed_action_endpoints():
    for name in (
        "generate_explanation",
        "list_review_tasks",
        "create_review_task",
        "decide_review_task",
        "execute_safe_tool",
        "presence_capabilities",
        "create_task",
        "list_tasks",
        "get_task",
        "stream_task",
        "cancel_task",
    ):
        assert policy.capability_for(name) is not None
