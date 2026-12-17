# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Opt-in Anthropic gateway capabilities: system, prompt caching, thinking, effort.

Verifies backwards compatibility (defaults unchanged), fail-closed validation
and routing (credentials in `system` rejected; legs without `supports_system`
skipped), cache-token pricing parity between buffered and streamed calls,
worst-case pre-call budget holds, and isolation of `thinking` /
`redacted_thinking` / `thinking_delta` blocks from response text.
"""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any

import pytest

from ai.cache.store import ResponseCache
from ai.gateway import adapters, audit, breakers, budget, genai_semconv
from ai.gateway import client as client_mod
from ai.gateway.adapters import (
    AdapterResult,
    AnthropicAdapter,
    GoogleAdapter,
    OllamaAdapter,
    OpenAIAdapter,
    StreamChunk,
    estimate_cost,
)
from ai.gateway.chain import ChainLeg
from ai.gateway.client import GatewayClient, ModelRequest, ProviderError, _hold_paid_attempt

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    budget.reset_for_testing()
    audit.reset_for_testing()
    breakers.reset_for_testing()
    budget.set_limits(per_operator_usd=100.0, global_usd=1000.0)


class _FakeStream:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines
        self.status_code = 200

    def __enter__(self) -> _FakeStream:
        return self

    def __exit__(self, *_exc: Any) -> bool:
        return False

    def iter_lines(self):
        yield from self._lines


def _capture_anthropic_post(monkeypatch: pytest.MonkeyPatch, payload: dict[str, Any]) -> tuple[AnthropicAdapter, dict]:
    adapter = AnthropicAdapter()
    captured: dict[str, Any] = {}

    class _Resp:
        def json(self) -> dict[str, Any]:
            return payload

    def _post(url: str, *, headers: dict[str, str], json: dict[str, Any], timeout_s: float, model: str) -> _Resp:
        captured["url"] = url
        captured["json"] = json
        return _Resp()

    monkeypatch.setattr(adapter, "_post", _post)
    return adapter, captured


def _capture_anthropic_stream(monkeypatch: pytest.MonkeyPatch, lines: list[str]) -> tuple[AnthropicAdapter, dict]:
    adapter = AnthropicAdapter()
    captured: dict[str, Any] = {}

    def fake_stream(method: str, url: str, **kwargs: Any) -> _FakeStream:
        import json as _json

        captured["json"] = kwargs.get("json")
        if captured["json"] is None and kwargs.get("content") is not None:
            raw = kwargs["content"]
            captured["content"] = raw
            captured["json"] = _json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
        return _FakeStream(lines)

    fake_client = SimpleNamespace(stream=fake_stream)
    monkeypatch.setattr(adapters, "_borrow_http_client", lambda **_kwargs: nullcontext(fake_client))
    return adapter, captured


# ── capability flags & validation ─────────────────────────────────────────────


def test_capability_flags_default_false_and_opt_in_on_anthropic() -> None:
    assert AnthropicAdapter.supports_system is True
    assert AnthropicAdapter.supports_prompt_cache is True
    assert AnthropicAdapter.supports_thinking is True
    for cls in (OpenAIAdapter, GoogleAdapter, OllamaAdapter):
        assert cls.supports_system is False
        assert cls.supports_prompt_cache is False
        assert cls.supports_thinking is False


def test_credentials_in_system_prompt_are_refused() -> None:
    fake_key = "sk-ant-" + "a" * 24
    with pytest.raises(ValueError):
        ModelRequest(prompt="hello", system=f"use {fake_key}")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"system": 123},
        {"prompt_cache": "10m"},
        {"prompt_cache": True},
        {"thinking_mode": "disabled"},
        {"thinking_mode": "enabled"},
        {"thinking_mode": "enabled", "thinking_budget_tokens": True},
        {"thinking_mode": "enabled", "thinking_budget_tokens": 512},
        {"thinking_mode": "enabled", "thinking_budget_tokens": 2048},
        {"thinking_mode": "enabled", "max_tokens": 4000, "thinking_budget_tokens": 4000},
        {"thinking_mode": "adaptive", "thinking_budget_tokens": 1024},
        {"thinking_budget_tokens": 1024},
        {"effort": "extreme"},
        {"effort": 1},
    ],
)
def test_invalid_anthropic_request_fields_are_refused(kwargs: dict[str, Any]) -> None:
    with pytest.raises((TypeError, ValueError)):
        ModelRequest(prompt="hello", **kwargs)


def test_valid_thinking_and_effort_requests() -> None:
    adaptive = ModelRequest(prompt="hi", max_tokens=16_000, thinking_mode="adaptive", effort="high", prompt_cache="1h")
    assert adaptive.thinking_payload() == {"type": "adaptive"}
    enabled = ModelRequest(prompt="hi", max_tokens=4096, thinking_mode="enabled", thinking_budget_tokens=2048)
    assert enabled.thinking_payload() == {"type": "enabled", "budget_tokens": 2048}
    assert ModelRequest(prompt="hi").thinking_payload() is None


# ── wire format & thinking isolation ──────────────────────────────────────────


def test_anthropic_request_body_for_system_cache_thinking_and_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, captured = _capture_anthropic_post(
        monkeypatch, {"content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 10, "output_tokens": 5}}
    )
    adapter.complete(
        model="claude-opus-5",
        prompt="hello",
        timeout_s=5.0,
        system="Be concise.",
        prompt_cache="5m",
        thinking={"type": "adaptive"},
        effort="medium",
    )
    assert captured["json"] == {
        "model": "claude-opus-5",
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": "hello"}],
        "system": [{"type": "text", "text": "Be concise.", "cache_control": {"type": "ephemeral"}}],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "medium"},
    }


def test_anthropic_automatic_top_level_cache_control_without_system(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, captured = _capture_anthropic_post(monkeypatch, {"content": [{"type": "text", "text": "ok"}], "usage": {}})
    adapter.complete(model="claude-opus-5", prompt="hello", timeout_s=5.0, prompt_cache="1h")
    assert captured["json"]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "system" not in captured["json"]


def test_anthropic_plain_system_without_cache_control(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, captured = _capture_anthropic_post(monkeypatch, {"content": [{"type": "text", "text": "ok"}], "usage": {}})
    adapter.complete(model="claude-opus-5", prompt="hello", timeout_s=5.0, system="Plain system.")
    assert captured["json"]["system"] == "Plain system."
    assert "cache_control" not in captured["json"]


def test_anthropic_complete_ignores_thinking_and_redacted_thinking(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, _ = _capture_anthropic_post(
        monkeypatch,
        {
            "content": [
                {"type": "thinking", "thinking": "secret chain", "text": "should not leak"},
                {"type": "redacted_thinking", "data": "opaque"},
                {"type": "text", "text": "Visible answer."},
            ],
            "usage": {"input_tokens": 100, "output_tokens": 20},
        },
    )
    result = adapter.complete(model="claude-opus-5", prompt="hi", timeout_s=5.0)
    assert result.text == "Visible answer."


def test_anthropic_stream_only_emits_text_delta_and_reads_cache_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, captured = _capture_anthropic_stream(
        monkeypatch,
        [
            'data: {"type":"message_start","message":{"usage":{"input_tokens":100,'
            '"cache_read_input_tokens":1000,"cache_creation_input_tokens":500}}}',
            'data: {"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"hidden","text":"leak"}}',
            'data: {"type":"content_block_delta","delta":{"type":"signature_delta","signature":"sig","text":"leak"}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Safe "}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"reply."}}',
            'data: {"type":"message_delta","usage":{"output_tokens":25}}',
        ],
    )
    chunks = list(adapter.stream(model="claude-opus-5", prompt="hi", timeout_s=5.0, system="Sys", prompt_cache="5m"))
    assert "".join(c.text for c in chunks) == "Safe reply."
    assert sum(c.tokens_in for c in chunks) == 100
    assert sum(c.tokens_out for c in chunks) == 25
    assert sum(c.cache_read_tokens for c in chunks) == 1000
    assert sum(c.cache_creation_tokens for c in chunks) == 500
    assert captured["json"]["system"] == [{"type": "text", "text": "Sys", "cache_control": {"type": "ephemeral"}}]


def test_anthropic_stream_with_only_thinking_raises_empty_completion(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, _ = _capture_anthropic_stream(
        monkeypatch,
        [
            'data: {"type":"message_start","message":{"usage":{"input_tokens":10}}}',
            'data: {"type":"content_block_delta","delta":{"type":"thinking_delta","thinking":"ran out of budget"}}',
            'data: {"type":"message_delta","usage":{"output_tokens":2048}}',
        ],
    )
    with pytest.raises(ProviderError) as exc:
        list(adapter.stream(model="claude-opus-5", prompt="hi", timeout_s=5.0))
    assert exc.value.reason == "empty_completion"


# ── cache-token pricing & parity ──────────────────────────────────────────────


def test_estimate_cost_cache_multipliers_and_validation() -> None:
    # claude-haiku-4-5-20251001 is ($1 in, $5 out), standard 0.1x read, 1.25x 5m write, 2.0x 1h write.
    assert estimate_cost(
        "claude-haiku-4-5-20251001",
        tokens_in=1_000_000,
        tokens_out=0,
        cache_read_tokens=1_000_000,
        cache_creation_tokens=1_000_000,
        cache_write_ttl="5m",
    ) == pytest.approx(1.0 + 0.10 + 1.25)
    assert estimate_cost(
        "claude-haiku-4-5-20251001",
        tokens_in=0,
        tokens_out=0,
        cache_creation_tokens=1_000_000,
        cache_write_ttl="1h",
    ) == pytest.approx(2.0)

    # Unpriced 5.5 and 5.2 models fall back to highest PRICING input rate ($15) with 0.05x / 0.025x read multiplier.
    highest_in = max(rate[0] for rate in adapters.PRICING.values())
    assert estimate_cost("claude-opus-5-5", tokens_in=0, tokens_out=0, cache_read_tokens=1_000_000) == pytest.approx(
        highest_in * 0.05
    )
    assert estimate_cost("claude-fable-5-2", tokens_in=0, tokens_out=0, cache_read_tokens=1_000_000) == pytest.approx(
        highest_in * 0.025
    )

    with pytest.raises(ValueError):
        estimate_cost("claude-opus-5", tokens_in=0, tokens_out=0, cache_write_ttl="2h")
    with pytest.raises(ValueError):
        estimate_cost("claude-opus-5", tokens_in=0, tokens_out=0, cache_read_tokens=-1)


def test_buffered_and_streamed_cache_cost_match(monkeypatch: pytest.MonkeyPatch) -> None:
    buf_adapter, _ = _capture_anthropic_post(
        monkeypatch,
        {
            "content": [{"type": "text", "text": "ok"}],
            "usage": {
                "input_tokens": 200_000,
                "output_tokens": 100_000,
                "cache_read_input_tokens": 500_000,
                "cache_creation_input_tokens": 300_000,
            },
        },
    )
    buffered = buf_adapter.complete(model="claude-haiku-4-5-20251001", prompt="hi", timeout_s=5.0, prompt_cache="1h")
    assert buffered.cache_read_tokens == 500_000
    assert buffered.cache_creation_tokens == 300_000

    stream_provider = SimpleNamespace(
        supports_streaming=True,
        supports_system=True,
        supports_prompt_cache=True,
        stream=lambda **kw: iter(
            (
                StreamChunk(tokens_in=200_000, cache_read_tokens=500_000, cache_creation_tokens=300_000),
                StreamChunk(text="ok"),
                StreamChunk(tokens_out=100_000),
            )
        ),
    )
    monkeypatch.setattr(client_mod, "resolve_chain", lambda role: (ChainLeg("anthropic", "claude-haiku-4-5-20251001"),))
    finished: list[Any] = []
    client = GatewayClient({"anthropic": stream_provider}, cache=ResponseCache())
    text = "".join(
        client.stream_sync(
            ModelRequest(prompt="hi", prompt_cache="1h"),
            operator="alice",
            on_complete=finished.append,
        )
    )
    assert text == "ok"
    assert finished[0].cache_read_tokens == 500_000
    assert finished[0].cache_creation_tokens == 300_000
    assert finished[0].cost_usd == pytest.approx(buffered.cost_usd)


# ── gateway routing, cache key & budget hold ──────────────────────────────────


def test_gateway_skips_leg_without_supports_system(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    blind = SimpleNamespace(
        supports_system=False,
        complete=lambda **kw: (calls.append("blind"), AdapterResult("no"))[1],
    )
    aware = SimpleNamespace(
        supports_system=True,
        supports_prompt_cache=False,
        supports_thinking=False,
        complete=lambda **kw: (calls.append(f"aware:{kw.get('system')}"), AdapterResult("yes"))[1],
    )
    monkeypatch.setattr(
        client_mod,
        "resolve_chain",
        lambda role: (ChainLeg("openai", "gpt-5.5"), ChainLeg("anthropic", "claude-opus-5")),
    )
    resp = GatewayClient({"openai": blind, "anthropic": aware}, cache=ResponseCache()).call_sync(
        ModelRequest(prompt="hi", system="Rule 1", prompt_cache="5m", effort="low"),
        operator="alice",
    )
    assert resp.text == "yes"
    assert calls == ["aware:Rule 1"]


def test_gateway_stream_buffers_thinking_and_effort_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []
    provider = SimpleNamespace(
        supports_streaming=True,
        supports_system=True,
        supports_prompt_cache=True,
        supports_thinking=True,
        complete=lambda **kw: (seen.append(kw), AdapterResult("buffered-think"))[1],
        stream=lambda **kw: (_ for _ in ()).throw(AssertionError("stream must not be called")),
    )
    monkeypatch.setattr(client_mod, "resolve_chain", lambda role: (ChainLeg("anthropic", "claude-opus-5"),))
    out = "".join(
        GatewayClient({"anthropic": provider}, cache=ResponseCache()).stream_sync(
            ModelRequest(prompt="hi", thinking_mode="adaptive", effort="high"),
            operator="alice",
        )
    )
    assert out == "buffered-think"
    assert seen[0]["thinking"] == {"type": "adaptive"}
    assert seen[0]["effort"] == "high"


def test_cache_state_separates_system_and_thinking_and_stays_empty_without_tool_state() -> None:
    assert GatewayClient._cache_state(ModelRequest(prompt="hi", system="A")) == ""
    assert GatewayClient._cache_state(ModelRequest(prompt="hi", tool_state="s1")) == "s1"
    s_a = GatewayClient._cache_state(ModelRequest(prompt="hi", tool_state="s1", system="A"))
    s_b = GatewayClient._cache_state(ModelRequest(prompt="hi", tool_state="s1", system="B"))
    t_a = GatewayClient._cache_state(ModelRequest(prompt="hi", tool_state="s1", effort="low"))
    t_b = GatewayClient._cache_state(ModelRequest(prompt="hi", tool_state="s1", effort="high"))
    assert s_a != s_b
    assert t_a != t_b


def test_hold_paid_attempt_counts_system_and_cold_cache_write(monkeypatch: pytest.MonkeyPatch) -> None:
    held: list[float] = []
    monkeypatch.setattr(budget, "reserve", lambda op, est: held.append(est))
    leg = ChainLeg("anthropic", "claude-haiku-4-5-20251001")
    _hold_paid_attempt("alice", leg, ModelRequest(prompt="hi"))
    _hold_paid_attempt("alice", leg, ModelRequest(prompt="hi", system="x" * 100_000))
    _hold_paid_attempt(
        "alice", leg, ModelRequest(prompt="hi", system="x" * 100_000, prompt_cache="1h"), cache_write_ttl="1h"
    )
    base, with_sys, with_cache = held
    assert with_sys > base
    assert with_cache > with_sys


def test_gateway_stream_skips_leg_without_supports_system_and_forwards_to_supporting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []
    blind = SimpleNamespace(
        supports_streaming=True,
        supports_system=False,
        stream=lambda **kw: (_ for _ in ()).throw(AssertionError("blind leg must be skipped")),
    )
    aware = SimpleNamespace(
        supports_streaming=True,
        supports_system=True,
        supports_prompt_cache=True,
        stream=lambda **kw: (calls.append(kw), iter((StreamChunk(text="ok", tokens_in=5, tokens_out=1),)))[1],
    )
    monkeypatch.setattr(
        client_mod,
        "resolve_chain",
        lambda role: (ChainLeg("openai", "gpt-5.5"), ChainLeg("anthropic", "claude-opus-5")),
    )
    out = "".join(
        GatewayClient({"openai": blind, "anthropic": aware}, cache=ResponseCache()).stream_sync(
            ModelRequest(prompt="hi", system="Sys", prompt_cache="5m"), operator="alice"
        )
    )
    assert out == "ok"
    assert calls[0]["system"] == "Sys"
    assert calls[0]["prompt_cache"] == "5m"


def test_call_sync_applies_cold_cache_hold_only_for_supporting_leg(monkeypatch: pytest.MonkeyPatch) -> None:
    held: list[float] = []
    monkeypatch.setattr(budget, "reserve", lambda op, est: held.append(est))
    monkeypatch.setattr(client_mod, "resolve_chain", lambda role: (ChainLeg("anthropic", "claude-haiku-4-5-20251001"),))
    plain = SimpleNamespace(
        supports_prompt_cache=False, complete=lambda **kw: AdapterResult("ok", tokens_in=1, tokens_out=1, cost_usd=0.0)
    )
    caching = SimpleNamespace(
        supports_prompt_cache=True, complete=lambda **kw: AdapterResult("ok", tokens_in=1, tokens_out=1, cost_usd=0.0)
    )
    req = ModelRequest(prompt="x" * 100_000, prompt_cache="1h")
    GatewayClient({"anthropic": plain}, cache=ResponseCache()).call_sync(req, operator="alice")
    GatewayClient({"anthropic": caching}, cache=ResponseCache()).call_sync(req, operator="alice")
    assert held[1] > held[0]


def test_anthropic_default_stream_body_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter, captured = _capture_anthropic_stream(
        monkeypatch, ['data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"hi"}}']
    )
    list(adapter.stream(model="claude-opus-5", prompt="p", timeout_s=5.0))
    assert captured["json"] == {
        "model": "claude-opus-5",
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": "p"}],
        "stream": True,
    }


# ── per-model thinking, effort, max_tokens & audit digest (Codex review) ──────


@pytest.mark.parametrize(
    "model,max_out,adaptive,enabled,effort_ok,effort_no",
    [
        ("claude-opus-5", 128_000, True, False, "xhigh", "none"),
        ("claude-sonnet-5", 128_000, True, False, "max", "none"),
        ("claude-haiku-5-5", 128_000, True, False, "medium", "none"),
        ("claude-opus-4-7", 128_000, True, False, "xhigh", "none"),
        ("claude-opus-4-6", 128_000, True, True, "max", "xhigh"),
        ("claude-sonnet-4-6", 128_000, True, True, "high", "xhigh"),
        ("claude-opus-4-5-20251101", 64_000, False, True, "high", "max"),
        ("claude-sonnet-4-5", 64_000, False, True, "", "low"),
        ("claude-haiku-4-5-20251001", 64_000, False, True, "", "low"),
        ("claude-opus-4-1-20250805", 32_000, False, True, "", "low"),
        ("claude-opus-4-20250514", 32_000, False, True, "", "low"),
        ("claude-sonnet-4-20250514", 64_000, False, True, "", "low"),
        ("claude-fable-5-2", None, True, False, "xhigh", "none"),
        ("claude-mythos-5", None, True, False, "xhigh", "none"),
        ("claude-mythos-preview", None, True, True, "max", "xhigh"),
        ("claude-mythos-preview-20260401", None, True, True, "max", "xhigh"),
        ("claude-3-5-sonnet-20241022", None, False, False, "", "low"),
        ("claude-unknown", None, False, False, "", "low"),
    ],
)
def test_anthropic_per_model_capabilities(
    model: str, max_out: int | None, adaptive: bool, enabled: bool, effort_ok: str, effort_no: str
) -> None:
    adapter = AnthropicAdapter()
    assert adapter.max_output_tokens(model) == max_out
    assert adapter.accepts_thinking(model, "adaptive") is adaptive
    assert adapter.accepts_thinking(model, "enabled") is enabled
    if effort_ok:
        assert adapter.accepts_effort(model, effort_ok) is True
    assert adapter.accepts_effort(model, effort_no) is False


def test_google_openai_and_ollama_max_output_tokens() -> None:
    google = GoogleAdapter()
    assert google.max_output_tokens("gemini-3.1-pro") == 65_536
    assert google.max_output_tokens("gemini-3.5-flash") == 65_536
    assert google.max_output_tokens("gemini-3.5-flash-001") == 65_536
    assert google.max_output_tokens("gemini-unknown") is None

    openai = OpenAIAdapter()
    assert openai.max_output_tokens("gpt-5.5") == 128_000
    assert openai.max_output_tokens("gpt-5.5-2026") == 128_000
    assert openai.max_output_tokens("gpt-unknown") is None

    assert OllamaAdapter().max_output_tokens("llama3") is None


def test_adaptive_thinking_skips_haiku_4_5_and_reaches_google_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    anthropic_calls: list[str] = []
    google_calls: list[dict[str, Any]] = []

    anthropic = AnthropicAdapter()

    def _anth_complete(**kw: Any) -> AdapterResult:
        anthropic_calls.append(kw["model"])
        raise ProviderError("provider_unavailable", provider="anthropic", model=kw["model"])

    monkeypatch.setattr(anthropic, "complete", _anth_complete)
    google = GoogleAdapter()
    monkeypatch.setattr(google, "complete", lambda **kw: (google_calls.append(kw), AdapterResult("from-gemini"))[1])
    monkeypatch.setattr(
        client_mod,
        "resolve_chain",
        lambda role: (
            ChainLeg("anthropic", "claude-sonnet-5"),
            ChainLeg("anthropic", "claude-haiku-4-5-20251001"),
            ChainLeg("google", "gemini-3.5-flash"),
        ),
    )
    resp = GatewayClient({"anthropic": anthropic, "google": google}, cache=ResponseCache()).call_sync(
        ModelRequest(role="fast", prompt="hi", thinking_mode="adaptive", effort="high"),
        operator="alice",
    )
    assert resp.text == "from-gemini"
    assert anthropic_calls == ["claude-sonnet-5"]
    assert "thinking" not in google_calls[0]
    assert "effort" not in google_calls[0]
    assert any(
        a["model"] == "claude-haiku-4-5-20251001" and a["reason"] == "provider_unavailable" for a in resp.attempts
    )


def test_enabled_thinking_skips_sonnet_5_and_uses_haiku_4_5(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    anthropic = AnthropicAdapter()
    monkeypatch.setattr(anthropic, "complete", lambda **kw: (calls.append(kw), AdapterResult("from-haiku"))[1])
    monkeypatch.setattr(
        client_mod,
        "resolve_chain",
        lambda role: (
            ChainLeg("anthropic", "claude-sonnet-5"),
            ChainLeg("anthropic", "claude-haiku-4-5-20251001"),
        ),
    )
    resp = GatewayClient({"anthropic": anthropic}, cache=ResponseCache()).call_sync(
        ModelRequest(role="fast", prompt="hi", max_tokens=4096, thinking_mode="enabled", thinking_budget_tokens=1024),
        operator="alice",
    )
    assert resp.text == "from-haiku"
    assert [c["model"] for c in calls] == ["claude-haiku-4-5-20251001"]
    assert calls[0]["thinking"] == {"type": "enabled", "budget_tokens": 1024}


def test_unsupported_effort_is_omitted_without_triggering_400(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    anthropic = AnthropicAdapter()
    monkeypatch.setattr(anthropic, "complete", lambda **kw: (calls.append(kw), AdapterResult("ok"))[1])
    monkeypatch.setattr(client_mod, "resolve_chain", lambda role: (ChainLeg("anthropic", "claude-haiku-4-5-20251001"),))
    resp = GatewayClient({"anthropic": anthropic}, cache=ResponseCache()).call_sync(
        ModelRequest(role="fast", prompt="hi", effort="high"),
        operator="alice",
    )
    assert resp.text == "ok"
    assert "effort" not in calls[0]


def test_max_tokens_above_haiku_cap_skips_haiku_and_reaches_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    anthropic_calls: list[str] = []
    google_calls: list[dict[str, Any]] = []
    held_models: list[str] = []

    anthropic = AnthropicAdapter()
    monkeypatch.setattr(
        anthropic,
        "complete",
        lambda **kw: (
            anthropic_calls.append(kw["model"]),
            (_ for _ in ()).throw(ProviderError("rate_limited", provider="anthropic", model=kw["model"])),
        )[1],
    )
    google = GoogleAdapter()
    monkeypatch.setattr(google, "complete", lambda **kw: (google_calls.append(kw), AdapterResult("gemini-65k"))[1])
    monkeypatch.setattr(
        client_mod,
        "resolve_chain",
        lambda role: (
            ChainLeg("anthropic", "claude-sonnet-5"),
            ChainLeg("anthropic", "claude-haiku-4-5-20251001"),
            ChainLeg("google", "gemini-3.5-flash"),
        ),
    )
    orig_hold = client_mod._hold_paid_attempt
    monkeypatch.setattr(
        client_mod,
        "_hold_paid_attempt",
        lambda op, leg, req=None, **kw: (held_models.append(leg.model), orig_hold(op, leg, req, **kw))[1],
    )
    resp = GatewayClient({"anthropic": anthropic, "google": google}, cache=ResponseCache()).call_sync(
        ModelRequest(role="fast", prompt="hi", max_tokens=65_000),
        operator="alice",
    )
    assert resp.text == "gemini-65k"
    assert anthropic_calls == ["claude-sonnet-5"]
    assert "claude-haiku-4-5-20251001" not in held_models
    assert google_calls[0]["sampling"] == {"max_tokens": 65_000}


def test_max_tokens_above_all_remaining_models_raises_no_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    anthropic = AnthropicAdapter()
    monkeypatch.setattr(
        anthropic,
        "complete",
        lambda **kw: (_ for _ in ()).throw(ProviderError("rate_limited", provider="anthropic", model=kw["model"])),
    )
    google = GoogleAdapter()
    monkeypatch.setattr(
        google, "complete", lambda **kw: (_ for _ in ()).throw(AssertionError("gemini must be skipped at 100k"))
    )
    monkeypatch.setattr(
        client_mod,
        "resolve_chain",
        lambda role: (
            ChainLeg("anthropic", "claude-sonnet-5"),
            ChainLeg("anthropic", "claude-haiku-4-5-20251001"),
            ChainLeg("google", "gemini-3.5-flash"),
        ),
    )
    with pytest.raises(client_mod.NoProviderAvailable):
        GatewayClient({"anthropic": anthropic, "google": google}, cache=ResponseCache()).call_sync(
            ModelRequest(role="fast", prompt="hi", max_tokens=100_000),
            operator="alice",
        )


def test_capability_probe_exceptions_fail_closed() -> None:
    broken = SimpleNamespace(
        supports_thinking=True,
        accepts_thinking=lambda m, mode: (_ for _ in ()).throw(RuntimeError("boom")),
        accepts_effort=lambda m, eff: (_ for _ in ()).throw(RuntimeError("boom")),
        max_output_tokens=lambda m: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    assert client_mod._leg_accepts_thinking(broken, "m", "adaptive") is False
    assert client_mod._leg_accepts_effort(broken, "m", "low") is False
    assert client_mod._leg_max_output_tokens(broken, "m") == 0


def test_audit_binds_system_sha256_without_storing_text(monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[dict[str, Any]] = []
    audit.set_durable_sink(lambda entry: (written.append(dict(entry)), True)[1])
    try:
        provider = SimpleNamespace(
            supports_system=True,
            complete=lambda **kw: AdapterResult("ok", tokens_in=5, tokens_out=2, cost_usd=0.0),
        )
        monkeypatch.setattr(client_mod, "resolve_chain", lambda role: (ChainLeg("anthropic", "claude-opus-5"),))
        cache = ResponseCache()
        client = GatewayClient({"anthropic": provider}, cache=cache)

        client.call_sync(ModelRequest(prompt="same", require_durable_audit=True), operator="alice")
        client.call_sync(
            ModelRequest(prompt="same", system="Rule Alpha", tool_state="s1", require_durable_audit=True),
            operator="alice",
        )
        client.call_sync(
            ModelRequest(prompt="same", system="Rule Beta", tool_state="s1", require_durable_audit=True),
            operator="alice",
        )
        # Cache hit on Rule Alpha also carries system_sha256.
        monkeypatch.setattr(client_mod, "_cache_is_permitted", lambda: True)
        client.call_sync(
            ModelRequest(prompt="same", system="Rule Alpha", tool_state="s1", require_durable_audit=True),
            operator="alice",
        )
        # Budget refusals on both call_sync and stream_sync also carry system_sha256.
        budget.set_limits(per_operator_usd=0.0001, global_usd=0.0001)
        with pytest.raises(client_mod.BudgetExceeded):
            client.call_sync(
                ModelRequest(prompt="same", system="Rule Gamma", estimated_usd=1.0, require_durable_audit=True),
                operator="alice",
            )
        with pytest.raises(client_mod.BudgetExceeded):
            list(
                client.stream_sync(
                    ModelRequest(prompt="same", system="Rule Delta", estimated_usd=1.0), operator="alice"
                )
            )
    finally:
        audit.set_durable_sink(None)

    assert "system_sha256" not in written[0]
    assert written[1]["prompt_sha256"] == written[2]["prompt_sha256"] == audit.prompt_fingerprint("same")
    assert written[1]["system_sha256"] == audit.prompt_fingerprint("Rule Alpha")
    assert written[2]["system_sha256"] == audit.prompt_fingerprint("Rule Beta")
    assert written[1]["system_sha256"] != written[2]["system_sha256"]
    assert written[3]["served_by"] == "cache"
    assert written[3]["system_sha256"] == audit.prompt_fingerprint("Rule Alpha")
    assert written[4]["system_sha256"] == audit.prompt_fingerprint("Rule Gamma")
    assert written[5]["system_sha256"] == audit.prompt_fingerprint("Rule Delta")
    for label in ("Rule Alpha", "Rule Beta", "Rule Gamma", "Rule Delta"):
        assert label not in str(written)


def test_audit_and_telemetry_persist_prompt_cache_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[dict[str, Any]] = []
    span_attrs: list[dict[str, Any]] = []

    class _Tracer:
        def start_span(self, name: str, kind: Any = None, start_time: int = 0, attributes: Any = None) -> Any:
            span_attrs.append(dict(attributes or {}))
            return SimpleNamespace(end=lambda end_time=None: None)

    audit.set_durable_sink(lambda entry: (written.append(dict(entry)), True)[1])
    genai_semconv.set_tracer_for_testing(_Tracer())
    try:
        monkeypatch.setattr(client_mod, "resolve_chain", lambda role: (ChainLeg("anthropic", "claude-opus-5"),))

        # 1. Uncached buffered call keeps exact prior audit/span keys (no cache fields).
        uncached = SimpleNamespace(
            supports_prompt_cache=True,
            complete=lambda **kw: AdapterResult("a", tokens_in=12, tokens_out=4, cost_usd=0.01),
        )
        GatewayClient({"anthropic": uncached}, cache=ResponseCache()).call_sync(
            ModelRequest(prompt="p1", require_durable_audit=True), operator="alice"
        )

        # 2. Cached buffered call with tokens_in=0 persists additive cache counts and
        # folds them into gen_ai.usage.input_tokens without dropping cache buckets.
        cached = SimpleNamespace(
            supports_prompt_cache=True,
            complete=lambda **kw: AdapterResult(
                "b",
                tokens_in=0,
                tokens_out=6,
                cost_usd=0.02,
                cache_read_tokens=2_000,
                cache_creation_tokens=500,
            ),
        )
        GatewayClient({"anthropic": cached}, cache=ResponseCache()).call_sync(
            ModelRequest(prompt="p2", prompt_cache="5m", require_durable_audit=True), operator="alice"
        )

        # 3. Cached streaming call (read-only) persists cache_read_tokens and omits zero creation bucket.
        #    Keep require_durable_audit=False so stream_sync runs _stream_one_leg instead of buffering via call_sync.
        streamed = SimpleNamespace(
            supports_streaming=True,
            supports_prompt_cache=True,
            stream=lambda **kw: iter(
                (
                    StreamChunk(tokens_in=10, cache_read_tokens=800, cache_creation_tokens=0),
                    StreamChunk(text="hi"),
                    StreamChunk(tokens_out=3),
                )
            ),
        )
        list(
            GatewayClient({"anthropic": streamed}, cache=ResponseCache()).stream_sync(
                ModelRequest(prompt="p3", prompt_cache="5m"), operator="alice"
            )
        )

        # 4. Buffered fallback inside stream_sync (write-only) persists cache_creation_tokens.
        fallback = SimpleNamespace(
            supports_streaming=False,
            supports_prompt_cache=True,
            complete=lambda **kw: AdapterResult(
                "c", tokens_in=7, tokens_out=2, cost_usd=0.01, cache_creation_tokens=300
            ),
        )
        list(
            GatewayClient({"anthropic": fallback}, cache=ResponseCache()).stream_sync(
                ModelRequest(prompt="p4", prompt_cache="1h"), operator="alice"
            )
        )
    finally:
        genai_semconv.set_tracer_for_testing(None)
        audit.set_durable_sink(None)

    assert "cache_read_tokens" not in written[0]
    assert "cache_creation_tokens" not in written[0]
    assert span_attrs[0]["gen_ai.usage.input_tokens"] == 12
    assert "gen_ai.usage.cache_read.input_tokens" not in span_attrs[0]

    assert written[1]["tokens_in"] == 0
    assert written[1]["cache_read_tokens"] == 2_000
    assert written[1]["cache_creation_tokens"] == 500
    assert span_attrs[1]["gen_ai.usage.input_tokens"] == 2_500
    assert span_attrs[1]["gen_ai.usage.cache_read.input_tokens"] == 2_000
    assert span_attrs[1]["gen_ai.usage.cache_write.input_tokens"] == 500

    assert written[2]["timings"]["execution_path"] == "streaming"
    assert written[2]["tokens_in"] == 10
    assert written[2]["cache_read_tokens"] == 800
    assert "cache_creation_tokens" not in written[2]
    assert span_attrs[2]["gen_ai.usage.input_tokens"] == 810
    assert span_attrs[2]["gen_ai.usage.cache_read.input_tokens"] == 800
    assert "gen_ai.usage.cache_write.input_tokens" not in span_attrs[2]

    assert written[3]["timings"]["execution_path"] == "buffered_fallback"
    assert written[3]["tokens_in"] == 7
    assert "cache_read_tokens" not in written[3]
    assert written[3]["cache_creation_tokens"] == 300
    assert span_attrs[3]["gen_ai.usage.input_tokens"] == 307
    assert "gen_ai.usage.cache_read.input_tokens" not in span_attrs[3]
    assert span_attrs[3]["gen_ai.usage.cache_write.input_tokens"] == 300
