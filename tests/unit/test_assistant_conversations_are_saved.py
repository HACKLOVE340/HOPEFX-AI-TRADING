"""Assistant conversations are saved per user, readable back, and finish without the client.

Page audit 2026-12 (C-01): the conversation vanished after navigating away,
reloading or logging in again, because the only record was process memory and
no route could read it. C-02: a reply that finished after the client left was
thrown away. The store here is the real one on a real SQLite file; the model
is replaced.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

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

    # raising=False: on a tree without the store the route tests still run (and fail on what they assert).
    monkeypatch.setattr(chat, "_conversations", store_factory, raising=False)
    monkeypatch.setattr("ai.memory.conversation.try_remember_user_message", lambda **_: None)
    monkeypatch.setattr("ai.memory.conversation.try_remember_assistant_reply", lambda **_: None)
    monkeypatch.setattr("ai.memory.tiers.end_turn", lambda *_a, **_k: None)
    monkeypatch.setattr("ai.assistant.workbench.conversation_message", lambda message, *_a, **_k: message)
    monkeypatch.setattr("ai.assistant.service.record_component_experience_output", lambda **_: None)
    chat._agents.clear()
    chat._agent_locks.clear()
    yield
    chat._agents.clear()
    chat._agent_locks.clear()


def _client(sub: str, role: str = "starter") -> TestClient:
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role=role)
    return TestClient(app, raise_server_exceptions=False)


def _frames(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def _offline(monkeypatch):
    monkeypatch.setattr("ai.assistant.routing.can_answer", lambda *_a, **_k: False)
    monkeypatch.setattr("ai.assistant.routing.routing_status", lambda: {"detail": "No model."})


# ── the store ────────────────────────────────────────────────────────────────


def test_a_conversation_belongs_to_its_owner_only(store_factory):
    store = store_factory()
    mine = store.create(owner="alice", profile="trader", title="My balance question")
    store.start_turn("alice", mine.conversation_id, "what is my balance?")

    assert [c.conversation_id for c in store.list_for("alice")] == [mine.conversation_id]
    assert store.list_for("bob") == []
    assert store.get("bob", mine.conversation_id) is None
    assert store.messages("bob", mine.conversation_id) is None
    assert store.rename("bob", mine.conversation_id, "stolen") is None
    assert store.delete("bob", mine.conversation_id) is False
    assert store.start_turn("bob", mine.conversation_id, "hi") is None
    assert store.get("alice", mine.conversation_id).title == "My balance question"


def test_a_finished_reply_is_never_overwritten(store_factory):
    store = store_factory()
    conv = store.create(owner="alice", profile="trader")
    _user_id, reply_id = store.start_turn("alice", conv.conversation_id, "hi")
    assert store.messages("alice", conv.conversation_id)[-1].status == "pending"
    assert store.finish_reply("alice", reply_id, text="Hello.", status="complete", mode="model", provider="ollama")
    assert not store.finish_reply("alice", reply_id, text="", status="failed")
    assert not store.finish_reply("bob", reply_id, text="x", status="complete")
    last = store.messages("alice", conv.conversation_id)[-1]
    assert (last.content, last.status, last.provider) == ("Hello.", "complete", "ollama")
    assert store.exchanges("alice", conv.conversation_id) == [("hi", "Hello.")]


def test_profile_is_decided_by_role():
    from ai.assistant.conversations import profile_for_role

    assert profile_for_role("superadmin") == "superadmin"
    for role in ("starter", "professional", "admin", None, "SUPERADMIN "):
        assert profile_for_role(role) == ("superadmin" if role == "SUPERADMIN " else "trader")


# ── the routes ───────────────────────────────────────────────────────────────


def test_a_streamed_turn_is_saved_and_can_be_read_back(monkeypatch):
    _offline(monkeypatch)
    alice = _client("alice")
    frames = _frames(alice.post("/api/chat/stream", json={"message": "hi"}))
    assert frames[0]["type"] == "status" and frames[0]["state"] == "accepted"
    done = frames[-1]
    assert done["type"] == "done" and done["persisted"] is True
    cid = done["conversation_id"]
    assert frames[0]["conversation_id"] == cid

    listed = alice.get("/api/chat/conversations").json()["conversations"]
    assert [c["conversation_id"] for c in listed] == [cid]
    assert listed[0]["profile"] == "trader"

    conv = alice.get(f"/api/chat/conversations/{cid}").json()
    roles = [(m["role"], m["status"], m["mode"]) for m in conv["messages"]]
    assert roles == [("user", "complete", None), ("assistant", "complete", "offline")]
    # A saved retrieval answer still says it was not a language model.
    assert "not a language model" in conv["messages"][1]["content"]

    # The next turn on the same label continues the same conversation.
    again = _frames(alice.post("/api/chat/stream", json={"message": "thanks"}))[-1]
    assert again["conversation_id"] == cid
    assert len(alice.get(f"/api/chat/conversations/{cid}").json()["messages"]) == 4


def test_another_user_cannot_read_resume_rename_or_delete_it(monkeypatch):
    _offline(monkeypatch)
    alice, bob = _client("alice"), _client("bob")
    cid = _frames(alice.post("/api/chat/stream", json={"message": "my secret plan"}))[-1]["conversation_id"]

    assert bob.get(f"/api/chat/conversations/{cid}").status_code == 404
    assert bob.patch(f"/api/chat/conversations/{cid}", json={"title": "x"}).status_code == 404
    assert bob.delete(f"/api/chat/conversations/{cid}").status_code == 404
    assert bob.post("/api/chat/stream", json={"message": "hi", "conversation_id": cid}).status_code == 404
    assert bob.post("/api/chat", json={"message": "hi", "conversation_id": cid}).status_code == 404
    assert bob.get("/api/chat/conversations").json()["conversations"] == []
    # And nothing of alice's moved.
    assert len(alice.get(f"/api/chat/conversations/{cid}").json()["messages"]) == 2


def test_rename_new_and_delete(monkeypatch):
    alice = _client("alice", role="superadmin")
    created = alice.post("/api/chat/conversations", json={"title": "Engine review"})
    assert created.status_code == 201
    cid = created.json()["conversation_id"]
    assert created.json()["profile"] == "superadmin"
    assert alice.patch(f"/api/chat/conversations/{cid}", json={"title": "Renamed"}).json()["title"] == "Renamed"
    assert alice.delete(f"/api/chat/conversations/{cid}").json() == {"deleted": True, "conversation_id": cid}
    assert alice.get(f"/api/chat/conversations/{cid}").status_code == 404


def test_a_saved_conversation_survives_a_restart_and_resumes_with_its_context(monkeypatch, store_factory):
    from api import chat

    _offline(monkeypatch)
    alice = _client("alice")
    cid = _frames(alice.post("/api/chat/stream", json={"message": "what is the kill switch?"}))[-1]["conversation_id"]

    # "Restart": every in-memory agent gone, a fresh store on the same file.
    chat._agents.clear()
    assert len(_client("alice").get(f"/api/chat/conversations/{cid}").json()["messages"]) == 2

    told: list[tuple[str, str]] = []

    class Agent:
        _history: list = []

        def remember_exchange(self, question, answer, **_k):
            told.append((question, answer))

    monkeypatch.setattr("brain.llm_agent.make_chat_agent", lambda **_k: Agent())
    turn = chat._Turn()
    turn.conversation_id, turn.reply_message_id = cid, "r"
    turn.exchanges = store_factory().exchanges("alice", cid)
    chat._agent_for_turn(turn, "alice")
    assert [q for q, _a in told] == ["what is the kill switch?"]


def test_a_reply_finishes_and_is_saved_after_the_client_leaves(monkeypatch, store_factory):
    """The client disconnects mid-answer; the turn completes and the answer is fetchable."""
    from api import chat
    from api.chat import ChatRequest

    monkeypatch.setattr("ai.assistant.routing.can_answer", lambda *_a, **_k: True)
    monkeypatch.setattr("ai.assistant.caller.from_request", lambda *_a, **_k: None)

    class Agent:
        _history: list = []

        def remember_exchange(self, *_a, **_k):
            pass

    monkeypatch.setattr("brain.llm_agent.make_chat_agent", lambda **_k: Agent())

    async def scenario():
        release = asyncio.Event()

        async def slow_model(agent, message, images, *, emit, **_k):
            await emit("Hel")
            await release.wait()
            await emit("lo.")
            return SimpleNamespace(
                text="Hello.",
                mode="model",
                provider="ollama",
                model="llama3",
                grounded=True,
                notice=None,
                images_seen=None,
                tools=(),
            )

        monkeypatch.setattr("ai.assistant.service.converse_stream", slow_model)
        user = TokenPayload(sub="alice", role="starter")
        response = await chat.ai_chat_stream(ChatRequest(message="hi"), SimpleNamespace(), user)
        body = response.body_iterator
        accepted = json.loads(await body.__anext__())
        assert json.loads(await body.__anext__())["state"] == "working"
        first = json.loads(await body.__anext__())
        assert first == {"type": "delta", "text": "Hel"}

        # The client leaves while the model is still answering: the server
        # cancels the response, as Starlette does on disconnect.
        pending_read = asyncio.ensure_future(body.__anext__())
        await asyncio.sleep(0.05)
        pending_read.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending_read

        store = store_factory()
        cid = accepted["conversation_id"]
        assert store.messages("alice", cid)[-1].status == "pending"
        release.set()
        for _ in range(100):
            if not chat._BACKGROUND_TURNS:
                break
            await asyncio.sleep(0.02)
        return cid

    cid = asyncio.run(scenario())
    reply = store_factory().messages("alice", cid)[-1]
    assert (reply.status, reply.content, reply.provider, reply.mode) == ("complete", "Hello.", "ollama", "model")
