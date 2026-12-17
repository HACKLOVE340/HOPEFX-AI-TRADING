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

_otel_trace: Any = None
try:  # optional dependency; absent in some environments
    from opentelemetry import trace as _imported_otel_trace
    from opentelemetry.trace import SpanKind as _SpanKind

    _otel_trace = _imported_otel_trace
    CLIENT_KIND: Any = _SpanKind.CLIENT
except Exception:  # pragma: no cover - exercised only without opentelemetry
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
        tin = max(0, int(record.get("tokens_in") or 0))
        tout = max(0, int(record.get("tokens_out") or 0))
        cache_read = max(0, int(record.get("cache_read_tokens") or 0))
        cache_write = max(0, int(record.get("cache_creation_tokens") or 0))
        # Gateway cache counters are additive to uncached `tokens_in` (matching
        # Anthropic's usage shape and `adapters.estimate_cost`). GenAI semconv
        # (`client-inference.md` and `anthropic.md` @ e6658f14) counts total
        # input tokens in `gen_ai.usage.input_tokens` and emits cache buckets
        # only when non-zero.
        total_in = tin + cache_read + cache_write
        if total_in > 0:
            attrs["gen_ai.usage.input_tokens"] = total_in
        if cache_read > 0:
            attrs["gen_ai.usage.cache_read.input_tokens"] = cache_read
        if cache_write > 0:
            attrs["gen_ai.usage.cache_write.input_tokens"] = cache_write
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


def emit_agent_invocation_span(
    *, agent_id: str, department: str, success: bool, duration_ms: float
) -> dict[str, Any] | None:
    """Emit one best-effort span for an `ai.agent.loop.run_loop` run.

    Named and shaped after the GenAI semantic convention's `invoke_agent`
    operation (same reference as the module docstring) -- this is a span
    following that naming shape, not a claim of formal conformance with the
    convention.

    Only identifying metadata is recorded: agent id, department, duration and
    success/failure. Never the goal, a tool argument, an observation or any
    other call content (product decision R-64). Never raises: no tracer, no
    opentelemetry package, or a failing exporter must never fail the agent run
    this is observing.
    """
    try:
        tracer = _tracer()
        if tracer is None:
            return None
        end = time.time_ns()
        start = end - int(max(float(duration_ms), 0.0) * 1_000_000)
        attrs: dict[str, Any] = {
            "gen_ai.operation.name": "invoke_agent",
            "hopefx.agent.id": str(agent_id),
            "hopefx.agent.department": str(department),
            "hopefx.agent.success": bool(success),
        }
        span = tracer.start_span(f"invoke_agent {agent_id}", kind=CLIENT_KIND, start_time=start, attributes=attrs)
        span.end(end_time=end)
        return attrs
    except Exception:
        logger.debug("ai.agent: GenAI invoke_agent span emission failed", exc_info=True)
        return None


def emit_tool_execution_span(*, tool: str, success: bool, duration_ms: float) -> dict[str, Any] | None:
    """Emit one best-effort span for a `ai.tools.bus.ToolBus.invoke` dispatch.

    Named and shaped after the GenAI semantic convention's `execute_tool`
    operation (same reference as the module docstring); naming shape only, not
    a claim of formal conformance.

    Only the tool name, duration and success/failure are recorded -- never a
    tool argument or its result (product decision R-64). This is purely
    additive observability: it runs alongside, and never in place of, the
    existing permission/approval audit trail (`ToolBus._record*`), and a
    failure here must never fail the tool call it is observing.
    """
    try:
        tracer = _tracer()
        if tracer is None:
            return None
        end = time.time_ns()
        start = end - int(max(float(duration_ms), 0.0) * 1_000_000)
        attrs: dict[str, Any] = {
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": str(tool),
            "hopefx.tool.success": bool(success),
        }
        span = tracer.start_span(f"execute_tool {tool}", kind=CLIENT_KIND, start_time=start, attributes=attrs)
        span.end(end_time=end)
        return attrs
    except Exception:
        logger.debug("ai.tools: GenAI execute_tool span emission failed", exc_info=True)
        return None


def emit_chat_turn_span(
    *,
    mode: str,
    provider: str | None,
    model: str | None,
    tool_count: int,
    memory_items_included: int,
    inference_mode: str,
    duration_ms: float,
    success: bool,
) -> dict[str, Any] | None:
    """Emit one best-effort span for an ``ai.assistant.service`` turn without content."""
    try:
        tracer = _tracer()
        if tracer is None:
            return None
        end = time.time_ns()
        start = end - int(max(float(duration_ms), 0.0) * 1_000_000)
        provider_key = str(provider) if provider else "_OTHER"
        attrs: dict[str, Any] = {
            "gen_ai.operation.name": "chat_turn",
            "gen_ai.provider.name": PROVIDER_NAMES.get(provider_key, provider_key),
            "hopefx.chat.mode": str(mode),
            "hopefx.chat.tool_count": max(0, int(tool_count)),
            "hopefx.chat.memory_items": max(0, int(memory_items_included)),
            "hopefx.chat.inference_mode": str(inference_mode or "off"),
            "hopefx.chat.success": bool(success),
        }
        if model:
            attrs["gen_ai.response.model"] = str(model)
        span = tracer.start_span(f"chat_turn {mode}", kind=CLIENT_KIND, start_time=start, attributes=attrs)
        span.end(end_time=end)
        return attrs
    except Exception:
        logger.debug("ai.assistant: GenAI chat_turn span emission failed", exc_info=True)
        return None


__all__ = [
    "CLIENT_KIND",
    "PROVIDER_NAMES",
    "attributes_for_call",
    "emit_agent_invocation_span",
    "emit_call_span",
    "emit_chat_turn_span",
    "emit_tool_execution_span",
    "set_tracer_for_testing",
]
