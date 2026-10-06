# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every AI page answers through the one model chain — and knows the platform.

Reproduced on a live server on 2026-10-01 (``run.py --mode api``, a trader
token, a browser's CSRF double-submit), before any of this existed:

* ``POST /api/chat`` "What pages does this platform have and how does the kill
  switch work?" → a canned paragraph pointing at a "Risk page" the app does not
  have, plus "set ANTHROPIC_API_KEY or OPENAI_API_KEY". No model was asked. The
  route decided availability with ``api/brain.py::_detect_llm_backend``, which
  reads two environment variables and nothing else — so a deployment whose only
  model was Ollama, Google, or any OpenAI-compatible vendor could never chat,
  whatever the chain on the AI Core page said.
* ``POST /api/brain/generate-strategy`` → 503 "Set ANTHROPIC_API_KEY or
  OPENAI_API_KEY", by the same check. And ``LLMAgent.__init__`` raised without
  one of those two keys even though its calls already went through the gateway.
* ``GET /api/brain/status`` → returned ``_detect_llm_backend()``'s second value
  as ``"model"`` — which is the raw API key — to any signed-in browser.

Each test here drives the real route with the vendor boundary replaced by a
recording provider, and asserts on what the MODEL WAS SENT, not on the reply:
a reply can look right while the request behind it was wrong.
"""

from __future__ import annotations

import asyncio
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"a chart, honestly").decode()
SECRET = "sk-ant-THIS-MUST-NEVER-REACH-A-BROWSER-0123456789"  # pragma: allowlist secret

STRATEGY = (
    "from typing import Any, Optional\n"
    "from strategies.base import BaseStrategy, Signal, SignalType, StrategyConfig\n\n\n"
    "class GeneratedStrategy(BaseStrategy):\n"
    '    """RSI mean reversion."""\n\n'
    "    def __init__(self):\n"
    '        super().__init__(StrategyConfig(name="GeneratedStrategy", symbol="XAU_USD", timeframe="H1"))\n\n'
    "    def analyze(self, data: dict[str, Any]) -> dict[str, Any]:\n"
    '        return {"rsi": 50.0}\n\n'
    "    def generate_signal(self, analysis: dict[str, Any]) -> Optional[Signal]:\n"
    "        return None\n"
)


class _Result:
    def __init__(self, text: str) -> None:
        self.text, self.cost_usd, self.tokens_in, self.tokens_out = text, 0.0, 3, 4


class RecordingProvider:
    """A vendor boundary that records every request it is handed."""

    supports_streaming = False

    def __init__(self, name: str, *, sees: bool = False, reply: str | None = None) -> None:
        self.name = name
        self.supports_images = sees
        self.reply = reply
        self.calls: list[dict] = []

    def accepts_images(self, model: str) -> bool:
        return self.supports_images

    def complete(self, *, model, prompt, timeout_s, images=()):
        self.calls.append({"model": model, "prompt": prompt, "images": tuple(images)})
        if self.reply is not None:
            return _Result(self.reply)
        if "quantitative strategy engineer" in prompt:
            return _Result(STRATEGY)
        return _Result(f"answer from {self.name}/{model}")

    def probe(self, *, timeout_s: float = 5.0):
        return True, ""


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    from ai.assistant import knowledge
    from ai.gateway import breakers, budget
    from api import brain as brain_api
    from api import chat as chat_api

    for var in (
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
        "OLLAMA_BASE_URL",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr("ai.cache.store.shared_cache", lambda: None)
    budget.reset_for_testing()
    if hasattr(breakers, "reset_for_testing"):
        breakers.reset_for_testing()
    knowledge.reset_caches()
    brain_api._reset_chat_agents_for_test()
    chat_api._agents.clear()
    yield
    budget.reset_for_testing()
    brain_api._reset_chat_agents_for_test()
    chat_api._agents.clear()


def _install(
    monkeypatch, providers: dict, *, config: dict | None = None, local_ready: bool = False
):
    """Replace the vendor boundary and the saved platform config."""
    from ai.gateway import adapters

    monkeypatch.setattr(adapters, "build_providers", lambda: dict(providers))
    monkeypatch.setattr(
        "ai.gateway.chain._stored_config", lambda: dict(config or {"llm_local_only": False})
    )
    monkeypatch.setattr("ai.gateway.chain._local_is_ready", lambda: local_ready)
    monkeypatch.setattr(
        "ai.gateway.chain._credentialed_providers", lambda: frozenset(providers) - {"ollama"}
    )


@pytest.fixture()
def client():
    from api.auth import TokenPayload, get_current_user
    from api.brain import router as brain_router
    from api.chat import router as chat_router

    app = FastAPI()
    admin = TokenPayload(sub="owner-1", role="admin", email="owner@example.test")
    app.dependency_overrides[get_current_user] = lambda: admin
    app.include_router(chat_router)
    app.include_router(brain_router)
    with patch("api.db_store.db_get", return_value=None), patch("api.db_store.db_set"):
        yield TestClient(app, raise_server_exceptions=True)


# ── 1. routing: whatever the chain says answers, on every surface ───────────


def test_assistant_chat_is_answered_by_a_local_only_deployment(client, monkeypatch):
    """The owner's case: Ollama is the only model. It must answer the assistant."""
    local = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": local}, local_ready=True)

    body = client.post(
        "/api/chat", json={"message": "hello there", "session_id": "assistant"}
    ).json()

    assert local.calls, f"the local model was never asked; reply was {body!r}"
    assert body["provider"] == "ollama"
    assert body["mode"] == "model"
    assert body["response"].startswith("answer from ollama/")


def test_brain_chat_is_answered_by_the_chain_too(client, monkeypatch):
    google = RecordingProvider("google")
    _install(
        monkeypatch,
        {"google": google},
        config={
            "llm_local_only": False,
            "llm_chain": {"reasoning": [{"provider": "google", "model": "gemini-3.1-pro"}]},
        },
    )

    body = client.post("/api/brain/chat", json={"message": "hello"}).json()

    assert google.calls, "a Google-only deployment could not chat"
    assert body["reply"] == "answer from google/gemini-3.1-pro"
    assert body["provider"] == "google"


def test_switching_the_chain_on_ai_core_switches_every_surface(client, monkeypatch):
    """One chain, every page: what the superadmin saves is what answers."""
    google, local = RecordingProvider("google"), RecordingProvider("ollama")

    def use(primary: str) -> None:
        legs = [
            {"provider": primary, "model": "gemini-3.1-pro" if primary == "google" else "llama3"}
        ]
        _install(
            monkeypatch,
            {"google": google, "ollama": local},
            config={"llm_local_only": False, "llm_chain": {"reasoning": legs}},
            local_ready=True,
        )

    use("google")
    assert (
        client.post("/api/chat", json={"message": "a", "session_id": "s1"}).json()["provider"]
        == "google"
    )
    assert (
        client.post("/api/brain/chat", json={"message": "a", "session_id": "s1"}).json()["provider"]
        == "google"
    )
    gen = client.post(
        "/api/brain/generate-strategy", json={"prompt": "RSI mean reversion on gold"}
    ).json()
    assert gen["provider"] == "google"

    use("ollama")
    assert (
        client.post("/api/chat", json={"message": "b", "session_id": "s2"}).json()["provider"]
        == "ollama"
    )
    assert (
        client.post("/api/brain/chat", json={"message": "b", "session_id": "s2"}).json()["provider"]
        == "ollama"
    )
    gen = client.post(
        "/api/brain/generate-strategy", json={"prompt": "RSI mean reversion on gold"}
    ).json()
    assert gen["provider"] == "ollama"


def test_a_failing_primary_falls_through_to_the_next_leg(client, monkeypatch):
    """Break the primary for real (a transport failure) — the fallback answers."""
    from ai.gateway.client import ProviderError

    class Down(RecordingProvider):
        def complete(self, **kw):
            self.calls.append(kw)
            raise ProviderError("connection_error", provider="google", model=kw["model"])

    down, local = Down("google"), RecordingProvider("ollama")
    _install(
        monkeypatch,
        {"google": down, "ollama": local},
        config={
            "llm_local_only": False,
            "llm_chain": {
                "reasoning": [
                    {"provider": "google", "model": "gemini-3.1-pro"},
                    {"provider": "ollama", "model": "llama3"},
                ]
            },
        },
        local_ready=True,
    )

    body = client.post("/api/chat", json={"message": "are you there?"}).json()

    assert down.calls, "the primary was never tried"
    assert local.calls, "the fallback was never tried"
    assert body["provider"] == "ollama"
    assert body["mode"] == "model"


def test_with_no_model_at_all_the_reply_says_why_and_names_real_pages(client, monkeypatch):
    _install(monkeypatch, {})

    body = client.post("/api/chat", json={"message": "how does the kill switch work?"}).json()

    assert body["mode"] == "offline"
    assert (
        "OLLAMA" in body["response"] or "Ollama" in body["response"]
    ), "the offline note must name the local option"
    _assert_only_real_pages(body["response"])


# ── 2. platform self-knowledge reaches the model ────────────────────────────


def test_the_model_is_told_what_the_platform_is(client, monkeypatch):
    local = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": local}, local_ready=True)

    client.post(
        "/api/chat",
        json={"message": "What is XAUUSD risk management here? How does the kill switch work?"},
    )

    prompt = local.calls[-1]["prompt"]
    assert "HOPEFX platform reference" in prompt
    assert "/ai-strategy" in prompt, "the page catalogue did not reach the model"
    assert "kill switch" in prompt.lower(), "the curated risk facts did not reach the model"
    assert "say you do not know" in prompt, "the honesty rules did not reach the model"
    assert "ollama/" in prompt, "the live model routing did not reach the model"


def test_chat_core_is_general_purpose_not_trading_confined(client, monkeypatch):
    local = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": local}, local_ready=True)

    client.post(
        "/api/chat",
        json={"message": "Help me outline a resignation letter.", "session_id": "assistant"},
    )

    prompt = local.calls[-1]["prompt"]
    assert "general-purpose intelligence interface" in prompt
    assert "Trading is an important specialist domain, not the boundary" in " ".join(prompt.split())
    assert "outside trading/finance/platform scope, politely redirect" not in prompt


def test_the_brief_reaches_brain_chat_and_the_support_widget_session(client, monkeypatch):
    local = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": local}, local_ready=True)

    client.post("/api/brain/chat", json={"message": "which page shows my P&L?"})
    client.post("/api/chat", json={"message": "which page shows my P&L?", "session_id": "support"})

    assert (
        len(local.calls) == 2
    ), "an empty list satisfies all(); both surfaces must have asked the model"
    assert all("HOPEFX platform reference" in call["prompt"] for call in local.calls)


def test_no_credential_ever_enters_a_prompt(client, monkeypatch):
    local = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": local}, local_ready=True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)

    client.post("/api/chat", json={"message": "which AI models does this platform use?"})

    assert SECRET not in local.calls[-1]["prompt"]


# ── 3. images ────────────────────────────────────────────────────────────────


def test_an_attached_image_reaches_a_model_that_can_see(client, monkeypatch):
    blind, eyes = RecordingProvider("ollama"), RecordingProvider("google", sees=True)
    _install(
        monkeypatch,
        {"ollama": blind, "google": eyes},
        config={
            "llm_local_only": False,
            "llm_chain": {
                "reasoning": [{"provider": "ollama", "model": "llama3"}],
                "vision": [{"provider": "google", "model": "gemini-3.5-flash"}],
            },
        },
        local_ready=True,
    )

    body = client.post(
        "/api/chat",
        json={
            "message": "what does this chart show?",
            "images": [{"media_type": "image/png", "data_b64": PNG}],
        },
    ).json()

    assert eyes.calls and eyes.calls[-1]["images"], "the image never reached the vision model"
    assert eyes.calls[-1]["images"][0].data_b64 == PNG
    assert not any(c["images"] for c in blind.calls), "a blind model was handed the image"
    assert body["provider"] == "google"
    assert body["images_seen"] is True


def test_a_data_url_image_is_accepted(client, monkeypatch):
    eyes = RecordingProvider("google", sees=True)
    _install(
        monkeypatch,
        {"google": eyes},
        config={
            "llm_local_only": False,
            "llm_chain": {
                "reasoning": [{"provider": "google", "model": "g"}],
                "vision": [{"provider": "google", "model": "g"}],
            },
        },
    )

    client.post(
        "/api/chat",
        json={
            "message": "look",
            "images": [{"media_type": "image/png", "data_b64": f"data:image/png;base64,{PNG}"}],
        },
    )

    assert eyes.calls[-1]["images"][0].data_b64 == PNG


def test_with_no_vision_model_the_image_is_acknowledged_never_silently_dropped(client, monkeypatch):
    blind = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": blind}, local_ready=True)

    body = client.post(
        "/api/chat",
        json={
            "message": "what is in this picture?",
            "images": [{"media_type": "image/png", "data_b64": PNG}],
        },
    ).json()

    assert body["images_seen"] is False
    assert body["notice"] and "image" in body["notice"].lower()
    assert "OLLAMA_VISION_MODEL" in body["notice"] or "vision" in body["notice"].lower()
    assert not any(c["images"] for c in blind.calls), "a blind model was handed the image"
    # The model that DID answer was told it cannot see the picture.
    assert blind.calls and "cannot see" in blind.calls[-1]["prompt"].lower()


def test_a_bad_image_is_refused_before_anything_is_spent(client, monkeypatch):
    eyes = RecordingProvider("google", sees=True)
    _install(monkeypatch, {"google": eyes})

    resp = client.post(
        "/api/chat",
        json={"message": "look", "images": [{"media_type": "application/pdf", "data_b64": PNG}]},
    )
    assert resp.status_code == 400
    too_many = [{"media_type": "image/png", "data_b64": PNG}] * 5
    assert client.post("/api/chat", json={"message": "look", "images": too_many}).status_code in (
        400,
        422,
    )
    assert not eyes.calls


def test_brain_chat_accepts_images_too(client, monkeypatch):
    eyes = RecordingProvider("google", sees=True)
    _install(
        monkeypatch,
        {"google": eyes},
        config={
            "llm_local_only": False,
            "llm_chain": {
                "reasoning": [{"provider": "google", "model": "g"}],
                "vision": [{"provider": "google", "model": "g"}],
            },
        },
    )

    body = client.post(
        "/api/brain/chat",
        json={"message": "read this", "images": [{"media_type": "image/png", "data_b64": PNG}]},
    ).json()

    assert eyes.calls[-1]["images"]
    assert body["images_seen"] is True


# ── 4. strategy generation produces a strategy ──────────────────────────────


def test_strategy_generation_works_without_an_anthropic_or_openai_key(client, monkeypatch):
    local = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": local}, local_ready=True)

    resp = client.post(
        "/api/brain/generate-strategy", json={"prompt": "Buy gold when RSI is below 30"}
    )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True, body
    assert "class GeneratedStrategy(BaseStrategy)" in body["strategy_code"]
    assert body["provider"] == "ollama"


def test_with_code_execution_off_the_strategy_is_returned_checked_not_run(client, monkeypatch):
    """The safety gate stays shut AND the user still gets their strategy."""
    import brain.llm_agent as agent_mod

    monkeypatch.setattr(agent_mod, "_LLM_CODE_EXEC_ENABLED", False)
    local = RecordingProvider("ollama")
    _install(monkeypatch, {"ollama": local}, local_ready=True)

    body = client.post(
        "/api/brain/generate-strategy", json={"prompt": "Trend following with EMAs"}
    ).json()

    assert body["success"] is True
    assert body["execution"] == "static_only"
    assert body["backtest"] is None
    assert "LLM_CODE_EXECUTION_ENABLED" in (body["notice"] or "")
    # One model call, not three spent re-asking for code that could never "compile".
    assert len(local.calls) == 1


def test_a_strategy_that_fails_the_static_check_is_sent_back_for_repair(monkeypatch):
    import brain.llm_agent as agent_mod

    monkeypatch.setattr(agent_mod, "_LLM_CODE_EXEC_ENABLED", False)
    agent = agent_mod.LLMAgent(backend="gateway")
    replies = iter(["import os\nclass GeneratedStrategy: pass\n", STRATEGY])

    async def fake_call():
        return next(replies), None

    agent._call_llm = fake_call
    result = asyncio.run(agent.generate_strategy("anything"))

    assert result.success is True
    assert result.iterations == 2
    assert any("compile error" in m["content"] for m in agent._history if m["role"] == "user")


def test_a_non_admin_still_cannot_generate(monkeypatch):
    """Spend control is not weakened: generation stays admin-only."""
    from api.auth import TokenPayload, get_current_user
    from api.brain import router as brain_router

    app = FastAPI()
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="t", role="trader")
    app.include_router(brain_router)
    resp = TestClient(app).post(
        "/api/brain/generate-strategy", json={"prompt": "RSI strategy please"}
    )
    assert resp.status_code == 403


