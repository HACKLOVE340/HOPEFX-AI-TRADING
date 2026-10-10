# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio
from types import MethodType

import pytest

pytestmark = pytest.mark.unit


def test_plain_chat_records_one_assistant_turn_not_two():
    from brain.llm_agent import LLMAgent

    agent = LLMAgent(backend="gateway", enable_rag=False, platform_context=None)

    async def fake_call_llm(self):
        self._history.append({"role": "assistant", "content": "one answer"})
        return "one answer", None

    agent._call_llm = MethodType(fake_call_llm, agent)
    reply = asyncio.run(agent.chat("hello"))

    assert reply == "one answer"
    roles = [item["role"] for item in agent._history]
    assert roles == ["system", "user", "assistant"]
    assert [item["content"] for item in agent._history if item["role"] == "assistant"] == ["one answer"]
