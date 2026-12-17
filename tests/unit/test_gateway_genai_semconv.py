"""Every gateway call emits an OpenTelemetry GenAI span -- without content.

Attribute names are from open-telemetry/semantic-conventions-genai
(Apache-2.0), docs/gen-ai/client-inference.md, read at e6658f14. Prompts and
completions are Opt-In there and are never set here.
"""

from __future__ import annotations

from typing import Any

import pytest

from ai.gateway import genai_semconv
from ai.gateway.client import GatewayClient


class _Span:
    def __init__(self, name: str, kind: Any, start_time: int, attributes: dict[str, Any]) -> None:
        self.name, self.kind, self.start_time, self.attributes = name, kind, start_time, dict(attributes)
        self.end_time: int | None = None

    def end(self, end_time: int | None = None) -> None:
        self.end_time = end_time


class _Tracer:
    def __init__(self) -> None:
        self.spans: list[_Span] = []

    def start_span(self, name: str, kind: Any = None, start_time: int = 0, attributes: Any = None) -> _Span:
        s = _Span(name, kind, start_time, attributes or {})
        self.spans.append(s)
        return s


@pytest.fixture()
def tracer() -> Any:
    t = _Tracer()
    genai_semconv.set_tracer_for_testing(t)
    yield t
    genai_semconv.set_tracer_for_testing(None)


def _served(**over: Any) -> dict[str, Any]:
    base = dict(
        operator="op",
        role="reasoning",
        prompt="SECRET PROMPT TEXT",
        attempts=[{"provider": "anthropic", "model": "claude-x", "reason": "served"}],
        served_by="anthropic",
        model="claude-x",
        latency_ms=120.0,
        cost_usd=0.01,
        tokens_in=11,
        tokens_out=22,
    )
    base.update(over)
    return base


def test_served_call_maps_to_semconv_attributes() -> None:
    a = genai_semconv.attributes_for_call(_served())
    assert a["gen_ai.operation.name"] == "chat"
    assert a["gen_ai.provider.name"] == "anthropic"
    assert a["gen_ai.request.model"] == "claude-x"
    assert a["gen_ai.response.model"] == "claude-x"
    assert a["gen_ai.usage.input_tokens"] == 11
    assert a["gen_ai.usage.output_tokens"] == 22
    assert "gen_ai.usage.cache_read.input_tokens" not in a
    assert "gen_ai.usage.cache_write.input_tokens" not in a
    assert "error.type" not in a


def test_prompt_cache_tokens_fold_into_input_and_emit_when_nonzero() -> None:
    # Uncached input + cache read + cache write -> total input = 260 plus breakdowns.
    both = genai_semconv.attributes_for_call(_served(tokens_in=10, cache_read_tokens=200, cache_creation_tokens=50))
    assert both["gen_ai.usage.input_tokens"] == 260
    assert both["gen_ai.usage.cache_read.input_tokens"] == 200
    assert both["gen_ai.usage.cache_write.input_tokens"] == 50

    # Zero uncached input with cache read still populates gen_ai.usage.input_tokens.
    read_only = genai_semconv.attributes_for_call(_served(tokens_in=0, cache_read_tokens=500, cache_creation_tokens=0))
    assert read_only["gen_ai.usage.input_tokens"] == 500
    assert read_only["gen_ai.usage.cache_read.input_tokens"] == 500
    assert "gen_ai.usage.cache_write.input_tokens" not in read_only

    # Response-cache hit never emits provider usage attributes.
    hit = genai_semconv.attributes_for_call(
        _served(served_by="cache", attempts=[{"provider": "cache"}], tokens_in=0, cache_read_tokens=500)
    )
    assert "gen_ai.usage.input_tokens" not in hit
    assert "gen_ai.usage.cache_read.input_tokens" not in hit


def test_no_content_ever_reaches_an_attribute() -> None:
    a = genai_semconv.attributes_for_call(_served())
    assert all("SECRET" not in str(v) for v in a.values())
    assert not any(k.startswith(("gen_ai.input", "gen_ai.output", "gen_ai.system_instructions")) for k in a)


@pytest.mark.parametrize(
    "ours,theirs",
    [("google", "gcp.gemini"), ("xai", "x_ai"), ("moonshot", "moonshot_ai"), ("mistral", "mistral"), ("qwen", "qwen")],
)
def test_provider_names_use_well_known_values(ours: str, theirs: str) -> None:
    a = genai_semconv.attributes_for_call(_served(served_by=ours, attempts=[{"provider": ours}]))
    assert a["gen_ai.provider.name"] == theirs


def test_embedding_and_failure_and_cache() -> None:
    e = genai_semconv.attributes_for_call(_served(role="embedding", tokens_out=0))
    assert e["gen_ai.operation.name"] == "embeddings"
    failed = genai_semconv.attributes_for_call(
        _served(served_by=None, attempts=[{"provider": "openai", "model": "m", "reason": "timeout"}], tokens_in=0)
    )
    assert failed["error.type"] == "timeout"
    assert failed["gen_ai.provider.name"] == "openai"
    hit = genai_semconv.attributes_for_call(_served(served_by="cache", attempts=[{"provider": "cache"}], tokens_in=0))
    assert hit["hopefx.gateway.cached"] is True
    assert "gen_ai.usage.input_tokens" not in hit


def test_span_name_kind_and_duration(tracer: Any) -> None:
    genai_semconv.emit_call_span(_served(latency_ms=250.0))
    (s,) = tracer.spans
    assert s.name == "chat claude-x"
    assert s.kind == genai_semconv.CLIENT_KIND
    assert s.end_time - s.start_time == pytest.approx(250_000_000, rel=1e-3)


def test_gateway_audit_path_emits_the_span(tracer: Any) -> None:
    """Removing the hook from `_record_audit` fails this test."""
    GatewayClient._record_audit(**_served())
    assert [s.name for s in tracer.spans] == ["chat claude-x"]


def test_a_broken_tracer_never_breaks_a_model_call() -> None:
    class Boom:
        def start_span(self, *a: Any, **k: Any) -> Any:
            raise RuntimeError("exporter down")

    genai_semconv.set_tracer_for_testing(Boom())
    try:
        GatewayClient._record_audit(**_served())  # must not raise
    finally:
        genai_semconv.set_tracer_for_testing(None)
