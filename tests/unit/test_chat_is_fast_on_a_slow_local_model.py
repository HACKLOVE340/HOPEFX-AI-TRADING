"""A slow CPU model must be sent a small prompt, and the stream must say it is alive.

Reproduces the owner's report: the SuperAdmin AI Assistant failed with "The model
stream stopped before it completed within 90s" on a 6-core box whose
llama3.2:1b prefills ~11.8 tokens/s. The wire is a real HTTP stub (tests/support/fake_ollama.py)
behind the real route, gateway and ``OllamaAdapter``; only the model is replaced.
Delays are modelled and scaled (``time_scale``), never real-hardware claims.
"""

from __future__ import annotations

import json
import os
from typing import Any

import pytest

from tests.support.fake_ollama import FakeOllama

QUESTION = "How do I turn on two-factor authentication for my account?"
LOOKUP = "What is my current drawdown and equity?"

#: Prompt-token budget a LOCAL model may be sent for one turn (estimate: chars/4).
#: The unfixed tree sent ~4,300 for the same questions.
LOCAL_PROMPT_TOKEN_CEILING = 1_600


@pytest.fixture(autouse=True)
def _local_chat_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:1b")
    for name in (
        "OLLAMA_NUM_CTX",
        "OLLAMA_NUM_PREDICT",
        "OLLAMA_KEEP_ALIVE",
        "LOCAL_MODEL_NAMES",
        "CHAT_LOCAL_PROFILE",
        "CHAT_HEARTBEAT_S",
        "CHAT_TIMEOUT_S",
        "CHAT_LEG_TIMEOUT_S",
    ):
        monkeypatch.delenv(name, raising=False)
    from ai.assistant import knowledge
    from ai.gateway import breakers

    knowledge.reset_caches()
    try:  # absent on a tree without the fix: the tests must then FAIL, not error at setup
        from ai.assistant import latency

        latency.reset()
    except ImportError:
        pass
    breakers.reset_for_testing()
    try:
        from ai import local_model

        local_model.reset_probe_cache()
    except Exception:
        pass
    from api import chat

    for name in ("_agents", "_agent_locks"):
        store = getattr(chat, name, None)
        if hasattr(store, "clear"):
            store.clear()
    yield


def _client(sub: str = "alice", role: str = "starter"):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.auth import TokenPayload, get_current_user
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role=role)
    return TestClient(app, raise_server_exceptions=False)


def _turn(client, message: str, session: str = "s1", **extra: Any) -> list[dict[str, Any]]:
    body = {"message": message, "session_id": session, **extra}
    response = client.post("/api/chat/stream", json=body, headers={"Authorization": "Bearer test-token"})
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def _server(monkeypatch, **kw) -> FakeOllama:
    server = FakeOllama(models=("llama3.2:1b",), **kw)
    return server


def test_a_local_model_is_sent_a_small_prompt(monkeypatch):
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        frames = _turn(_client(), QUESTION)
        assert frames[-1]["type"] == "done", frames[-1]
        assert server.calls, "the model was never called"
        biggest = max(c.prompt_tokens for c in server.calls)
        assert biggest <= LOCAL_PROMPT_TOKEN_CEILING, f"{biggest} estimated prompt tokens sent to a local model"
        assert not any(c.exceeds_num_ctx for c in server.calls)


def test_the_tool_protocol_is_withheld_from_a_question_that_cannot_use_it(monkeypatch):
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        answered = _turn(_client(), QUESTION)[-1]
        # the prompt inspected is the one the model answered: the turn completed on the model
        assert answered["type"] == "done" and answered["mode"] == "model", answered
        assert "<tool_call>" not in server.calls[-1].prompt
        _turn(_client(), LOOKUP, session="s2")
        assert "<tool_call>" in server.calls[-1].prompt


