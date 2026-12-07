# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The chat system prompt is sent first on every turn, however long the chat.

`LLMAgent._history` was one `deque(maxlen=1 + turns*2)` holding the system
prompt as entry 0. Once a conversation passed `_CHAT_MAX_HISTORY_TURNS`
exchanges the deque evicted its OLDEST entry -- the system prompt -- and
nothing put it back (`chat` only re-seeds an EMPTY history), so every later
turn reached the model with no assistant instructions at all.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


def _agent_recording_calls(monkeypatch):
    from brain.llm_agent import LLMAgent

    sent: list[list[dict[str, str]]] = []

    async def fake_gateway(self, messages, *, update_history, role="reasoning", images=()):
        sent.append([dict(m) for m in messages])
        answer = f"answer {len(sent)}"
        if update_history:
            self._history.append({"role": "assistant", "content": answer})
        return answer, None

    monkeypatch.setattr(LLMAgent, "_call_gateway", fake_gateway)
    agent = LLMAgent(backend="gateway", enable_rag=False, platform_context=None)
    return agent, sent


def test_the_system_prompt_survives_more_exchanges_than_the_bound(monkeypatch):
    from brain import llm_agent

    agent, sent = _agent_recording_calls(monkeypatch)
    exchanges = max(25, llm_agent._CHAT_MAX_HISTORY_TURNS + 6)

    for i in range(exchanges):
        asyncio.run(agent.chat(f"question {i}"))

    assert len(sent) == exchanges
    last = sent[-1]
    assert last[0] == {"role": "system", "content": llm_agent._CHAT_SYSTEM_PROMPT}
    # Every call, not only the last, led with the assistant's instructions.
    assert all(call[0]["content"] == llm_agent._CHAT_SYSTEM_PROMPT for call in sent)


def test_the_bound_on_remembered_turns_is_unchanged(monkeypatch):
    from brain import llm_agent

    agent, _sent = _agent_recording_calls(monkeypatch)
    for i in range(llm_agent._CHAT_MAX_HISTORY_TURNS + 6):
        asyncio.run(agent.chat(f"question {i}"))

    history = list(agent._history)
    assert history[0]["role"] == "system"
    turns = history[1:]
    # Exactly the bound: _CHAT_MAX_HISTORY_TURNS user+assistant pairs, no more.
    assert len(turns) == llm_agent._CHAT_MAX_HISTORY_TURNS * 2
    assert all(m["role"] != "system" for m in turns)
    # The oldest exchanges are the ones dropped.
    assert turns[-2]["content"] == f"question {llm_agent._CHAT_MAX_HISTORY_TURNS + 5}"
    assert turns[0]["content"] == "question 6"


def test_remember_exchange_past_the_bound_keeps_the_prompt(monkeypatch):
    from brain import llm_agent

    agent, _sent = _agent_recording_calls(monkeypatch)
    for i in range(llm_agent._CHAT_MAX_HISTORY_TURNS + 6):
        agent.remember_exchange(f"q{i}", f"a{i}")

    history = list(agent._history)
    assert history[0] == {"role": "system", "content": llm_agent._CHAT_SYSTEM_PROMPT}
    assert len(history) == 1 + llm_agent._CHAT_MAX_HISTORY_TURNS * 2


def test_clearing_history_also_clears_the_prompt(monkeypatch):
    from brain import llm_agent

    agent, _sent = _agent_recording_calls(monkeypatch)
    asyncio.run(agent.chat("hello"))
    agent._history.clear()
    assert not agent._history
    assert list(agent._history) == []
    asyncio.run(agent.chat("again"))
    assert list(agent._history)[0]["content"] == llm_agent._CHAT_SYSTEM_PROMPT
