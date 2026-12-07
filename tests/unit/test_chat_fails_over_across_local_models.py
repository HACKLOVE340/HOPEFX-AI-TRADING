"""The assistant answers with whichever local model is ready, not only one.

Owner decision 2026-12-07: "our personal model and Ollama is always
available" — the owner's own model (a GGUF imported into Ollama, named by
`llm_local_model` / `OLLAMA_MODEL`) and stock Ollama models are all candidates,
and a slow or failed one hands the turn to the next without a user-visible
error. Hosted vendors stay behind the egress policy (§A22).

Measured before the change: under the local-only policy `resolve_chain`
returned exactly ONE leg, the request had one deadline that the first leg could
spend entirely, and the circuit breaker was keyed on the provider, so four bad
turns on one local model took every local model out of rotation.

These go through the real `resolve_chain` with the unsaved (local-only)
policy; only the Ollama transport is replaced.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator

import pytest

from ai.gateway.adapters import AdapterResult, StreamChunk
from ai.gateway.client import ProviderError

OWNER = "hopefx-assistant:trial"
STOCK = "llama3.2:3b"


class FakeOllama:
    """Two local models on one fake server.

    `slow` models consume the whole time they are handed, then time out —
    exactly what a CPU model mid prompt-evaluation does. `down` models fail at
    once, the way an unpulled model's 404 does.
    """

    provider = "ollama"
    supports_streaming = True

    def __init__(self, *, slow=(), down=(), answer_after_s=0.0):
        self.slow = set(slow)
        self.down = set(down)
        self.answer_after_s = answer_after_s
        self.calls: list[tuple[str, float]] = []

    def _gate(self, model: str, timeout_s: float) -> None:
        self.calls.append((model, timeout_s))
        if model in self.down:
            raise ProviderError("provider_unavailable", provider="ollama", model=model)
        if model in self.slow:
            time.sleep(min(timeout_s, 3.0))
            raise ProviderError("timeout", provider="ollama", model=model)
        if self.answer_after_s:
            if timeout_s < self.answer_after_s:
                time.sleep(timeout_s)
                raise ProviderError("timeout", provider="ollama", model=model)
            time.sleep(self.answer_after_s)

    def stream(self, *, model: str, prompt: str, timeout_s: float, images=()) -> Iterator[StreamChunk]:
        self._gate(model, timeout_s)
        yield StreamChunk(text=f"answered by {model}", tokens_in=3, tokens_out=3)

    def complete(self, *, model: str, prompt: str, timeout_s: float, images=(), sampling=None) -> AdapterResult:
        self._gate(model, timeout_s)
        return AdapterResult(text=f"answered by {model}", tokens_in=3, tokens_out=3, cost_usd=0.0)


@pytest.fixture(autouse=True)
def _local_only(monkeypatch):
    from ai.gateway import breakers, chain

    breakers.reset_for_testing()
    # The real unsaved-policy path: no saved egress policy means local only.
    monkeypatch.setattr(chain, "_read_saved_policy", lambda: (None, "no saved egress policy"))
    monkeypatch.setattr(chain, "_local_is_ready", lambda: True)
    monkeypatch.setattr("ai.gateway.client._cache_is_permitted", lambda: False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("LOCAL_MODEL_FALLBACKS", raising=False)
    monkeypatch.setenv("OLLAMA_MODEL", OWNER)
    monkeypatch.setenv("LOCAL_MODEL_NAMES", STOCK)
    yield
    breakers.reset_for_testing()


def _request(prompt: str, **extra):
    from ai.gateway.client import ModelRequest

    return ModelRequest(role="reasoning", prompt=prompt, **extra)


# ── the chain ────────────────────────────────────────────────────────────────


def test_local_only_lists_the_owners_model_then_ollamas():
    from ai.gateway.chain import ChainLeg, resolve_chain

    legs = resolve_chain("reasoning")
    assert legs == (ChainLeg("ollama", OWNER), ChainLeg("ollama", STOCK))
    assert {leg.provider for leg in legs} == {"ollama"}, "local-only must not admit a hosted leg"


def test_extra_local_models_can_be_named_without_being_pulled(monkeypatch):
    from ai.gateway.chain import resolve_chain

    monkeypatch.setenv("LOCAL_MODEL_FALLBACKS", f"qwen2.5:3b, {STOCK}, ")
    assert [leg.model for leg in resolve_chain("reasoning")] == [OWNER, STOCK, "qwen2.5:3b"]


def test_one_configured_model_is_one_leg(monkeypatch):
    from ai.gateway.chain import ChainLeg, resolve_chain

    monkeypatch.delenv("LOCAL_MODEL_NAMES", raising=False)
    assert resolve_chain("reasoning") == (ChainLeg("ollama", OWNER),)


def test_vision_keeps_its_single_vision_leg():
    from ai.gateway.chain import resolve_chain

    assert [leg.model for leg in resolve_chain("vision")] == ["llava"]


# ── failover inside one request ──────────────────────────────────────────────


def test_a_slow_first_model_hands_the_stream_to_the_next():
    from ai.gateway.client import GatewayClient

    fake = FakeOllama(slow={OWNER})
    seen: dict = {}
    started = time.perf_counter()
    text = "".join(
        GatewayClient({"ollama": fake}).stream_sync(
            _request("explain a stop loss", timeout_s=4.0, leg_timeout_s=0.3),
            operator="alice",
            on_complete=lambda r: seen.setdefault("response", r),
        )
    )
    elapsed = time.perf_counter() - started

    assert text == f"answered by {STOCK}"
    assert seen["response"].model == STOCK
    assert [a["reason"] for a in seen["response"].attempts][0] == "timeout"
    assert fake.calls[0] == (OWNER, pytest.approx(0.3, abs=0.05))
    assert elapsed < 3.0, f"the slow model held the turn for {elapsed:.1f}s"


def test_a_slow_first_model_hands_the_buffered_call_to_the_next():
    from ai.gateway.client import GatewayClient

    fake = FakeOllama(slow={OWNER})
    response = GatewayClient({"ollama": fake}).call_sync(
        _request("explain a margin call", timeout_s=4.0, leg_timeout_s=0.3), operator="alice"
    )
    assert (response.model, response.text) == (STOCK, f"answered by {STOCK}")
    assert response.downgraded_from == OWNER


def test_the_cap_never_cuts_the_last_model_that_could_answer(monkeypatch):
    from ai.gateway.client import GatewayClient

    monkeypatch.delenv("LOCAL_MODEL_NAMES", raising=False)
    fake = FakeOllama(answer_after_s=0.4)
    response = GatewayClient({"ollama": fake}).call_sync(
        _request("explain leverage", timeout_s=3.0, leg_timeout_s=0.1), operator="alice"
    )
    assert response.model == OWNER, "a single model must get the whole deadline"


def test_a_failing_model_does_not_take_the_other_out_of_rotation():
    from ai.gateway.client import GatewayClient

    fake = FakeOllama(down={OWNER})
    client = GatewayClient({"ollama": fake})
    served = [client.call_sync(_request(f"turn {i}", timeout_s=2.0), operator="alice").model for i in range(6)]
    assert served == [STOCK] * 6


# ── the chat route ───────────────────────────────────────────────────────────


@pytest.fixture()
def chat_route(monkeypatch, tmp_path):
    import sqlalchemy as sa
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from ai.assistant.conversations import ConversationStore
    from api import chat
    from api.auth import TokenPayload, get_current_user
    from database.assistant_models import AssistantConversation, AssistantMessage

    engine = sa.create_engine(f"sqlite:///{tmp_path / 'chat.db'}")
    AssistantConversation.__table__.create(engine)
    AssistantMessage.__table__.create(engine)
    monkeypatch.setattr(chat, "_conversations", lambda: ConversationStore(sessionmaker(bind=engine)))
    monkeypatch.setenv("CHAT_TOOLS_ENABLED", "false")
    monkeypatch.setenv("CHAT_TIMEOUT_S", "12")
    monkeypatch.setenv("CHAT_LEG_TIMEOUT_S", "0.4")
    monkeypatch.setattr("ai.memory.conversation.try_remember_user_message", lambda **_: None)
    monkeypatch.setattr("ai.memory.conversation.try_remember_assistant_reply", lambda **_: None)
    monkeypatch.setattr("ai.memory.tiers.end_turn", lambda *_a, **_k: None)
    monkeypatch.setattr("ai.assistant.workbench.conversation_message", lambda message, *_a, **_k: message)
    monkeypatch.setattr("ai.assistant.service.record_component_experience_output", lambda **_: None)
    chat._agents.clear()
    chat._agent_locks.clear()

    def install(fake):
        monkeypatch.setattr("ai.gateway.adapters.build_providers", lambda: {"ollama": fake})

    app = FastAPI()
    app.include_router(chat.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="alice", role="starter")
    yield TestClient(app, raise_server_exceptions=False), install
    chat._agents.clear()
    chat._agent_locks.clear()


def _turn(client, message: str):
    response = client.post("/api/chat/stream", json={"message": message})
    assert response.status_code == 200, response.text
    frames = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    conv = frames[0]["conversation_id"]
    saved = client.get(f"/api/chat/conversations/{conv}").json()["messages"][-1]
    return frames, saved


def test_the_saved_reply_names_the_model_that_actually_answered(chat_route):
    client, install = chat_route
    install(FakeOllama(slow={OWNER}))

    frames, saved = _turn(client, "how does a trailing stop work?")

    done = next(f for f in frames if f["type"] == "done")
    assert not any(f["type"] == "error" for f in frames)
    assert done["model"] == STOCK and done["mode"] == "model"
    assert (saved["status"], saved["mode"], saved["model"]) == ("complete", "model", STOCK)
    assert saved["content"] == f"answered by {STOCK}"


def test_with_every_model_down_the_retrieval_answer_says_so(chat_route):
    client, install = chat_route
    install(FakeOllama(down={OWNER, STOCK}))

    frames, saved = _turn(client, "how does a trailing stop work?")

    assert not any(f["type"] == "error" for f in frames)
    assert saved["status"] == "complete"
    assert saved["mode"] == "offline"
    assert saved["model"] is None
    assert saved["content"].strip()
