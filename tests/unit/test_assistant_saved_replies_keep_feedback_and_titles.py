"""Saved assistant replies keep their feedback id; a blank conversation is named by its first prompt.

Review findings on pull request 433:

* A restored reply could not be rated: feedback needs the reply's
  ``experience_event_id`` and the saved-message API did not carry it, so after
  a reload (or on another device) the feedback buttons were gone.
* A conversation created explicitly (``POST /api/chat/conversations`` with no
  title — "New conversation" and Clear do this) kept the default title for
  ever: the first turn never named it, so the saved list filled with
  indistinguishable "New conversation" rows.

The store is the real one on a SQLite file; the model is replaced.
"""

from __future__ import annotations

import json

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.auth import TokenPayload, get_current_user


@pytest.fixture()
def store_factory(tmp_path):
    from database.assistant_models import AssistantConversation, AssistantMessage

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'chat.db'}")
    AssistantConversation.__table__.create(engine)
    AssistantMessage.__table__.create(engine)

    def make():
        from ai.assistant.conversations import ConversationStore

        return ConversationStore(sessionmaker(bind=engine))

    return make


@pytest.fixture(autouse=True)
def _wire(monkeypatch, store_factory):
    from api import chat

    monkeypatch.setattr(chat, "_conversations", store_factory, raising=False)
    monkeypatch.setattr("ai.memory.conversation.try_remember_user_message", lambda **_: None)
    monkeypatch.setattr("ai.memory.conversation.try_remember_assistant_reply", lambda **_: None)
    monkeypatch.setattr("ai.memory.tiers.end_turn", lambda *_a, **_k: None)
    monkeypatch.setattr("ai.assistant.workbench.conversation_message", lambda message, *_a, **_k: message)
    monkeypatch.setattr("ai.assistant.service.record_component_experience_output", lambda **_: "evt-1")
    monkeypatch.setattr("ai.assistant.routing.can_answer", lambda *_a, **_k: False)
    monkeypatch.setattr("ai.assistant.routing.routing_status", lambda: {"detail": "No model."})
    chat._agents.clear()
    chat._agent_locks.clear()
    yield
    chat._agents.clear()
    chat._agent_locks.clear()


def _client(sub: str) -> TestClient:
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role="starter")
    return TestClient(app, raise_server_exceptions=False)


def _frames(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


# ── feedback ids ─────────────────────────────────────────────────────────────


def test_the_store_keeps_a_finished_replys_experience_event(store_factory):
    store = store_factory()
    conv = store.create(owner="alice", profile="trader", title="t")
    _u, reply_id = store.start_turn("alice", conv.conversation_id, "hi")
    # Not before the reply is finished, and never for another owner.
    assert store.attach_experience_event("alice", reply_id, "evt-early") is False
    store.finish_reply("alice", reply_id, text="Hello.", status="complete", mode="model")
    assert store.attach_experience_event("bob", reply_id, "evt-x") is False
    assert store.attach_experience_event("alice", reply_id, "evt-1") is True
    # Set once: a second event does not replace the first.
    assert store.attach_experience_event("alice", reply_id, "evt-2") is False
    last = store.messages("alice", conv.conversation_id)[-1]
    assert last.as_dict()["experience_event_id"] == "evt-1"
    assert store.messages("alice", conv.conversation_id)[0].as_dict()["experience_event_id"] is None


@pytest.mark.parametrize("route", ["/api/chat/stream", "/api/chat"])
def test_a_saved_reply_carries_its_feedback_id(route):
    alice = _client("alice")
    response = alice.post(route, json={"message": "hi"})
    body = _frames(response)[-1] if route.endswith("stream") else response.json()
    assert body["experience_event_id"] == "evt-1"
    conv = alice.get(f"/api/chat/conversations/{body['conversation_id']}").json()
    reply = conv["messages"][-1]
    assert reply["role"] == "assistant"
    assert reply["experience_event_id"] == "evt-1"


# ── titles ───────────────────────────────────────────────────────────────────


def test_a_blank_conversation_is_named_by_its_first_prompt(store_factory):
    store = store_factory()
    blank = store.create(owner="alice", profile="trader", title="")
    assert blank.title == "New conversation"
    store.start_turn("alice", blank.conversation_id, "  What is   my margin\nlevel? ")
    assert store.get("alice", blank.conversation_id).title == "What is my margin level?"
    store.start_turn("alice", blank.conversation_id, "and now?")
    assert store.get("alice", blank.conversation_id).title == "What is my margin level?"


def test_a_titled_or_renamed_conversation_keeps_its_title(store_factory):
    store = store_factory()
    named = store.create(owner="alice", profile="trader", title="Engine review")
    store.start_turn("alice", named.conversation_id, "how is it?")
    assert store.get("alice", named.conversation_id).title == "Engine review"


def test_new_conversation_then_send_names_it_through_the_routes():
    alice = _client("alice")
    cid = alice.post("/api/chat/conversations", json={"title": ""}).json()["conversation_id"]
    alice.post("/api/chat/stream", json={"message": "Why was my order refused?", "conversation_id": cid})
    listed = {c["conversation_id"]: c["title"] for c in alice.get("/api/chat/conversations").json()["conversations"]}
    assert listed[cid] == "Why was my order refused?"
