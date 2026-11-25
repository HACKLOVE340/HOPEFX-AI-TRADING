# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Production chat boundaries clear only their own short-lived memory."""

from __future__ import annotations

import asyncio
import logging

import pytest

from ai.memory import tiers
from api import chat as chat_api
from auth.schemas import TokenPayload

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    from ai.assistant import transcripts
    from api import brain

    # This file is about memory tiers; the transcript store stays unbound.
    monkeypatch.setattr(transcripts, "_STORE", None)
    # "No model can answer" is this file's precondition; a local Ollama on the
    # host made routing.can_answer True and sent the turn down the model path.
    from ai.assistant import routing

    monkeypatch.setattr(routing, "can_answer", lambda *_a, **_k: False)
    tiers.reset_for_testing()
    chat_api._agents.clear()
    monkeypatch.setattr(brain, "_detect_llm_backend", lambda: (None, None))
    monkeypatch.setattr(brain, "_keyless_chat_reply", lambda message: f"offline:{message}")
    yield
    tiers.reset_for_testing()
    chat_api._agents.clear()


def _user(sub: str) -> TokenPayload:
    return TokenPayload(sub=sub, role="starter")


def _remember(tier: str, operator: str, session_id: str, text: str) -> None:
    if tier == "long_term":
        tiers._remember_approved_long_term(
            operator=operator,
            kind="note",
            value=text,
            source="test",
            approved_by=operator,
            approved_at="test",
        )
        return
    tiers.remember(
        tier,
        operator=operator,
        session_id=session_id,
        kind="note",
        value=text,
        source="test",
    )


def test_chat_turn_clears_only_its_session_and_operators_working_memory():
    _remember("working", "alice", "alice:tab-a", "current turn")
    _remember("working", "alice", "alice:tab-b", "other tab still in progress")
    _remember("working", "bob", "bob:tab-a", "another operator")
    tiers.remember("working", operator="alice", kind="note", value="other lifecycle", source="test")
    _remember("session", "alice", "alice:tab-a", "same session must survive this turn")

    reply = asyncio.run(
        chat_api.ai_chat(chat_api.ChatRequest(message="hello", session_id="tab-a"), user=_user("alice"))
    )

    assert reply.session_id == "alice:tab-a"
    assert reply.response == "offline:hello"
    assert [e["value"] for e in tiers.recall("working", operator="alice")] == [
        "other lifecycle",
        "other tab still in progress",
    ]
    assert len(tiers.recall("working", operator="bob")) == 1
    session = tiers.recall("session", operator="alice")
    assert [row["kind"] for row in reversed(session)] == ["note", "user_message", "assistant_reply"]
    assert session[-1]["value"] == "same session must survive this turn"


def test_chat_history_clear_ends_only_the_authenticated_session():
    for tier in ("working", "session"):
        _remember(tier, "alice", "alice:tab-a", "clear me")
        _remember(tier, "alice", "alice:tab-b", "keep the other tab")
        _remember(tier, "bob", "bob:tab-a", "keep the other operator")
        tiers.remember(tier, operator="alice", kind="note", value="keep an unscoped entry", source="test")
    for tier in ("episodic", "project", "long_term"):
        _remember(tier, "alice", "alice:tab-a", "keep beyond this session")

    response = asyncio.run(chat_api.clear_chat_history(session_id="tab-a", user=_user("alice")))

    # `transcript_deleted` reports the durable transcript's deletion
    # (ai/assistant/transcripts.py); None here because no store is bound.
    assert response == {"cleared": True, "session_id": "alice:tab-a", "transcript_deleted": None}
    for tier in ("working", "session"):
        entries = tiers.recall(tier, operator="alice")
        assert {e.get("session_id") for e in entries} == {"alice:tab-b", None}
        assert len(tiers.recall(tier, operator="bob")) == 1
    for tier in ("episodic", "project", "long_term"):
        assert len(tiers.recall(tier, operator="alice")) == 1


def test_model_error_still_ends_the_request_turn(monkeypatch):
    from api import brain

    class Broken:
        async def chat(self, _message: str) -> str:
            raise RuntimeError("unavailable")

    monkeypatch.setattr(brain, "_detect_llm_backend", lambda: ("openai", "placeholder"))
    monkeypatch.setattr(chat_api, "_get_agent", lambda session: (Broken(), session))
    _remember("working", "alice", "alice:tab-a", "mid-turn")

    reply = asyncio.run(
        chat_api.ai_chat(chat_api.ChatRequest(message="hello", session_id="tab-a"), user=_user("alice"))
    )

    assert reply.response == "offline:hello"
    assert tiers.recall("working", operator="alice") == []


def test_existing_operator_wide_forget_still_removes_every_session():
    _remember("working", "alice", "alice:a", "one")
    _remember("working", "alice", "alice:b", "two")
    _remember("session", "alice", "alice:b", "three")
    _remember("session", "bob", "bob:a", "untouched")

    assert tiers.forget_operator("alice") == 3
    assert tiers.recall("working", operator="alice") == []
    assert tiers.recall("session", operator="alice") == []
    assert len(tiers.recall("session", operator="bob")) == 1


def test_failed_history_cleanup_does_not_log_client_session_or_exception(caplog):
    session = "client-token-that-must-not-be-logged"

    class BrokenAgent:
        def __setattr__(self, _name: str, _value: object) -> None:
            raise ValueError(f"sensitive session: {session}")

    chat_api._agents[f"alice:{session}"] = BrokenAgent()
    _remember("session", "alice", f"alice:{session}", "remove me")

    with caplog.at_level(logging.DEBUG, logger=chat_api.__name__):
        asyncio.run(chat_api.clear_chat_history(session_id=session, user=_user("alice")))

    assert tiers.recall("session", operator="alice") == []
    assert session not in caplog.text
    assert "sensitive session" not in caplog.text
