"""The real chat handler forwards Workbench context before making model calls."""

import asyncio
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from api import chat
from ai.assistant import caller, routing, service, workbench


@pytest.fixture
def conversation(monkeypatch):
    brain = ModuleType("api.brain")
    brain._keyless_chat_reply = lambda message: "offline"  # type: ignore[attr-defined]
    memory = ModuleType("ai.memory")
    memory.tiers = SimpleNamespace(end_turn=Mock())  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "api.brain", brain)
    monkeypatch.setitem(sys.modules, "ai.memory", memory)
    monkeypatch.setattr(service, "parse_images", lambda images: ())
    monkeypatch.setattr(routing, "can_answer", lambda role: True)
    monkeypatch.setattr(caller, "from_request", lambda request, operator: None)
    agent = Mock()
    get_agent = Mock(return_value=(agent, "alice:workbench"))
    monkeypatch.setattr(chat, "_get_agent", get_agent)
    converse = AsyncMock(
        return_value=SimpleNamespace(
            text="Follow-up answer",
            provider="test",
            model="test",
            mode="model",
            grounded=True,
            notice=None,
            images_seen=None,
            tools=(),
        )
    )
    monkeypatch.setattr(service, "converse", converse)
    return get_agent, converse


def test_owned_context_reaches_the_model_with_the_authenticated_subject(monkeypatch, conversation):
    resolve = Mock(return_value="Original question and answer; follow-up")
    monkeypatch.setattr(workbench, "conversation_message", resolve)
    _, converse = conversation
    response = asyncio.run(
        chat.ai_chat(
            chat.ChatRequest(message="follow-up", generation_id="first", session_id="workbench"),
            user=chat.TokenPayload(sub="alice", role="admin"),
        )
    )
    resolve.assert_called_once_with("follow-up", "first", "alice")
    assert converse.await_args.args[1] == "Original question and answer; follow-up"
    assert response.response == "Follow-up answer"


@pytest.mark.parametrize("status", [404, 409])
def test_invalid_context_refuses_before_agent_creation_or_model_spend(monkeypatch, conversation, status):
    resolve = Mock(side_effect=workbench.WorkbenchContextError(status, "Refused"))
    monkeypatch.setattr(workbench, "conversation_message", resolve)
    get_agent, converse = conversation
    with pytest.raises(HTTPException) as error:
        asyncio.run(
            chat.ai_chat(
                chat.ChatRequest(message="follow-up", generation_id="first"),
                user=chat.TokenPayload(sub="alice", role="admin"),
            )
        )
    assert error.value.status_code == status
    get_agent.assert_not_called()
    converse.assert_not_called()
