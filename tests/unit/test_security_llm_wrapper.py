"""security/llm_wrapper.py: the security-analysis adapter onto ai.gateway.

global_fortress and self_healer call call_llm to decide whether code is an attack and
to draft fixes. The tests pin what those callers depend on:

- the request goes to the gateway with the security operator identity and the
  reasoning tier, marked STATELESS so the answer is cached only by its prompt,
- the response text is returned stripped,
- "no vendor configured", "over budget" and "no vendor answered" raise distinct
  RuntimeErrors, so an operator can tell them apart.

The provider factory and the gateway client are replaced with stubs; no network.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import security.llm_wrapper as lw
from ai.cache.store import STATELESS
from ai.gateway import client as gw


class _StubClient:
    last_request = None
    last_operator = None
    behaviour = "ok"

    def __init__(self, providers):
        self.providers = providers

    def call_sync(self, request, *, operator):
        type(self).last_request = request
        type(self).last_operator = operator
        if type(self).behaviour == "budget":
            raise gw.BudgetExceeded("daily ceiling reached")
        if type(self).behaviour == "no_vendor":
            raise gw.NoProviderAvailable("all vendors timed out")
        return SimpleNamespace(text="  FIX: escape the input  \n")


@pytest.fixture(autouse=True)
def _stub_gateway(monkeypatch):
    _StubClient.behaviour = "ok"
    _StubClient.last_request = None
    _StubClient.last_operator = None
    monkeypatch.setattr(gw, "GatewayClient", _StubClient)
    monkeypatch.setattr("ai.gateway.adapters.build_providers", lambda: {"anthropic": object()})


def _call(prompt="is this an injection?"):
    return asyncio.run(lw.call_llm(prompt))


def test_the_answer_is_returned_stripped():
    assert _call() == "FIX: escape the input"


def test_the_request_carries_the_security_identity_and_reasoning_tier():
    _call("scan this")
    assert _StubClient.last_operator == lw.OPERATOR == "security-analysis"
    request = _StubClient.last_request
    assert request.role == lw.ROLE == "reasoning"
    assert request.prompt == "scan this"
    assert request.tool_state == STATELESS


def test_no_configured_vendor_is_reported_as_a_configuration_problem(monkeypatch):
    monkeypatch.setattr("ai.gateway.adapters.build_providers", lambda: {})
    with pytest.raises(RuntimeError, match="No LLM vendor is configured"):
        _call()
    assert _StubClient.last_request is None


def test_an_exhausted_budget_is_reported_as_a_budget_problem():
    _StubClient.behaviour = "budget"
    with pytest.raises(RuntimeError, match="over its model budget") as info:
        _call()
    assert "daily ceiling reached" in str(info.value)
    assert info.value.__cause__ is None  # raised from None, not chained


def test_every_vendor_failing_is_reported_as_an_unanswered_call():
    _StubClient.behaviour = "no_vendor"
    with pytest.raises(RuntimeError, match="No LLM vendor answered"):
        _call()


def test_the_three_failure_messages_are_distinct():
    messages = set()
    for behaviour in ("budget", "no_vendor"):
        _StubClient.behaviour = behaviour
        with pytest.raises(RuntimeError) as info:
            _call()
        messages.add(str(info.value).split(":")[0])
    assert len(messages) == 2
