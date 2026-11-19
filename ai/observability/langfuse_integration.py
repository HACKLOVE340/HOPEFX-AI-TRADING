"""
§15 — Langfuse SDK + OpenTelemetry Integration

Instruments LLM calls with Langfuse @observe decorator and OTel GenAI
semantic convention spans. Configured via environment variables, gracefully
degrades if the Langfuse server is not running.

Owner decision: Langfuse SDK + OTel (recommended).

Environment variables:
    LANGFUSE_PUBLIC_KEY   — Langfuse public key
    LANGFUSE_SECRET_KEY   — Langfuse secret key
    LANGFUSE_HOST         — Langfuse server URL (default: http://localhost:3000)
    LANGFUSE_ENABLED      — "true"/"false" to enable/disable (default: false)
"""

from __future__ import annotations

import os
import time
import json
import logging
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Generator

logger = logging.getLogger(__name__)

# Langfuse SDK — gracefully degrade if not installed or not configured
try:
    from langfuse import Langfuse, observe, get_client
    _LANGFUSE_AVAILABLE = True
except ImportError:
    _LANGFUSE_AVAILABLE = False
    logger.warning(
        "langfuse not installed — external observability will be unavailable. "
        "Install with: pip install langfuse"
    )

# OpenTelemetry — gracefully degrade
try:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )
    from opentelemetry import trace
    from opentelemetry.trace import SpanKind
    _OTEL_AVAILABLE = True
except ImportError:
    _OTEL_AVAILABLE = False
    logger.warning(
        "opentelemetry not installed — OTel spans will be unavailable. "
        "Install with: pip install opentelemetry-sdk"
    )


def _langfuse_enabled() -> bool:
    """Check if Langfuse integration is enabled via env var."""
    return os.getenv("LANGFUSE_ENABLED", "false").lower() in {"true", "1", "yes", "on"}


@dataclass
class TraceRecord:
    """A single trace record captured during LLM operations."""

    name: str
    trace_id: str
    input: str
    output: str
    model: str
    metadata: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    tokens_input: int = 0
    tokens_output: int = 0
    span_id: str = ""
    parent_span_id: str = ""
    status: str = "ok"
    error: str = ""


@dataclass
class ObservabilityStatus:
    """Status of the observability integration."""

    langfuse_available: bool
    langfuse_enabled: bool
    langfuse_host: str
    langfuse_configured: bool
    otel_available: bool
    otel_provider_initialized: bool
    records_captured: int = 0

    @property
    def is_active(self) -> bool:
        return self.langfuse_enabled and self.langfuse_available


