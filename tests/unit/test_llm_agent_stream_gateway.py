# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""brain.llm_agent streaming: the gateway-to-asyncio bridge and the stream_chat turn.

No vendor is contacted. The gateway client is replaced by a double that yields
chunks, reports completion, or raises the same exception types the real gateway
raises, so each error maps to the agent's user-facing reason.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.gateway import adapters
import ai.gateway.client as gw
from ai.guardrails.output import GuardrailViolation
from brain.llm_agent import LLMAgent


class _FakeClient:
    """Stands in for GatewayClient. Behaviour is set per test via class attributes."""

    pieces: list = []
    error: BaseException | None = None
    response = None

    def __init__(self, providers):
        self.providers = providers

    def stream_sync(self, request, *, operator, on_complete):
        type(self).last_request = request
        yield from list(type(self).pieces)
        if type(self).error is not None:
            raise type(self).error
        if type(self).response is not None:
            on_complete(type(self).response)


@pytest.fixture(autouse=True)
def _gateway(monkeypatch):
    _FakeClient.pieces = []
    _FakeClient.error = None
    _FakeClient.response = None
    monkeypatch.setattr(adapters, "build_providers", lambda: {"fake": object()})
    monkeypatch.setattr(gw, "GatewayClient", _FakeClient)
    yield


def _agent() -> LLMAgent:
    return LLMAgent(operator="tester", api_key="sk-test-not-used")  # pragma: allowlist secret


async def _collect(agen) -> list[str]:
    out = []
    async for piece in agen:
        out.append(piece)
    return out


@pytest.mark.asyncio
async def test_streamed_pieces_arrive_in_order_and_are_accounted():
    _FakeClient.pieces = ["Hello", " ", "world"]
    _FakeClient.response = SimpleNamespace(cached=False, cost_usd=0.02)
    agent = _agent()
    chunks = await _collect(agent._stream_gateway([{"role": "user", "content": "hi"}]))
    assert chunks == ["Hello", " ", "world"]
    assert agent.last_error is None
    assert agent.model_calls == 1
    assert agent.spent_usd == pytest.approx(0.02)


@pytest.mark.asyncio
async def test_a_cached_answer_costs_nothing_and_empty_pieces_are_not_yielded():
    _FakeClient.pieces = ["", "ok"]
    _FakeClient.response = SimpleNamespace(cached=True, cost_usd=0.5)
    agent = _agent()
    chunks = await _collect(agent._stream_gateway([{"role": "user", "content": "hi"}]))
    assert chunks == ["ok"]
    assert agent.spent_usd == 0.0
    assert agent.model_calls == 1


@pytest.mark.asyncio
async def test_an_empty_prompt_is_refused_before_any_call():
    agent = _agent()
    assert await _collect(agent._stream_gateway([{"role": "user", "content": "   "}])) == []
    assert agent.last_error == "LLM call failed: no prompt content"


@pytest.mark.asyncio
async def test_no_configured_vendor_is_reported_not_silently_empty(monkeypatch):
    monkeypatch.setattr(adapters, "build_providers", lambda: {})
    agent = _agent()
    assert await _collect(agent._stream_gateway([{"role": "user", "content": "hi"}])) == []
    assert agent.last_error == "No LLM vendor is configured"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (GuardrailViolation("unsafe output"), "Guardrail refused the prompt"),
        (gw.BudgetExceeded("daily cap"), "Model budget exhausted"),
        (gw.ProviderError("rate_limited", provider="fake"), "LLM call failed: rate_limited"),
        (gw.NoProviderAvailable("all legs down"), "No LLM vendor answered"),
        (ValueError("surprise"), "LLM call failed: ValueError"),
    ],
)
async def test_each_gateway_failure_maps_to_its_user_facing_reason(exc, expected):
    _FakeClient.pieces = ["partial"]
    _FakeClient.error = exc
    agent = _agent()
    chunks = await _collect(agent._stream_gateway([{"role": "user", "content": "hi"}]))
    assert chunks == ["partial"]
    assert agent.last_error.startswith(expected)
    assert agent.last_response is None
    assert agent.model_calls == 0  # a failed turn is not a model call


@pytest.mark.asyncio
async def test_an_invalid_timeout_is_refused_with_a_reason(monkeypatch):
    agent = _agent()

    def _refuse(*a, **k):
        raise ValueError("timeout out of range")

    monkeypatch.setattr(gw, "ModelRequest", _refuse)
    assert await _collect(agent._stream_gateway([{"role": "user", "content": "hi"}])) == []
    assert agent.last_error.startswith("LLM call refused")


@pytest.mark.asyncio
async def test_stream_chat_yields_the_answer_and_records_both_turns(monkeypatch):
    _FakeClient.pieces = ["Gold ", "is ", "up."]
    _FakeClient.response = SimpleNamespace(cached=False, cost_usd=0.0)
    agent = _agent()
    monkeypatch.setattr(agent, "_fetch_rag_context", _async_value(""))
    monkeypatch.setattr(agent, "_build_live_context", lambda: "")
    chunks = await _collect(agent.stream_chat("How is gold?"))
    assert "".join(chunks) == "Gold is up."
    roles = [m["role"] for m in agent._history]
    assert roles[-2:] == ["user", "assistant"]
    assert agent._history[-1]["content"] == "Gold is up."


@pytest.mark.asyncio
async def test_stream_chat_does_not_persist_a_scratch_turn(monkeypatch):
    _FakeClient.pieces = ["plan"]
    _FakeClient.response = SimpleNamespace(cached=False, cost_usd=0.0)
    agent = _agent()
    monkeypatch.setattr(agent, "_fetch_rag_context", _async_value(""))
    monkeypatch.setattr(agent, "_build_live_context", lambda: "")
    before = _turns(agent)
    await _collect(agent.stream_chat("plan it", persist=False))
    assert _turns(agent) == before


@pytest.mark.asyncio
async def test_stream_chat_with_an_error_persists_nothing(monkeypatch):
    _FakeClient.pieces = []
    _FakeClient.error = gw.NoProviderAvailable("down")
    agent = _agent()
    monkeypatch.setattr(agent, "_fetch_rag_context", _async_value(""))
    monkeypatch.setattr(agent, "_build_live_context", lambda: "")
    before = _turns(agent)
    await _collect(agent.stream_chat("anything"))
    assert agent.last_error is not None
    assert _turns(agent) == before


def _turns(agent) -> list:
    """Conversation turns only: the system prompt is seeded on first use and is not a turn."""
    return [m for m in agent._history if m.get("role") != "system"]


def _async_value(value):
    async def _inner(*_a, **_k):
        return value

    return _inner
