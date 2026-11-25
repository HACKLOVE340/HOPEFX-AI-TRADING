# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The chat routes keep conversations in the durable store and expose resume,
rewind, branch and compact — to the signed-in owner only.

Every assertion about what the model saw is made on the messages handed to the
gateway (`LLMAgent._call_gateway`), not on an argument further up: that is the
request that would leave the host.
"""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from scripts import route_auth_matrix as matrix_tool

pytestmark = pytest.mark.unit

ALICE, BOB = "tenant-alice", "tenant-bob"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", "durable-chat-test-secret-min-32-chars!!")  # pragma: allowlist secret
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("CHAT_TOOLS_ENABLED", "false")


@pytest.fixture
def sent(monkeypatch):
    """Every message list the gateway was asked to complete."""
    from brain import llm_agent
    from brain.llm_agent import LLMAgent

    calls: list[list[dict[str, str]]] = []

    async def fake_gateway(self, messages, *, update_history, role="reasoning", images=()):
        calls.append([dict(m) for m in messages])
        answer = f"answer {len(calls)}"
        if update_history:
            self._history.append({"role": "assistant", "content": answer})
        return answer, None

    async def fake_stream(self, messages, *, role="reasoning", images=(), timeout_s=None):
        calls.append([dict(m) for m in messages])
        self.last_error = None
        yield f"answer {len(calls)}"

    monkeypatch.setattr(LLMAgent, "_call_gateway", fake_gateway)
    monkeypatch.setattr(LLMAgent, "_stream_gateway", fake_stream)
    monkeypatch.setattr(
        llm_agent,
        "make_chat_agent",
        lambda *, operator: LLMAgent(backend="gateway", enable_rag=False, platform_context=None, operator=operator),
    )
    from ai.assistant import routing

    monkeypatch.setattr(routing, "can_answer", lambda *_a, **_k: True)
    return calls


@pytest.fixture
def store(tmp_path, monkeypatch):
    from ai.assistant import transcripts

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'chat.sqlite3'}")
    transcripts.create_tables(engine)
    bound = transcripts.bind(sessionmaker(bind=engine))
    yield bound
    monkeypatch.setattr(transcripts, "_STORE", None)
    engine.dispose()


@pytest.fixture
def client(monkeypatch):
    from api import chat

    monkeypatch.setattr(chat, "_agents", {})
    monkeypatch.setattr(chat, "_agent_locks", {})
    monkeypatch.setattr(chat, "_agent_heads", {})
    app = FastAPI()
    app.include_router(chat.router)
    with matrix_tool.probe_environment(FastAPI()):
        yield TestClient(app, raise_server_exceptions=False)


def _as(sub: str, role: str = "trader") -> dict[str, str]:
    return matrix_tool.bearer(role, sub=sub)


def _say(client, sub, text, session="work", path="/api/chat"):
    body = {"message": text}
    if session is not None:
        body["session_id"] = session
    r = client.post(path, json=body, headers=_as(sub))
    assert r.status_code == 200, r.text
    return r


def _flat(messages) -> str:
    return "\n".join(m["content"] for m in messages)


# ── resume ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/stream"])
def test_a_conversation_survives_losing_every_agent(client, store, sent, path):
    from api import chat

    _say(client, ALICE, "remember the word PELICAN", path=path)
    chat._agents.clear()
    chat._agent_heads.clear()
    _say(client, ALICE, "what was the word?", path=path)
    assert "PELICAN" in _flat(sent[-1]), "the rebuilt agent did not get the stored turns"
    assert sent[-1][0]["role"] == "system", "the system prompt was not pinned on rebuild"

    resumed = client.get("/api/chat/conversation", params={"session_id": "work"}, headers=_as(ALICE)).json()
    assert [t["content"] for t in resumed["turns"]][0::2] == ["remember the word PELICAN", "what was the word?"]
    assert resumed["durable"] is True


def test_a_rebuilt_long_conversation_keeps_its_system_prompt(client, store, sent):
    from api import chat
    from brain import llm_agent

    for i in range(30):
        store.append_exchange(ALICE, "work", f"q{i}", f"a{i}", meta={"mode": "model"})
    _say(client, ALICE, "next")
    assert sent[-1][0] == {"role": "system", "content": llm_agent._CHAT_SYSTEM_PROMPT}
    assert chat._agents[f"{ALICE}:work"]._history[0]["role"] == "system"


def test_another_worker_rewinding_is_picked_up(client, store, sent):
    _say(client, ALICE, "first PELICAN")
    _say(client, ALICE, "second OSPREY")
    first_answer = store.path(ALICE, "work")["turns"][1]["id"]
    store.rewind(ALICE, "work", first_answer)  # as if another worker did it
    _say(client, ALICE, "third")
    assert "PELICAN" in _flat(sent[-1]) and "OSPREY" not in _flat(sent[-1])


# ── tenancy ──────────────────────────────────────────────────────────────────


HOSTILE = [None, "work", "default", ALICE, f"{ALICE}:work", "../" + ALICE, ""]


@pytest.mark.parametrize("label", HOSTILE)
def test_bob_never_reads_or_changes_alices_conversation(client, store, sent, label):
    _say(client, ALICE, "alice secret PELICAN")
    _say(client, ALICE, "alice two", session=None)
    alice_turn = store.path(ALICE, "work")["turns"][1]["id"]
    params = {} if label is None else {"session_id": label}

    got = client.get("/api/chat/conversation", params={**params, "tree": "true"}, headers=_as(BOB)).json()
    assert "PELICAN" not in str(got) and got["turns"] == []
    assert client.get("/api/chat/conversations", headers=_as(BOB)).json()["conversations"] == []
    body = {"turn_id": alice_turn, **params}
    for op in ("rewind", "branch"):
        r = client.post(f"/api/chat/conversation/{op}", json=body, headers=_as(BOB))
        assert r.status_code == 404, (op, r.status_code, r.text)
    r = client.post("/api/chat/conversation/compact", json={**params, "keep_last": 0}, headers=_as(BOB))
    assert r.status_code == 404
    client.delete("/api/chat/history", params=params, headers=_as(BOB))

    _say(client, BOB, "bob asks", session=label)
    assert "PELICAN" not in _flat(sent[-1])
    assert len(store.path(ALICE, "work")["turns"]) == 2
    assert len(store.path(ALICE, "")["turns"]) == 2


# ── operations ───────────────────────────────────────────────────────────────


def test_rewind_branch_and_compact_through_the_api(client, store, sent):
    _say(client, ALICE, "one PELICAN")
    _say(client, ALICE, "two OSPREY")
    turns = client.get("/api/chat/conversation", params={"session_id": "work"}, headers=_as(ALICE)).json()["turns"]

    r = client.post(
        "/api/chat/conversation/branch",
        json={"session_id": "work", "turn_id": turns[1]["id"], "new_session_id": "fork"},
        headers=_as(ALICE),
    )
    assert r.status_code == 200 and r.json()["conversation"]["label"] == "fork"
    _say(client, ALICE, "on the fork", session="fork")
    assert "OSPREY" not in _flat(sent[-1]) and "PELICAN" in _flat(sent[-1])

    r = client.post(
        "/api/chat/conversation/rewind", json={"session_id": "work", "turn_id": turns[1]["id"]}, headers=_as(ALICE)
    )
    assert r.status_code == 200
    _say(client, ALICE, "after rewind")
    assert "OSPREY" not in _flat(sent[-1])

    r = client.post("/api/chat/conversation/compact", json={"session_id": "work", "keep_last": 2}, headers=_as(ALICE))
    assert r.status_code == 200, r.text
    assert r.json()["summary"]["meta"]["summariser"] == "extractive-v1"
    tree = client.get(
        "/api/chat/conversation", params={"session_id": "work", "tree": "true"}, headers=_as(ALICE)
    ).json()["tree"]
    assert len(tree) == 7  # 6 turns kept, nothing deleted, + 1 summary node


def test_a_failing_model_summariser_changes_nothing(client, store, sent, monkeypatch):
    from api import chat

    _say(client, ALICE, "one")
    _say(client, ALICE, "two")
    before = store.tree(ALICE, "work")

    async def broken(owner, inputs):
        raise RuntimeError("model down")

    monkeypatch.setattr(chat, "_model_summary", broken)
    r = client.post(
        "/api/chat/conversation/compact",
        json={"session_id": "work", "keep_last": 0, "summariser": "model"},
        headers=_as(ALICE),
    )
    assert r.status_code == 422
    assert store.tree(ALICE, "work") == before


def test_clear_deletes_the_stored_conversation(client, store, sent):
    _say(client, ALICE, "forget me PELICAN")
    r = client.delete("/api/chat/history", params={"session_id": "work"}, headers=_as(ALICE))
    assert r.status_code == 200 and r.json()["transcript_deleted"] == 2
    assert store.get(ALICE, "work") is None
    _say(client, ALICE, "fresh")
    assert "PELICAN" not in _flat(sent[-1])


# ── unbound ──────────────────────────────────────────────────────────────────


def test_without_a_store_history_routes_say_so_and_chat_still_works(client, sent, monkeypatch):
    from ai.assistant import transcripts

    monkeypatch.setattr(transcripts, "_STORE", None)
    assert client.get("/api/chat/conversation", params={"session_id": "work"}, headers=_as(ALICE)).status_code == 503
    assert client.get("/api/chat/conversations", headers=_as(ALICE)).status_code == 503
    _say(client, ALICE, "still answers")
    status = client.get("/api/chat/status", headers=_as(ALICE)).json()
    assert status["history"]["durable"] is False


def test_a_store_failure_never_fails_the_turn(client, store, sent, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("database down")

    monkeypatch.setattr(store, "append_exchange", boom)
    monkeypatch.setattr(store, "model_messages", boom)
    monkeypatch.setattr(store, "get", boom)
    _say(client, ALICE, "still answers")


def test_unauthenticated_callers_are_refused(client, store):
    for method, url in [
        ("get", "/api/chat/conversations"),
        ("get", "/api/chat/conversation"),
        ("post", "/api/chat/conversation/rewind"),
        ("post", "/api/chat/conversation/branch"),
        ("post", "/api/chat/conversation/compact"),
    ]:
        assert getattr(client, method)(url).status_code == 401, url
