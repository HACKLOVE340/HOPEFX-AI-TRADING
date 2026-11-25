# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Failing-first coverage for production working/session memory writers."""

from __future__ import annotations

import asyncio

import pytest

from ai.memory import tiers
from api import brain, chat as chat_api
from auth.schemas import TokenPayload

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    tiers.reset_for_testing()
    chat_api._agents.clear()
    brain._reset_chat_agents_for_test()
    monkeypatch.setattr(brain, "_detect_llm_backend", lambda: (None, None))
    monkeypatch.setattr(brain, "_keyless_chat_reply", lambda message: f"offline:{message}")
    # The precondition these tests name ("no model can answer") must not
    # depend on whether this host happens to run a local Ollama: with one up,
    # routing.can_answer was True and the turn took the model path instead.
    from ai.assistant import routing, transcripts

    monkeypatch.setattr(routing, "can_answer", lambda *_a, **_k: False)
    monkeypatch.setattr(transcripts, "_STORE", None)
    yield
    tiers.reset_for_testing()
    chat_api._agents.clear()
    brain._reset_chat_agents_for_test()


def _user(sub="alice"):
    return TokenPayload(sub=sub, role="starter")


def test_api_chat_writes_session_memory_and_clears_working_memory_after_offline_turn():
    reply = asyncio.run(
        chat_api.ai_chat(
            chat_api.ChatRequest(message="show my risk summary", session_id="tab-a"),
            user=_user(),
        )
    )
    assert reply.response == "offline:show my risk summary"
    assert tiers.recall("working", operator="alice") == []
    session = tiers.recall("session", operator="alice")
    assert [row["kind"] for row in reversed(session)] == ["user_message", "assistant_reply"]
    assert all(row["session_id"] == "alice:tab-a" for row in session)


def test_brain_chat_uses_same_memory_lifecycle_as_api_chat():
    reply = asyncio.run(
        brain.chat(
            brain.ChatRequest(message="explain the signal", session_id="tab-a"),
            user=_user(),
        )
    )
    assert reply.reply == "offline:explain the signal"
    assert tiers.recall("working", operator="alice") == []
    session = tiers.recall("session", operator="alice")
    assert [row["kind"] for row in reversed(session)] == ["user_message", "assistant_reply"]
    assert all(row["session_id"] == "alice:tab-a" for row in session)


def test_memory_is_scoped_to_authenticated_operator_and_session():
    asyncio.run(
        chat_api.ai_chat(
            chat_api.ChatRequest(message="alice-a", session_id="a"),
            user=_user("alice"),
        )
    )
    asyncio.run(
        chat_api.ai_chat(
            chat_api.ChatRequest(message="alice-b", session_id="b"),
            user=_user("alice"),
        )
    )
    asyncio.run(
        brain.chat(
            brain.ChatRequest(message="bob-a", session_id="a"),
            user=_user("bob"),
        )
    )

    alice = tiers.recall("session", operator="alice", limit=20)
    bob = tiers.recall("session", operator="bob", limit=20)
    assert {row["session_id"] for row in alice} == {"alice:a", "alice:b"}
    assert {row["session_id"] for row in bob} == {"bob:a"}
    assert all(row["operator"] == "alice" for row in alice)
    assert all(row["operator"] == "bob" for row in bob)


def test_brain_chat_failure_still_ends_working_turn(monkeypatch):
    class BrokenAgent:
        pass

    class BrokenConversation:
        def __init__(self):
            self.agent = BrokenAgent()
            self.lock = asyncio.Lock()

    async def broken_get(_key, _factory):
        return BrokenConversation()

    async def broken_converse(*_args, **_kwargs):
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(brain, "_detect_llm_backend", lambda: ("openai", "placeholder"))
    monkeypatch.setattr(brain, "_get_conversation", broken_get)
    from ai.assistant import service

    monkeypatch.setattr(service, "converse", broken_converse)

    result = asyncio.run(
        brain.chat(
            brain.ChatRequest(message="hello", session_id="tab-a"),
            user=_user(),
        )
    )
    assert result.mode == "offline"
    assert tiers.recall("working", operator="alice") == []
    session = tiers.recall("session", operator="alice")
    assert any(row["kind"] == "assistant_reply" for row in session)


def test_session_writer_refuses_secret_bearing_text_instead_of_persisting_it():
    from ai.guardrails.output import GuardrailViolation, register_known_secret, reset_known_secrets
    from ai.memory.conversation import remember_user_message

    register_known_secret("test", "very-secret-token-123456")
    try:
        with pytest.raises(GuardrailViolation):
            remember_user_message(
                operator="alice",
                session_id="alice:a",
                text="very-secret-token-123456",
                source="api.chat",
            )
        assert tiers.recall("working", operator="alice") == []
        assert tiers.recall("session", operator="alice") == []
    finally:
        reset_known_secrets()


def test_brain_chat_history_clear_ends_only_that_authenticated_session():
    # Offline chat does not allocate an LLM conversation. Seed existing
    # conversations so this also proves eviction preserves other warm tabs.
    for key in (("alice", "a"), ("alice", "b"), ("bob", "a")):
        asyncio.run(brain._get_conversation(key, object))
    asyncio.run(
        brain.chat(
            brain.ChatRequest(message="keep a", session_id="a"),
            user=_user("alice"),
        )
    )
    asyncio.run(
        brain.chat(
            brain.ChatRequest(message="keep b", session_id="b"),
            user=_user("alice"),
        )
    )
    asyncio.run(
        brain.chat(
            brain.ChatRequest(message="keep bob", session_id="a"),
            user=_user("bob"),
        )
    )

    response = asyncio.run(brain.clear_chat_history(session_id="a", user=_user("alice")))
    assert response == {"cleared": True, "session_id": "alice:a"}

    alice = tiers.recall("session", operator="alice", limit=20)
    bob = tiers.recall("session", operator="bob", limit=20)
    assert {row["session_id"] for row in alice} == {"alice:b"}
    assert {row["session_id"] for row in bob} == {"bob:a"}
    assert ("alice", "a") not in brain._chat_conversations
    assert ("alice", "b") in brain._chat_conversations
    assert ("bob", "a") in brain._chat_conversations
