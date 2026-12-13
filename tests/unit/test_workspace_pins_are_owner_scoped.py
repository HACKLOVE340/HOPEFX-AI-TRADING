"""Pinned cards: a reference to a saved turn, owned by the token's subject.

A pin stores (conversation, message, tool index), never a second copy of the
figures. On every read the card is rebuilt from the saved turn, re-validated
(``ai.generative_ui.validator.attach``), dated when that turn ran, and marked
stale: a pin is a past reading, not a live one. Someone else's pin, message or
conversation reads exactly like one that does not exist.

The tool outcome below is SYNTHETIC (a made-up platform-status reading), not
platform data.
"""

from __future__ import annotations

import json

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from api.auth import TokenPayload, get_current_user

SYNTHETIC_STATUS = {
    "tool": "assistant.platform_status",
    "ok": True,
    "data": {
        "status": "healthy",
        "checked_at": "2026-01-02T03:04:05+00:00",
        "uptime_seconds": 60,
        "components": {"api": {"status": "operational", "message": "SYNTHETIC", "response_time_ms": 1}},
    },
    "error": None,
}


@pytest.fixture()
def engine(tmp_path):
    from database.assistant_models import AssistantConversation, AssistantMessage, AssistantWorkspacePin

    eng = sa.create_engine(f"sqlite:///{tmp_path / 'ws.db'}")
    for model in (AssistantConversation, AssistantMessage, AssistantWorkspacePin):
        model.__table__.create(eng)
    return eng


@pytest.fixture()
def stores(engine, monkeypatch):
    from ai.assistant.conversations import ConversationStore
    from ai.generative_ui.workspace import WorkspaceStore
    from api import chat

    factory = sessionmaker(bind=engine)
    conversations = ConversationStore(factory)
    workspace = WorkspaceStore(factory)
    monkeypatch.setattr(chat, "_conversations", lambda: conversations)
    monkeypatch.setattr(chat, "_workspace", lambda: workspace, raising=False)
    return conversations, workspace


def _saved_turn(conversations, owner: str, tools=(SYNTHETIC_STATUS,)) -> tuple[str, str]:
    conv = conversations.create(owner=owner, profile="trader", title="t")
    _user_id, reply_id = conversations.start_turn(owner, conv.conversation_id, "is the platform up?")
    assert conversations.finish_reply(owner, reply_id, text="ok", status="complete", tools=list(tools))
    return conv.conversation_id, reply_id


def _client(sub: str | None) -> TestClient:
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    if sub is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role="starter")
    return TestClient(app, raise_server_exceptions=False)


def _pin(client, conv: str, msg: str, index: int = 0, **extra):
    return client.post(
        "/api/chat/workspace/pins",
        json={"conversation_id": conv, "message_id": msg, "tool_index": index, **extra},
    )


# ── ownership ────────────────────────────────────────────────────────────────


def test_a_user_cannot_pin_another_users_card(stores):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    assert _pin(_client("bob"), conv, msg).status_code == 404
    assert _client("bob").get("/api/chat/workspace/pins").json()["pins"] == []


def test_a_user_cannot_read_or_remove_another_users_pin(stores):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    pin = _pin(_client("alice"), conv, msg).json()
    assert _client("bob").get("/api/chat/workspace/pins").json()["pins"] == []
    assert _client("bob").delete(f"/api/chat/workspace/pins/{pin['pin_id']}").status_code == 404
    assert len(_client("alice").get("/api/chat/workspace/pins").json()["pins"]) == 1


def test_the_owner_comes_from_the_token_never_the_body(stores):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    assert _pin(_client("alice"), conv, msg, owner_sub="bob").status_code == 422


def test_an_unauthenticated_call_is_refused(stores):
    client = _client(None)
    # a bare router, no CSRF middleware: the refusal is get_current_user's own 401
    assert client.get("/api/chat/workspace/pins").status_code == 401
    assert _pin(client, "a" * 32, "b" * 32).status_code == 401


# ── what a pin holds and returns ─────────────────────────────────────────────


