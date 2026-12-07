"""POST /api/chat/stream: the NDJSON stream, offline and online.

The streaming endpoint is the one the UI uses for live answers. Its contract:
every chunk arrives as one JSON line, a terminal `done` line carries the mode,
and a model that fails before producing anything falls back to the platform's
own reference answer, labelled as offline, never presented as a model answer.

The model, the routing decision and the memory writes are replaced here. The
stream mechanics, the fallback labelling and the line format are not.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user


@pytest.fixture()
def client():
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="stream-user")
    return TestClient(app, raise_server_exceptions=False)


def _lines(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


@pytest.fixture(autouse=True)
def _no_memory_writes(monkeypatch):
    """Keep the stream off the real memory store; the writes are not under test here."""
    monkeypatch.setattr("ai.memory.conversation.try_remember_user_message", lambda **_: None)
    monkeypatch.setattr("ai.memory.conversation.try_remember_assistant_reply", lambda **_: None)
    monkeypatch.setattr("ai.memory.tiers.end_turn", lambda *_a, **_k: None)
    monkeypatch.setattr("ai.assistant.workbench.conversation_message", lambda message, *_a, **_k: message)


def test_feedback_links_to_exact_output_for_authenticated_tenant(client):
    output_event_id = "00000000-0000-4000-8000-000000000001"
    with patch("ai.assistant.service.record_component_experience_feedback", return_value="feedback-event") as record:
        response = client.post(
            "/api/chat/feedback",
            json={"output_event_id": output_event_id, "label": "helpful"},
        )

    assert response.status_code == 200
    assert response.json() == {"recorded": True, "feedback_event_id": "feedback-event"}
    record.assert_called_once_with(
        tenant_id="stream-user",
        output_event_id=output_event_id,
        label="helpful",
    )


def test_feedback_does_not_disclose_another_tenant_or_missing_output(client):
    from ai.learning.experience_store import ExperienceValidationError

    with patch(
        "ai.assistant.service.record_component_experience_feedback",
        side_effect=ExperienceValidationError("output event is not available"),
    ):
        response = client.post(
            "/api/chat/feedback",
            json={
                "output_event_id": "00000000-0000-4000-8000-000000000002",
                "label": "needs_correction",
            },
        )

    assert response.status_code == 404
    assert response.json()["detail"] == "Assistant answer was not found in this account."


def test_offline_stream_when_no_model_can_answer(client):
    status = {"detail": "No AI key configured."}
    with (
        patch("ai.assistant.routing.can_answer", return_value=False),
        patch("ai.assistant.routing.routing_status", return_value=status),
        patch("ai.assistant.routing.NO_MODEL_HELP", "Add a key in Settings."),
    ):
        r = client.post("/api/chat/stream", json={"message": "what is my drawdown?"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-ndjson")
    lines = _lines(r)
    # The first frame says where the turn is saved before any work is done
    # (docs/ai/CHAT_CONTRACT.md); no "working" frame when no model is asked.
    assert [line["type"] for line in lines] == ["status", "delta", "done"]
    assert lines[0]["state"] == "accepted"
    done = lines[-1]
    assert done["mode"] == "offline"
    assert done["grounded"] is True
    assert done["notice"] == "No AI key configured."
    assert done["tools"] == []
    assert done["session_id"] == "stream-user"


def test_online_stream_forwards_deltas_then_a_model_done_line(client):
    async def fake_converse(agent, message, images, *, caller, emit, extra_context=None):
        await emit("Hel")
        await emit("lo")
        return SimpleNamespace(
            text="Hello",
            mode="model",
            provider="test-provider",
            model="test-model",
            grounded=True,
            notice=None,
            images_seen=None,
            tools=["get_positions"],
        )

    with (
        patch("ai.assistant.routing.can_answer", return_value=True),
        patch("api.chat._get_agent", return_value=(object(), "stream-user")),
        patch("ai.assistant.service.converse_stream", fake_converse),
    ):
        r = client.post("/api/chat/stream", json={"message": "hi", "session_id": "s1"})
    lines = _lines(r)
    deltas = [line["text"] for line in lines if line["type"] == "delta"]
    assert "".join(deltas) == "Hello"
    done = lines[-1]
    assert done["type"] == "done"
    assert done["response"] == "Hello"
    assert done["mode"] == "model"
    assert done["provider"] == "test-provider"
    assert done["tools"] == ["get_positions"]


def test_a_model_that_fails_before_speaking_falls_back_to_the_offline_reference(client):
    async def failing_converse(agent, message, images, *, caller, emit, extra_context=None):
        raise RuntimeError("upstream 500")

    with (
        patch("ai.assistant.routing.can_answer", return_value=True),
        patch("api.chat._get_agent", return_value=(object(), "stream-user")),
        patch("ai.assistant.service.converse_stream", failing_converse),
        patch("api.brain._keyless_chat_reply", return_value="platform reference answer"),
    ):
        r = client.post("/api/chat/stream", json={"message": "hi"})
    lines = _lines(r)
    done = lines[-1]
    assert done["type"] == "done"
    assert done["mode"] == "offline"
    assert done["response"] == "platform reference answer"
    # Labelled honestly: the model failed, the reference answered.
    assert "failed to answer" in done["notice"]


def test_a_model_that_fails_after_speaking_reports_a_partial_error(client):
    async def partial_converse(agent, message, images, *, caller, emit, extra_context=None):
        await emit("Partly")
        raise RuntimeError("connection reset")

    with (
        patch("ai.assistant.routing.can_answer", return_value=True),
        patch("api.chat._get_agent", return_value=(object(), "stream-user")),
        patch("ai.assistant.service.converse_stream", partial_converse),
    ):
        r = client.post("/api/chat/stream", json={"message": "hi"})
    lines = _lines(r)
    assert lines[-1]["type"] == "error"
    assert lines[-1]["partial"] is True
    assert "stopped before it completed" in lines[-1]["message"]


def test_stream_rejects_an_empty_message(client):
    r = client.post("/api/chat/stream", json={"message": ""})
    assert r.status_code == 422


def test_stream_rejects_an_oversized_session_id(client):
    r = client.post("/api/chat/stream", json={"message": "hello", "session_id": "s" * 129})
    assert r.status_code == 422