def test_the_rules_are_in_the_cacheable_prefix_and_the_prefix_survives_a_second_turn(monkeypatch):
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        client = _client()
        _turn(client, QUESTION)
        _turn(client, "And how do I turn it off again?")
        first, second = server.calls[-2], server.calls[-1]
        from ai.assistant.knowledge import rules_block

        rules_end = first.prompt.index(rules_block()) + len(rules_block())
        assert second.cached_prefix_chars >= rules_end, (
            f"only {second.cached_prefix_chars} chars shared; the rules end at {rules_end}"
        )


def test_every_local_call_carries_keep_alive_and_the_same_num_ctx(monkeypatch):
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        first = _turn(_client(), QUESTION)[-1]
        second = _turn(_client(), "hi", session="s3")[-1]
        assert first["type"] == "done" and first["mode"] == "model", first
        assert second["type"] == "done", second
        assert len(server.calls) >= 2
        assert all(c.keep_alive for c in server.calls), "no keep_alive: Ollama unloads the model after 5 minutes"
        assert len({c.num_ctx for c in server.calls}) == 1
        assert server.calls[0].options.get("num_ctx") == 4096


def test_the_env_overrides_the_ollama_defaults(monkeypatch):
    monkeypatch.setenv("OLLAMA_NUM_CTX", "8192")
    monkeypatch.setenv("OLLAMA_KEEP_ALIVE", "-1")
    monkeypatch.setenv("OLLAMA_NUM_PREDICT", "64")
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        _turn(_client(), "hi")
        call = server.calls[-1]
        assert call.options["num_ctx"] == 8192
        assert call.options["num_predict"] == 64
        assert call.keep_alive == -1


def test_a_slow_prefill_is_not_a_silent_stream(monkeypatch):
    """First bytes early: while the model reads the prompt the route sends a status frame."""
    monkeypatch.setenv("CHAT_HEARTBEAT_S", "0.2")
    with _server(monkeypatch, first_token_delay_s=0.9) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        frames = _turn(_client(), "hi")
        waiting = [f for f in frames if f["type"] == "status" and f.get("state") == "waiting"]
        assert waiting, [f["type"] for f in frames]
        assert waiting[0]["elapsed_s"] > 0
        assert frames[-1]["type"] == "done"


def test_the_done_frame_reports_first_token_prompt_tokens_and_the_leg(monkeypatch):
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        done = _turn(_client(), QUESTION)[-1]
        timing = done["timing"]
        assert timing["first_token_ms"] is not None and timing["first_token_ms"] >= 0
        assert timing["prompt_tokens"] and timing["prompt_tokens"] <= LOCAL_PROMPT_TOKEN_CEILING
        assert timing["leg"] == {"provider": "ollama", "model": "llama3.2:1b"}
        assert timing["profile"] == "local"


def test_chat_status_carries_the_latency_block(monkeypatch):
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        client = _client()
        _turn(client, QUESTION)
        block = client.get("/api/chat/status").json()["latency"]
        assert block["turns_recorded"] == 1
        assert block["last"]["model"] == "llama3.2:1b"
        assert block["last"]["first_token_ms"] is not None
        assert block["profile"] == "local"
        assert block["median_first_token_ms"] is not None


def test_a_scaled_slow_model_finishes_a_turn_the_unfixed_prompt_could_not(monkeypatch):
    """The owner's failure, played 100x faster (``time_scale``).

    The unfixed prompt (~4,300 tokens) models at ~366 s of cold prefill on the
    owner's 11.8 tokens/s box against a 90 s deadline. This turn must model at
    under a third of that cold, and inside the deadline once the opening of the
    prompt is cached (the second turn). Modelled figures, not hardware.
    """
    monkeypatch.setenv("CHAT_TIMEOUT_S", "5")
    unfixed_cold_s = 366.0
    with _server(monkeypatch, time_scale=0.01) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        client = _client()
        first = _turn(client, QUESTION)[-1]
        second = _turn(client, "And how do I turn it off again?")[-1]
        assert first["type"] == "done" and first["mode"] == "model", first
        assert second["type"] == "done" and second["mode"] == "model", second
        assert server.calls[0].modelled_prefill_s(cached=False) < unfixed_cold_s / 3
        assert server.calls[-1].modelled_prefill_s(cached=True) < 90.0