class LangfuseObservability:
    """
    Manages Langfuse tracing and OTel span emission for LLM calls.

    - Instruments functions with @observe for automatic tracing
    - Emits OTel GenAI semantic convention spans
    - Gracefully degrades if Langfuse server is not running
    - Captures traces locally when server is unreachable
    """

    _instance: LangfuseObservability | None = None

    def __new__(cls, *args, **kwargs) -> LangfuseObservability:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(
        self,
        host: str | None = None,
        public_key: str | None = None,
        secret_key: str | None = None,
        enabled: bool | None = None,
    ) -> None:
        if self._initialized:
            return
        self._initialized = True

        self._langfuse: Any | None = None
        self._otel_provider: Any | None = None
        self._otel_exporter: Any | None = None
        self._local_records: list[TraceRecord] = []

        self._host = host or os.getenv("LANGFUSE_HOST", "http://localhost:3000")
        self._public_key = public_key or os.getenv("LANGFUSE_PUBLIC_KEY", "")
        self._secret_key = secret_key or os.getenv("LANGFUSE_SECRET_KEY", "")
        self._enabled = enabled if enabled is not None else _langfuse_enabled()

        self._initialize()

    def _initialize(self) -> None:
        """Initialize Langfuse client and OTel provider."""
        if self._enabled and _LANGFUSE_AVAILABLE:
            if self._public_key and self._secret_key:
                try:
                    self._langfuse = Langfuse(
                        public_key=self._public_key,
                        secret_key=self._secret_key,
                        host=self._host,
                    )
                    logger.info(
                        "Langfuse client initialized: %s", self._host
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to initialize Langfuse client: %s — "
                        "using local-only mode",
                        exc,
                    )
                    self._enabled = False
            else:
                logger.info(
                    "LANGFUSE_ENABLED=true but keys not set — "
                    "using local-only mode (capturing traces)"
                )
                # Still create a client in disabled mode to capture locally
                try:
                    self._langfuse = Langfuse(
                        public_key=self._public_key or "pk-lf-local",
                        secret_key=self._secret_key or "sk-lf-local",
                        host=self._host,
                    )
                except Exception:
                    self._langfuse = None
        elif _LANGFUSE_AVAILABLE:
            logger.info("Langfuse not enabled — using local-only mode")

        if _OTEL_AVAILABLE:
            try:
                self._otel_exporter = InMemorySpanExporter()
                self._otel_provider = TracerProvider()
                self._otel_provider.add_span_processor(
                    SimpleSpanProcessor(self._otel_exporter)
                )
                trace.set_tracer_provider(self._otel_provider)
                logger.info("OpenTelemetry provider initialized")
            except Exception as exc:
                logger.warning("Failed to init OTel: %s", exc)

    @property
    def is_active(self) -> bool:
        """True if Langfuse is enabled and available."""
        return self._enabled and _LANGFUSE_AVAILABLE and self._langfuse is not None

    @property
    def is_available(self) -> bool:
        """True if at least one observability backend is available."""
        return self.is_active or self._local_records is not None

    def get_status(self) -> ObservabilityStatus:
        """Return the current status of the observability integration."""
        return ObservabilityStatus(
            langfuse_available=_LANGFUSE_AVAILABLE,
            langfuse_enabled=self._enabled,
            langfuse_host=self._host,
            langfuse_configured=bool(self._public_key and self._secret_key),
            otel_available=_OTEL_AVAILABLE,
            otel_provider_initialized=self._otel_provider is not None,
            records_captured=len(self._local_records),
        )

    def flush(self) -> None:
        """Flush all buffered traces to the Langfuse server."""
        if self._langfuse is not None:
            try:
                self._langfuse.flush()
            except Exception as exc:
                logger.debug("Langfuse flush error: %s", exc)

    def get_local_records(self) -> list[TraceRecord]:
        """Return all locally captured trace records."""
        return list(self._local_records)

    def _capture_trace(
        self,
        name: str,
        input_text: str,
        output_text: str,
        model: str,
        metadata: dict[str, Any],
        latency_ms: float,
        tokens_in: int = 0,
        tokens_out: int = 0,
        status: str = "ok",
        error: str = "",
    ) -> TraceRecord:
        """Capture a trace record locally and optionally send to Langfuse."""
        trace_id = ""
        span_id = ""

        if self._langfuse is not None:
            try:
                # Use the Langfuse context to get trace IDs
                ctx = self._langfuse.get_current_trace_id() if hasattr(
                    self._langfuse, "get_current_trace_id"
                ) else ""
                trace_id = ctx or ""
            except Exception:
                pass

        record = TraceRecord(
            name=name,
            trace_id=trace_id,
            input=input_text,
            output=output_text,
            model=model,
            metadata=metadata,
            latency_ms=latency_ms,
            tokens_input=tokens_in,
            tokens_output=tokens_out,
            span_id=span_id,
            status=status,
            error=error,
        )

        self._local_records.append(record)

        # Send to Langfuse if active
        if self.is_active and self._langfuse is not None:
            try:
                self._langfuse.update_current_trace(
                    name=name,
                    input=input_text,
                    output=output_text,
                    metadata={
                        "model": model,
                        "latency_ms": round(latency_ms, 2),
                        "tokens_in": tokens_in,
                        "tokens_out": tokens_out,
                        **metadata,
                    },
                )
                self._langfuse.score_current_trace(
                    name=f"{name}_latency",
                    value=round(latency_ms, 2),
                )
            except Exception as exc:
                logger.debug("Langfuse trace send error: %s", exc)

        return record

    @contextmanager
    def trace(
        self,
        name: str,
        model: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> Generator[dict[str, Any], None, None]:
        """
        Context manager that wraps an operation with tracing.

        Usage:
            with obs.trace("generate", model="llama3") as ctx:
                result = generate(prompt)
                ctx["output"] = result
                ctx["latency_ms"] = elapsed
        """
        metadata = metadata or {}
        start = time.time()
        ctx: dict[str, Any] = {
            "name": name,
            "model": model,
            "metadata": metadata,
            "input": "",
            "output": "",
            "tokens_in": 0,
            "tokens_out": 0,
        }

        # Emit OTel span if available
        otel_span = None
        if _OTEL_AVAILABLE and self._otel_provider is not None:
            try:
                tracer = self._otel_provider.get_tracer("hopefx-observability")
                otel_span = tracer.start_span(
                    name=f"llm.{name}",
                    kind=SpanKind.CLIENT,
                    attributes={
                        "gen_ai.system": "hopefx",
                        "gen_ai.request.model": model,
                        **{f"hopefx.{k}": str(v) for k, v in metadata.items()},
                    },
                )
            except Exception as exc:
                logger.debug("OTel span error: %s", exc)

        try:
            yield ctx
            ctx["latency_ms"] = (time.time() - start) * 1000
            self._capture_trace(
                name=name,
                input_text=ctx.get("input", ""),
                output_text=ctx.get("output", ""),
                model=ctx.get("model", ""),
                metadata=ctx.get("metadata", {}),
                latency_ms=ctx["latency_ms"],
                tokens_in=ctx.get("tokens_in", 0),
                tokens_out=ctx.get("tokens_out", 0),
            )
        except Exception as exc:
            ctx["latency_ms"] = (time.time() - start) * 1000
            self._capture_trace(
                name=name,
                input_text=ctx.get("input", ""),
                output_text="",
                model=ctx.get("model", ""),
                metadata=ctx.get("metadata", {}),
                latency_ms=ctx["latency_ms"],
                status="error",
                error=str(exc),
            )
            raise
        finally:
            if otel_span is not None:
                try:
                    otel_span.end()
                except Exception:
                    pass

    def trace_llm_call(
        self,
        name: str,
        prompt: str,
        response: str,
        model: str = "",
        tokens_in: int = 0,
        tokens_out: int = 0,
        metadata: dict[str, Any] | None = None,
        latency_ms: float = 0.0,
    ) -> TraceRecord:
        """Directly trace a completed LLM call without a context manager."""
        return self._capture_trace(
            name=name,
            input_text=prompt,
            output_text=response,
            model=model,
            metadata=metadata or {},
            latency_ms=latency_ms,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )

    def export_records_json(self) -> str:
        """Export all local records as a JSON string."""
        return json.dumps(
            [
                {
                    "name": r.name,
                    "trace_id": r.trace_id,
                    "input": r.input[:500],
                    "output": r.output[:500],
                    "model": r.model,
                    "metadata": r.metadata,
                    "latency_ms": r.latency_ms,
                    "tokens_input": r.tokens_input,
                    "tokens_output": r.tokens_output,
                    "status": r.status,
                    "error": r.error,
                }
                for r in self._local_records
            ],
            indent=2,
        )

    def clear_records(self) -> None:
        """Clear all local trace records."""
        self._local_records.clear()


# Module-level singleton accessor
_obs_instance: LangfuseObservability | None = None


def get_observability() -> LangfuseObservability:
    """Get or create the singleton LangfuseObservability instance."""
    global _obs_instance
    if _obs_instance is None:
        _obs_instance = LangfuseObservability()
    return _obs_instance
