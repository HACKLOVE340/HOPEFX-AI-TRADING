"""GET /api/chat/status lists every model that could answer, with its state.

Owner decision 2026-12-07, item 4: the owner must be able to see, on the
sandbox, which model is answering and why the others are not — ready, not
configured, unreachable, not pulled, or slow, with the measured probe time.
Before this the status named only the first leg the chain would try, whether
or not that model was pulled or had just timed out.

Readiness is read from measurements already taken (the cached server probe and
the last real attempt per model). The status never generates text to find out.
"""

from __future__ import annotations

import pytest

from ai.gateway.chain import ChainLeg

OWNER = "hopefx-assistant:trial"
STOCK = "llama3.2:3b"


class _Ollama:
    provider = "ollama"


@pytest.fixture(autouse=True)
def _local_only(monkeypatch):
    from ai.gateway import breakers, chain

    breakers.reset_for_testing()
    monkeypatch.setattr(chain, "_read_saved_policy", lambda: (None, "no saved egress policy"))
    monkeypatch.setattr(chain, "_local_is_ready", lambda: True)
    monkeypatch.setattr("ai.assistant.routing.providers", lambda: {"ollama": _Ollama()})
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("LOCAL_MODEL_FALLBACKS", raising=False)
    monkeypatch.setenv("OLLAMA_MODEL", OWNER)
    monkeypatch.setenv("LOCAL_MODEL_NAMES", STOCK)
    from ai.gateway import client

    getattr(client, "reset_leg_outcomes", lambda: None)()
    yield
    getattr(client, "reset_leg_outcomes", lambda: None)()
    breakers.reset_for_testing()


def _probe(monkeypatch, *, reachable=True, took_s=0.04, models=(OWNER, STOCK)):
    monkeypatch.setattr(
        "ai.local_model.last_probe",
        lambda: {
            "reachable": reachable,
            "detail": None if reachable else "ollama unreachable (timeout)",
            "measured_at": 0.0,
            "age_s": 1.0,
            "took_s": took_s,
            "cached_for_s": 15.0,
            "models": list(models) if models is not None else None,
        },
    )


def _states(status):
    return {(c["provider"], c["model"]): c for c in status["candidates"]}


def test_every_local_model_is_listed_and_the_first_ready_one_answers(monkeypatch):
    from ai.assistant.routing import routing_status

    _probe(monkeypatch)
    status = routing_status()
    rows = _states(status)
    assert [(c["provider"], c["model"]) for c in status["candidates"]] == [("ollama", OWNER), ("ollama", STOCK)]
    assert rows[("ollama", OWNER)]["state"] == "ready"
    assert rows[("ollama", OWNER)]["answering"] is True
    assert rows[("ollama", STOCK)]["answering"] is False
    assert rows[("ollama", OWNER)]["probe_ms"] == pytest.approx(40.0)


def test_a_model_the_server_does_not_have_is_not_pulled(monkeypatch):
    from ai.assistant.routing import routing_status

    _probe(monkeypatch, models=(STOCK,))
    rows = _states(routing_status())
    assert rows[("ollama", OWNER)]["state"] == "not_pulled"
    assert rows[("ollama", STOCK)]["state"] == "ready"
    assert rows[("ollama", STOCK)]["answering"] is True


def test_a_tag_suffix_is_the_same_model(monkeypatch):
    from ai.assistant.routing import routing_status

    monkeypatch.setenv("OLLAMA_MODEL", "llama3")
    _probe(monkeypatch, models=("llama3:latest", STOCK))
    assert _states(routing_status())[("ollama", "llama3")]["state"] == "ready"


def test_an_unreachable_server_makes_every_local_model_unreachable(monkeypatch):
    from ai.assistant.routing import routing_status

    _probe(monkeypatch, reachable=False, models=None)
    status = routing_status()
    assert {c["state"] for c in status["candidates"]} == {"unreachable"}
    assert not any(c["answering"] for c in status["candidates"])


def test_a_model_that_just_timed_out_is_slow_and_the_next_answers(monkeypatch):
    from ai.assistant.routing import routing_status
    from ai.gateway.client import GatewayClient, ModelRequest, ProviderError
    from ai.gateway.adapters import AdapterResult

    class Fake:
        provider = "ollama"
        supports_streaming = False

        def complete(self, *, model, prompt, timeout_s, images=(), sampling=None):
            if model == OWNER:
                raise ProviderError("timeout", provider="ollama", model=model)
            return AdapterResult(text="ok", tokens_in=1, tokens_out=1, cost_usd=0.0)

    monkeypatch.setattr("ai.gateway.client._cache_is_permitted", lambda: False)
    GatewayClient({"ollama": Fake()}).call_sync(ModelRequest(prompt="status probe turn", timeout_s=2.0), operator="a")

    _probe(monkeypatch)
    rows = _states(routing_status())
    assert rows[("ollama", OWNER)]["state"] == "slow"
    assert rows[("ollama", OWNER)]["last_attempt"]["reason"] == "timeout"
    assert rows[("ollama", STOCK)]["state"] == "ready"
    assert rows[("ollama", STOCK)]["last_attempt"]["reason"] == "served"
    assert rows[("ollama", STOCK)]["answering"] is True


def test_a_slow_probe_is_reported_slow(monkeypatch):
    from ai.assistant.routing import routing_status

    _probe(monkeypatch, took_s=2.5)
    assert {c["state"] for c in routing_status()["candidates"]} == {"slow"}


def test_hosted_vendors_with_a_key_are_listed_as_blocked_not_used(monkeypatch):
    from ai.assistant.routing import routing_status

    _probe(monkeypatch)
    monkeypatch.setattr("ai.gateway.chain._credentialed_providers", lambda: frozenset({"anthropic", "ollama"}))
    rows = _states(routing_status())
    blocked = [c for key, c in rows.items() if key[0] == "anthropic"]
    assert blocked and blocked[0]["state"] == "blocked_by_egress"
    assert blocked[0]["answering"] is False


def test_status_never_carries_a_url_or_key(monkeypatch):
    from ai.assistant.routing import routing_status

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    _probe(monkeypatch)
    text = repr(routing_status()["candidates"])
    assert "http" not in text and "11434" not in text


def test_the_chat_status_route_returns_the_candidates(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api import chat
    from api.auth import TokenPayload, get_current_user

    _probe(monkeypatch)
    monkeypatch.setattr(chat, "_fallback_status", lambda: {"available": True})
    app = FastAPI()
    app.include_router(chat.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="owner", role="superadmin")
    body = TestClient(app).get("/api/chat/status").json()
    assert [c["model"] for c in body["candidates"]] == [OWNER, STOCK]
    assert body["candidates"][0]["state"] == "ready"


def test_legs_are_chain_legs():
    # Guard for the fixture: the chain still resolves both local models.
    from ai.gateway.chain import resolve_chain

    assert resolve_chain("reasoning") == (ChainLeg("ollama", OWNER), ChainLeg("ollama", STOCK))