# ── 5. status endpoints tell the truth and leak nothing ─────────────────────


def test_brain_status_never_returns_a_key(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    _install(monkeypatch, {})

    resp = client.get("/api/brain/status")

    assert SECRET not in resp.text, "GET /api/brain/status sent the raw API key to the browser"


def test_health_reports_the_local_model_when_it_is_all_there_is(client, monkeypatch):
    _install(monkeypatch, {"ollama": RecordingProvider("ollama")}, local_ready=True)

    body = client.get("/api/brain/health").json()

    assert body["available"] is True
    assert body["backend"] == "ollama"


def test_chat_status_describes_the_routing(client, monkeypatch):
    _install(monkeypatch, {"ollama": RecordingProvider("ollama")}, local_ready=True)

    body = client.get("/api/chat/status").json()

    assert body["ready"] is True
    assert body["backend"] == "ollama"
    assert "vision" in body and "egress" in body


# ── 6. the whole path over real HTTP to an Ollama-protocol server ───────────


class _OllamaProtocol(BaseHTTPRequestHandler):
    received: list[dict] = []

    def log_message(self, *a):
        pass

    def _send(self, obj):
        raw = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._send({"models": [{"name": "llama3:latest"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        type(self).received.append({"path": self.path, "body": body})
        if self.path == "/api/show":
            return self._send({"capabilities": ["completion"]})
        self._send(
            {"response": "served over HTTP", "done": True, "prompt_eval_count": 1, "eval_count": 1}
        )


def test_end_to_end_over_http_to_a_local_model(client, monkeypatch):
    from ai.gateway import adapters, chain

    server = ThreadingHTTPServer(("127.0.0.1", 0), _OllamaProtocol)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _OllamaProtocol.received = []
    try:
        monkeypatch.setenv("OLLAMA_BASE_URL", f"http://127.0.0.1:{server.server_address[1]}")
        monkeypatch.setattr(
            chain, "_stored_config", lambda: {"llm_local_only": True, "llm_local_model": "llama3"}
        )
        monkeypatch.setattr(chain, "_local_is_ready", lambda: True)
        assert "ollama" in adapters.build_providers()

        body = client.post("/api/chat", json={"message": "what can this platform do?"}).json()
    finally:
        server.shutdown()

    generate = [r for r in _OllamaProtocol.received if r["path"] == "/api/generate"]
    assert body["response"] == "served over HTTP"
    assert generate and "HOPEFX platform reference" in generate[-1]["body"]["prompt"]


# ── helpers ──────────────────────────────────────────────────────────────────


def _assert_only_real_pages(text: str) -> None:
    import re

    from ai.assistant.knowledge import page_catalogue

    real = {p["path"] for p in page_catalogue()["pages"]} | {
        h["path"] for h in page_catalogue()["hubs"]
    }
    mentioned = set(re.findall(r"(?<![\w/])(/[a-z][a-z0-9-]+)", text))
    invented = sorted(m for m in mentioned if m not in real)
    assert not invented, f"the reply sends the user to pages that do not exist: {invented}"
