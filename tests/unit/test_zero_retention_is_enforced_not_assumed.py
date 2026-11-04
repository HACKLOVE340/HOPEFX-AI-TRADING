# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""BOPS row 15: zero retention is enforced on the legs, not asserted in a doc.

The failure mode this file exists to prevent has a specific shape: a platform
says conversations are not retained, the claim lives in a docstring, and the
routing underneath sends every prompt to whichever vendor answered fastest.

So the tests split in two:

*   the **policy** answers honestly — nothing is zero-retention unless the
    transport makes it so (local) or the deployment wrote the contract down;
*   the **router** acts on it — a leg that does not qualify is skipped and named
    in the attempt list, and when nothing qualifies the call is refused rather
    than sent.

Both directions are asserted, because a policy that is consulted nowhere passes
a policy test and changes no behaviour.
"""

from __future__ import annotations

import pytest

from ai.gateway import audit as audit_mod
from ai.gateway import budget as budget_mod
from ai.gateway import retention
from ai.gateway.client import GatewayClient, ModelRequest, NoProviderAvailable


class _Stub:
    """A provider that answers, and counts how often it was asked."""

    def __init__(self, text: str = "answered", posture: str | None = None) -> None:
        self._text = text
        self.calls = 0
        if posture is not None:
            self.retention_posture = posture

    def complete(self, *, model: str, prompt: str, timeout_s: float) -> object:
        self.calls += 1
        return type("R", (), {"text": self._text, "tokens_in": 10, "tokens_out": 5, "cost_usd": 0.01})()


@pytest.fixture(autouse=True)
def _clean(monkeypatch) -> None:
    from ai.gateway import chain

    monkeypatch.setattr(chain, "_stored_config", lambda: {"llm_local_only": False})
    monkeypatch.delenv("AI_ZERO_RETENTION", raising=False)
    monkeypatch.delenv("AI_ZERO_RETENTION_PROVIDERS", raising=False)
    audit_mod.reset_for_testing()
    budget_mod.reset_for_testing()


def _request() -> ModelRequest:
    return ModelRequest(role="reasoning", prompt="what is the regime?")


def _chain(*legs: tuple[str, str], monkeypatch) -> None:
    """Pin the chain, so a test measures the retention rule and not the vendor list.

    `resolve_chain` reads the saved egress policy and answers differently on a
    deployment with no keys than on one with three, which would make these tests
    assertions about the environment.
    """
    from ai.gateway.chain import ChainLeg

    monkeypatch.setattr(
        "ai.gateway.client.resolve_chain",
        lambda role: tuple(ChainLeg(provider, model) for provider, model in legs),
    )


# --------------------------------------------------------------------------
# The policy: what is zero, and what is only claimed
# --------------------------------------------------------------------------


def test_the_requirement_is_off_unless_the_deployment_asks_for_it(monkeypatch):
    assert retention.is_required() is False
    monkeypatch.setenv("AI_ZERO_RETENTION", "1")
    assert retention.is_required() is True


def test_a_hosted_vendor_is_not_zero_retention_by_default():
    """The adapter makes no promise, so the platform repeats none."""
    assert retention.posture_of("anthropic") == "standard"
    assert retention.posture_of("openai") == "standard"


def test_a_local_vendor_is_zero_by_construction():
    assert retention.posture_of("ollama") == "zero"


def test_a_declared_contract_makes_a_vendor_zero(monkeypatch):
    monkeypatch.setenv("AI_ZERO_RETENTION_PROVIDERS", "Anthropic, openai")
    assert retention.posture_of("anthropic") == "zero"
    assert retention.posture_of("openai") == "zero"
    assert retention.posture_of("google") == "standard"


def test_an_adapter_that_declares_a_posture_is_believed_over_the_environment(monkeypatch):
    monkeypatch.setenv("AI_ZERO_RETENTION_PROVIDERS", "ollama")
    assert retention.posture_of("ollama", _Stub(posture="standard")) == "standard"


def test_an_unknown_posture_string_is_ignored_rather_than_guessed():
    assert retention.posture_of("anthropic", _Stub(posture="problably-fine")) == "standard"


def test_the_state_says_what_is_enforced_and_what_is_not():
    state = retention.state()

    assert state["required"] is False
    assert state["enforced"] == "which legs a prompt is sent to"
    assert "retention term" in str(state["not_enforced"])


# --------------------------------------------------------------------------
# The router: the policy is consulted, and a refusal is a refusal
# --------------------------------------------------------------------------


def test_without_the_requirement_a_hosted_leg_still_answers(monkeypatch):
    _chain(("anthropic", "claude-opus-5"), monkeypatch=monkeypatch)
    stub = _Stub("from-hosted")
    client = GatewayClient(providers={"anthropic": stub})

    response = client.call_sync(_request(), operator="op-1")

    assert response.text == "from-hosted"
    assert stub.calls == 1


def test_with_the_requirement_a_hosted_leg_is_skipped_and_named(monkeypatch):
    monkeypatch.setenv("AI_ZERO_RETENTION", "1")
    _chain(("anthropic", "claude-opus-5"), ("ollama", "llama3"), monkeypatch=monkeypatch)
    hosted, local = _Stub("from-hosted"), _Stub("from-local", posture="zero")
    client = GatewayClient(providers={"anthropic": hosted, "ollama": local})

    response = client.call_sync(_request(), operator="op-1")

    assert response.text == "from-local"
    assert hosted.calls == 0
    reasons = [a["reason"] for a in response.attempts]
    assert reasons[0] == "retention_not_zero"


def test_with_the_requirement_and_no_qualifying_leg_the_call_is_refused(monkeypatch):
    monkeypatch.setenv("AI_ZERO_RETENTION", "1")
    _chain(("anthropic", "claude-opus-5"), monkeypatch=monkeypatch)
    hosted = _Stub("from-hosted")
    client = GatewayClient(providers={"anthropic": hosted})

    with pytest.raises(NoProviderAvailable) as raised:
        client.call_sync(_request(), operator="op-1")

    assert "retention_not_zero" in str(raised.value)
    assert hosted.calls == 0


def test_a_declared_leg_is_used_under_the_requirement(monkeypatch):
    monkeypatch.setenv("AI_ZERO_RETENTION", "1")
    monkeypatch.setenv("AI_ZERO_RETENTION_PROVIDERS", "anthropic")
    _chain(("anthropic", "claude-opus-5"), monkeypatch=monkeypatch)
    hosted = _Stub("from-declared")
    client = GatewayClient(providers={"anthropic": hosted})

    assert client.call_sync(_request(), operator="op-1").text == "from-declared"


def test_the_requirement_also_holds_on_the_streaming_path(monkeypatch):
    """A second entry point is how a control comes to run for half the traffic."""
    monkeypatch.setenv("AI_ZERO_RETENTION", "1")
    _chain(("anthropic", "claude-opus-5"), ("ollama", "llama3"), monkeypatch=monkeypatch)
    hosted, local = _Stub("from-hosted"), _Stub("from-local", posture="zero")
    client = GatewayClient(providers={"anthropic": hosted, "ollama": local})

    chunks = list(client.stream_sync(_request(), operator="op-1"))

    assert "".join(chunks) == "from-local"
    assert hosted.calls == 0


def test_the_requirement_covers_embeddings_too(monkeypatch):
    """An embedding is a prompt: the text leaves the machine and the vector is the record."""
    monkeypatch.setenv("AI_ZERO_RETENTION", "1")
    _chain(("openai", "text-embedding-3-large"), monkeypatch=monkeypatch)

    class _Embedder:
        calls = 0

        def embed(self, *, model: str, texts: list[str], timeout_s: float) -> object:
            _Embedder.calls += 1
            return type("R", (), {"vectors": [[0.1, 0.2]], "cost_usd": 0.0})

    client = GatewayClient(providers={"openai": _Embedder()})

    with pytest.raises(NoProviderAvailable) as raised:
        client.embed_sync(["the desk is long"], operator="op-1")

    assert "retention_not_zero" in str(raised.value)
    assert _Embedder.calls == 0


def test_an_unreadable_posture_is_treated_as_not_permitted(monkeypatch):
    """Fail closed: a policy that cannot be read is not a policy that allows."""
    monkeypatch.setenv("AI_ZERO_RETENTION", "1")
    _chain(("anthropic", "claude-opus-5"), monkeypatch=monkeypatch)

    class _Exploding:
        @property
        def retention_posture(self):
            raise RuntimeError("posture unavailable")

        def complete(self, **_kw):  # pragma: no cover - never reached
            raise AssertionError("a leg whose posture could not be read was used")

    provider = _Exploding()
    client = GatewayClient(providers={"anthropic": provider})

    with pytest.raises(NoProviderAvailable) as raised:
        client.call_sync(_request(), operator="op-1")

    assert "retention_unknown" in str(raised.value)
