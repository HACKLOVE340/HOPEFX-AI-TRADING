"""OpenTelemetry GenAI semantic-convention spans for every gateway call.

Reference: open-telemetry/semantic-conventions-genai (Apache-2.0),
``docs/gen-ai/client-inference.md`` read at commit e6658f14 (2026-11-08). Names
and well-known values follow that document; no code was copied.

Content is never recorded. Prompts, completions and system instructions are
Opt-In in the convention, and this platform's audit already keeps only a prompt
fingerprint; a span is not a second place for a prompt to leak to.

Emission is best effort: no tracer, no opentelemetry package, or a failing
exporter must never fail or slow a model call. The span is created after the
call from its measured latency, so it carries the true duration.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from typing import Any

logger = logging.getLogger(__name__)

try:  # optional dependency; absent in some environments
    from opentelemetry import trace as _otel_trace  # type: ignore[import-not-found]
    from opentelemetry.trace import SpanKind as _SpanKind  # type: ignore[import-not-found]

    CLIENT_KIND: Any = _SpanKind.CLIENT
except Exception:  # pragma: no cover - exercised only without opentelemetry
    _otel_trace = None
    CLIENT_KIND = "CLIENT"

#: Gateway provider keys -> semconv well-known `gen_ai.provider.name` values.
#: Keys without a well-known value pass through unchanged, as the spec allows.
PROVIDER_NAMES: Mapping[str, str] = {
    "anthropic": "anthropic",
    "openai": "openai",
    "google": "gcp.gemini",
    "ollama": "ollama",
    "deepseek": "deepseek",
    "mistral": "mistral",
    "groq": "groq",
    "xai": "x_ai",
    "moonshot": "moonshot_ai",
    "perplexity": "perplexity",
    "cohere": "cohere",
}

_tracer_override: Any = None


def set_tracer_for_testing(tracer: Any) -> None:
    global _tracer_override
    _tracer_override = tracer


def _tracer() -> Any:
    if _tracer_override is not None:
        return _tracer_override
    if _otel_trace is None:
        return None
    return _otel_trace.get_tracer("hopefx.ai.gateway")


def _operation(role: str) -> str:
    return "embeddings" if role == "embedding" else "chat"


def attributes_for_call(record: Mapping[str, Any]) -> dict[str, Any]:
    """Map one gateway audit record's fields to GenAI span attributes."""
    attempts = list(record.get("attempts") or [])
    served_by = record.get("served_by")
    first = attempts[0] if attempts else {}
    last = attempts[-1] if attempts else {}
    provider_key = served_by if served_by not in (None, "cache") else last.get("provider") or "_OTHER"
    model = record.get("model") or last.get("model") or first.get("model")
    attrs: dict[str, Any] = {
        "gen_ai.operation.name": _operation(str(record.get("role") or "")),
        "gen_ai.provider.name": PROVIDER_NAMES.get(str(provider_key), str(provider_key)),
        "hopefx.gateway.role": str(record.get("role") or ""),
        "hopefx.gateway.cached": served_by == "cache",
        "hopefx.gateway.attempts": len(attempts),
    }
    requested = first.get("model") or model
    if requested:
        attrs["gen_ai.request.model"] = str(requested)
    if served_by is None:
        attrs["error.type"] = str(last.get("reason") or "_OTHER")
        return attrs
    if model:
        attrs["gen_ai.response.model"] = str(model)
    if served_by != "cache":
        tin, tout = int(record.get("tokens_in") or 0), int(record.get("tokens_out") or 0)
        if tin > 0:
            attrs["gen_ai.usage.input_tokens"] = tin
        if tout > 0:
            attrs["gen_ai.usage.output_tokens"] = tout
    return attrs


def emit_call_span(record: Mapping[str, Any]) -> dict[str, Any] | None:
    """Emit one CLIENT span for a finished call. Never raises."""
    try:
        tracer = _tracer()
        if tracer is None:
            return None
        attrs = attributes_for_call(record)
        latency_ns = int(max(float(record.get("latency_ms") or 0.0), 0.0) * 1_000_000)
        end = time.time_ns()
        name = attrs["gen_ai.operation.name"]
        if "gen_ai.request.model" in attrs:
            name = f"{name} {attrs['gen_ai.request.model']}"
        span = tracer.start_span(name, kind=CLIENT_KIND, start_time=end - latency_ns, attributes=attrs)
        span.end(end_time=end)
        return attrs
    except Exception:
        logger.debug("ai.gateway: GenAI span emission failed", exc_info=True)
        return None


__all__ = ["CLIENT_KIND", "PROVIDER_NAMES", "attributes_for_call", "emit_call_span", "set_tracer_for_testing"]