def test_the_partial_error_names_the_wait_when_a_timeout_cuts_a_started_answer(monkeypatch):
    """The exact owner message needs text, then a deadline: the stream says how long it waited."""
    monkeypatch.setenv("CHAT_TIMEOUT_S", "5")
    reply = " ".join(["word"] * 400)
    with _server(monkeypatch, reply=reply, token_delay_s=0.05) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        frames = _turn(_client(), "hi")
        last = frames[-1]
        assert last["type"] == "error" and last["partial"] is True
        assert "stopped before it completed within 5s" in last["message"]
        assert "timing" in last
        assert last["timing"]["first_token_ms"] is not None


def test_profile_can_be_forced_off_to_restore_the_full_brief(monkeypatch):
    monkeypatch.setenv("CHAT_LOCAL_PROFILE", "0")
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        _turn(_client(), QUESTION)
        assert server.calls[-1].prompt_tokens > LOCAL_PROMPT_TOKEN_CEILING
    assert os.getenv("CHAT_LOCAL_PROFILE") == "0"


def test_a_warmed_prefix_is_reused_by_the_first_real_turn(monkeypatch):
    import asyncio

    from ai.assistant.knowledge import rules_block
    from api.chat import warm_chat_prefix

    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        result = asyncio.run(warm_chat_prefix())
        assert result["warmed"] is True, result
        _turn(_client(), QUESTION)
        real = server.calls[-1]
        warm = server.calls[0]
        shared_end = warm.prompt.index(rules_block()) + len(rules_block())
        assert real.cached_prefix_chars >= shared_end, (real.cached_prefix_chars, shared_end)


def test_warm_up_is_a_no_op_when_the_first_leg_is_not_local(monkeypatch):
    import asyncio

    from api.chat import warm_chat_prefix

    monkeypatch.setenv("CHAT_LOCAL_PROFILE", "0")
    assert asyncio.run(warm_chat_prefix())["warmed"] is False


@pytest.mark.parametrize(
    "message,expected",
    [
        ("What is my current drawdown and equity?", True),
        ("is the platform healthy?", True),
        ("show me the XAUUSD chart", True),
        ("How do I turn on two-factor authentication for my account?", False),
        ("Explain what a kill switch is for", True),
        ("Write me a haiku about autumn", False),
    ],
)
def test_which_questions_can_use_a_lookup(message, expected):
    from ai.assistant import latency

    assert latency.needs_lookup(message) is expected


def test_the_compact_brief_names_the_live_routing_only_when_asked_about_models():
    from ai.assistant import knowledge

    asked = knowledge.compact_brief("Which model is answering me?", max_chars=2_400)
    assert "AI model routing on this deployment" in asked
    other = knowledge.compact_brief("How do I turn on two-factor authentication?", max_chars=2_400)
    assert "AI model routing on this deployment" not in other
    assert len(asked) <= 2_400 and len(other) <= 2_400


def test_status_starts_the_prefix_warm_up_once_when_it_is_switched_on(monkeypatch):
    from api import chat

    monkeypatch.setattr(chat, "_warm_task", None)
    with _server(monkeypatch) as server:
        monkeypatch.setenv("OLLAMA_BASE_URL", server.url)
        client = _client()
        client.get("/api/chat/status")
        assert chat._warm_task is None, "switched off by default"
        monkeypatch.setenv("CHAT_WARM_PREFIX", "true")
        client.get("/api/chat/status")
        first = chat._warm_task
        assert first is not None
        client.get("/api/chat/status")
        assert chat._warm_task is first, "started more than once"