def test_a_pin_is_a_reference_and_reads_back_as_a_dated_stale_card(stores, engine):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    created = _pin(_client("alice"), conv, msg)
    assert created.status_code == 201, created.text

    from database.assistant_models import AssistantWorkspacePin

    columns = {c.name for c in AssistantWorkspacePin.__table__.columns}
    assert not columns & {"tools_json", "ui_json", "data", "payload"}, "a pin must not copy the figures"

    (pin,) = _client("alice").get("/api/chat/workspace/pins").json()["pins"]
    ui = pin["outcome"]["ui"]
    assert ui["component"] == "status_panel"
    assert ui["state"] == "stale"
    assert "Pinned reading" in ui["state_reason"]
    assert ui["state_reason"].endswith("UTC. Ask again for the current figures."), ui["state_reason"]
    assert ui["provenance"]["stale"] is True
    assert ui["provenance"]["tool"].endswith("platform_status")
    assert pin["read_at"] and ui["provenance"]["read_at"] == pin["read_at"]
    assert (pin["conversation_id"], pin["message_id"], pin["tool_index"]) == (conv, msg, 0)


def test_an_empty_or_unavailable_pinned_card_still_says_it_is_a_past_reading(stores):
    conversations, _ = stores
    failed = {"tool": "assistant.platform_status", "ok": False, "data": None, "error": "SYNTHETIC: route answered 503"}
    conv, msg = _saved_turn(conversations, "alice", tools=(failed,))
    assert _pin(_client("alice"), conv, msg).status_code == 201
    (pin,) = _client("alice").get("/api/chat/workspace/pins").json()["pins"]
    ui = pin["outcome"]["ui"]
    assert ui["state"] == "unavailable"
    assert "Pinned reading from" in ui["state_reason"]
    assert ui["state_reason"].startswith("Unavailable"), "the original reason is kept first"


def test_pinning_twice_is_one_pin(stores):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    first = _pin(_client("alice"), conv, msg).json()
    second = _pin(_client("alice"), conv, msg).json()
    assert first["pin_id"] == second["pin_id"]
    assert len(_client("alice").get("/api/chat/workspace/pins").json()["pins"]) == 1


def test_a_tool_index_with_no_card_cannot_be_pinned(stores):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    assert _pin(_client("alice"), conv, msg, index=3).status_code == 404
    conv2, msg2 = _saved_turn(conversations, "alice", tools=({"tool": "get_positions", "ok": True},))
    assert _pin(_client("alice"), conv2, msg2).status_code == 404


def test_a_pin_whose_saved_turn_no_longer_builds_a_valid_card_is_dropped(stores, engine):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    assert _pin(_client("alice"), conv, msg).status_code == 201
    from database.assistant_models import AssistantMessage

    with sessionmaker(bind=engine)() as session:
        row = session.query(AssistantMessage).filter_by(message_id=msg).one()
        row.tools_json = json.dumps([{"tool": "assistant.platform_status", "ok": True, "ui": {"component": "html"}}])
        session.commit()
    assert _client("alice").get("/api/chat/workspace/pins").json()["pins"] == []


def test_deleting_the_conversation_removes_its_pins(stores):
    conversations, _ = stores
    conv, msg = _saved_turn(conversations, "alice")
    _pin(_client("alice"), conv, msg)
    assert _client("alice").delete(f"/api/chat/conversations/{conv}").status_code in (200, 204)
    assert _client("alice").get("/api/chat/workspace/pins").json()["pins"] == []


def test_the_workspace_has_a_bounded_size(stores, monkeypatch):
    from ai.generative_ui import workspace

    monkeypatch.setattr(workspace, "MAX_PINS", 2)
    conversations, _ = stores
    turns = [_saved_turn(conversations, "alice") for _ in range(3)]
    assert _pin(_client("alice"), *turns[0]).status_code == 201
    assert _pin(_client("alice"), *turns[1]).status_code == 201
    assert _pin(_client("alice"), *turns[2]).status_code == 409


def test_unpin_removes_only_that_pin(stores):
    conversations, _ = stores
    a = _pin(_client("alice"), *_saved_turn(conversations, "alice")).json()
    _pin(_client("alice"), *_saved_turn(conversations, "alice"))
    assert _client("alice").delete(f"/api/chat/workspace/pins/{a['pin_id']}").status_code == 204
    pins = _client("alice").get("/api/chat/workspace/pins").json()["pins"]
    assert [p["pin_id"] for p in pins] != [a["pin_id"]] and len(pins) == 1
