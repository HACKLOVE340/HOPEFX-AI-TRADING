# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The two tool-protocol leak paths from the Generative UI audit §4.

1. A call with no closing tag (``num_predict`` cut it) or inside a fenced code
   block was parsed as "the model answered", so the raw protocol text became
   the final answer, was shown and saved.
2. On the stream path, prose followed by a call streamed the tag live, and the
   final cleanup was skipped because the answer counted as streamed.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from ai.assistant import agentic

pytestmark = pytest.mark.unit


def test_an_unclosed_call_is_malformed_not_an_answer():
    call = agentic.parse_tool_call('<tool_call>{"tool": "risk_status", "params": {')
    assert call is not None and call.get("malformed") is True


def test_a_fenced_call_naming_a_tool_is_read_as_that_call():
    call = agentic.parse_tool_call('```json\n{"tool": "platform_status", "params": {}}\n```')
    assert call is not None and call["tool"] == "platform_status" and not call.get("malformed")


def test_a_fenced_block_that_is_not_a_call_stays_an_answer():
    assert agentic.parse_tool_call('```json\n{"equity": 100}\n```') is None


def test_strip_protocol_removes_closed_unclosed_and_fenced_calls():
    text = 'Here. <tool_call>{"tool":"x"}</tool_call> and <tool_call>{"tool": "y", "par'
    assert "<tool_call>" not in agentic.strip_protocol(text)
    assert agentic.strip_protocol('```json\n{"tool": "risk_status"}\n```').strip() == ""


class _Agent:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.last_error = None
        self.last_response = SimpleNamespace(provider="ollama", model="t", downgraded_from=None, downgrade_reason=None)
        self.remembered = []

    async def stream_chat(self, message, images=(), **kwargs):
        for piece in self.scripts.pop(0):
            await asyncio.sleep(0)
            yield piece

    async def chat(self, message, images=(), **kwargs):
        return "".join(self.scripts.pop(0))

    def remember_exchange(self, message, answer, *, images=0):
        self.remembered.append(answer)


class _Caller:
    subject = "user-1"


class _Bus:
    def invoke(self, action, **kwargs):
        return SimpleNamespace(value={"available": True})


def _stream(agent):
    emitted: list[str] = []

    async def run():
        async def emit(piece):
            emitted.append(piece)

        return await agentic.converse_with_tools_stream(agent, "q", (), _Caller(), emit=emit, bus=_Bus(), timeout_s=5.0)

    final, _tools = asyncio.run(run())
    return "".join(emitted), final


def test_prose_then_a_call_never_streams_the_tag():
    agent = _Agent([["Let me check. ", "<tool_", 'call>{"tool":"risk_status","params":{}}</tool_call>']])
    shown, final = _stream(agent)
    assert "<tool" not in shown
    assert "<tool_call>" not in final
    assert agent.remembered and "<tool_call>" not in agent.remembered[-1]


def test_an_unclosed_call_is_never_shown_or_saved_on_the_stream_path():
    agent = _Agent([['<tool_call>{"tool": "risk_status", "par'], ["I could not look that up."]])
    shown, final = _stream(agent)
    assert "<tool_call>" not in shown and "<tool_call>" not in final


def test_an_unclosed_call_is_never_returned_on_the_buffered_path():
    agent = _Agent([['<tool_call>{"tool": "risk_status", "par'], ["Plain answer."]])

    async def run():
        return await agentic.converse_with_tools(agent, "q", (), _Caller(), bus=_Bus(), timeout_s=5.0)

    final, _tools = asyncio.run(run())
    assert "<tool_call>" not in final
