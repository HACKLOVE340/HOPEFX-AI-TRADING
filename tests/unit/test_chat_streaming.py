# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _Agent:
    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.last_error = None
        self.last_response = SimpleNamespace(
            provider="ollama",
            model="local-test",
            downgraded_from=None,
            downgrade_reason=None,
        )
        self.remembered = []

    async def stream_chat(self, message, images=(), **kwargs):
        script = self.scripts.pop(0)
        for piece in script:
            await asyncio.sleep(0)
            yield piece

    def remember_exchange(self, message, answer, *, images=0):
        self.remembered.append((message, answer, images))


class _Caller:
    subject = "user-1"


class _Bus:
    def __init__(self):
        self.calls = []

    def invoke(self, action, **kwargs):
        self.calls.append((action, kwargs))
        return SimpleNamespace(value={"available": True, "status": "ok"})


def test_agentic_chat_streams_a_direct_answer_in_pieces():
    from ai.assistant.agentic import converse_with_tools_stream

    emitted = []
    agent = _Agent([["Gold ", "is ", "steady."]])

    async def run():
        async def emit(piece):
            emitted.append(piece)

        return await converse_with_tools_stream(
            agent,
            "What is happening?",
            (),
            _Caller(),
            emit=emit,
            bus=_Bus(),
            timeout_s=5.0,
        )

    final, tools = asyncio.run(run())
    assert "".join(emitted) == "Gold is steady."
    assert final == "Gold is steady."
    assert tools == []
    assert agent.remembered[-1][1] == final


def test_tool_protocol_is_never_streamed_into_the_ui():
    from ai.assistant.agentic import converse_with_tools_stream

    emitted = []
    bus = _Bus()
    agent = _Agent(
        [
            ["<tool_", 'call>{"tool":"platform_status","params":{}}</tool_call>'],
            ["Platform ", "is healthy."],
        ]
    )

    async def run():
        async def emit(piece):
            emitted.append(piece)

        return await converse_with_tools_stream(
            agent,
            "Is the platform healthy?",
            (),
            _Caller(),
            emit=emit,
            bus=bus,
            timeout_s=5.0,
        )

    final, tools = asyncio.run(run())
    assert "<tool_call>" not in "".join(emitted)
    assert "".join(emitted) == "Platform is healthy."
    assert final == "Platform is healthy."
    assert bus.calls and bus.calls[0][0] == "assistant.platform_status"
    assert tools and tools[0]["tool"] == "assistant.platform_status"


def test_service_streams_plain_chat_without_buffering(monkeypatch):
    from ai.assistant import service

    monkeypatch.setenv("CHAT_TOOLS_ENABLED", "false")
    emitted = []
    agent = _Agent([["one ", "two ", "three"]])
    agent._platform_context = lambda _: "context"

    async def run():
        async def emit(piece):
            emitted.append(piece)

        return await service.converse_stream(agent, "hello", emit=emit)

    reply = asyncio.run(run())
    assert emitted == ["one ", "two ", "three"]
    assert reply.text == "one two three"
    assert reply.mode == "model"
