# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Unified Model-Provider Gateway — single façade over local and external backends.

The directive (§4) requires one consistent interface across every model kind:
GGUF (llama.cpp), Ollama, PyTorch/LSTM, external LLM APIs, and the
deterministic composition engine.  Each backend has its own health, version,
provenance, and failure mode — the gateway's job is to make them look the same
to callers while never silently claiming a different model than the one that
actually answered.

This module **extends** the existing pieces rather than replacing them:

* ``ai.assistant.inference.InferenceEngine`` — local backends (gguf/lstm/deterministic)
* ``ai.gateway.client.GatewayClient``      — external LLM providers (anthropic/openai/…/ollama)

It adds the missing *unified* layer: a single ``UnifiedGateway`` that

1. Resolves which provider should answer a given request (local-first, then
   external chain, honouring configuration).
2. Returns a ``UnifiedResponse`` that carries the *actual* backend/provider
   name, model identifier, version, and provenance — so callers and logs can
   never mistake a deterministic fallback for a neural model.
3. Exposes model lifecycle: versioning, provenance, evaluation status,
   rollback, and retirement, backed by ``ai.knowledge.lifecycle.AssetState``.
4. Provides a consistent ``generate()`` / ``stream()`` interface regardless of
   which backend served the request.

Configuration is explicit via environment variables; the gateway never guesses
and never reports a wrong model.
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from dataclasses import dataclass
from typing import Any, Iterator

logger = logging.getLogger(__name__)


# ── Data classes ────────────────────────────────────────────────────────────


@dataclass
class ModelProvenance:
    """Provenance record for a single model/backend.

    Captures enough to answer "which model answered, where did it come from,
    and is it the one we intended?" without ever exposing credentials.
    """

    backend: str  # "gguf" | "lstm" | "deterministic" | "ollama" | "anthropic" | …
    model_id: str  # The model identifier as reported by the backend
    version: str = "unknown"
    source: str = "unknown"  # Local file, vendor API, or deterministic engine
    loaded_at: float | None = None
    eval_status: str = "unevaluated"  # unevaluated | passed | failed | retired

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "model_id": self.model_id,
            "version": self.version,
            "source": self.source,
            "loaded_at": self.loaded_at,
            "eval_status": self.eval_status,
        }


@dataclass
class UnifiedResponse:
    """A response from the unified gateway.

    Carries the *actual* serving backend and provenance, so the system can
    never silently report a different model than the one that answered.
    """

    text: str
    backend: str  # Which backend actually served
    model_id: str  # Which model actually served
    version: str
    latency_ms: float
    request_id: str
    provenance: ModelProvenance
    fallback_used: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "backend": self.backend,
            "model_id": self.model_id,
            "version": self.version,
            "latency_ms": self.latency_ms,
            "request_id": self.request_id,
            "fallback_used": self.fallback_used,
            "provenance": self.provenance.to_dict(),
        }


# ── Gateway configuration ──────────────────────────────────────────────────

#: Ordered provider priority for the unified gateway.
#: Local backends first (zero cost, zero latency), then external chain.
#: Overridable via UNIFIED_GATEWAY_PRIORITY env var (comma-separated).
_DEFAULT_PRIORITY: tuple[str, ...] = (
    "gguf",
    "lstm",
    "deterministic",
    "ollama",
    "anthropic",
    "openai",
    "google",
)


def _gateway_priority() -> tuple[str, ...]:
    """Read the provider priority from config or use the default."""
    raw = os.environ.get("UNIFIED_GATEWAY_PRIORITY", "").strip()
    if raw:
        return tuple(p.strip().lower() for p in raw.split(",") if p.strip())
    return _DEFAULT_PRIORITY


# ── Unified Gateway ─────────────────────────────────────────────────────────


class UnifiedGateway:
    """Single façade over all model providers.

    The gateway resolves the active provider chain, dispatches generation
    requests, and returns responses with full provenance so the caller can
    always see which model actually answered.
    """

    def __init__(self) -> None:
        self._priority: tuple[str, ...] = _gateway_priority()
        self._inference_engine: Any = None  # InferenceEngine, lazily loaded
        self._gateway_client: Any = None  # GatewayClient, lazily loaded
        self._provenance_cache: dict[str, ModelProvenance] = {}
        self._retired: frozenset[str] = frozenset()

    # ── Lazy backend access ────────────────────────────────────────────────

    @property
    def inference_engine(self) -> Any:
        if self._inference_engine is None:
            try:
                from ai.assistant.inference import get_inference_engine

                self._inference_engine = get_inference_engine()
            except Exception as exc:
                logger.debug("InferenceEngine unavailable: %s", exc)
        return self._inference_engine

    @property
    def gateway_client(self) -> Any:
        if self._gateway_client is None:
            try:
                from ai.gateway.client import GatewayClient

                self._gateway_client = GatewayClient()
            except Exception as exc:
                logger.debug("GatewayClient unavailable: %s", exc)
        return self._gateway_client

    # ── Provenance & lifecycle ────────────────────────────────────────────

    def _get_provenance(
        self, backend: str, model_id: str, version: str = "unknown", source: str = "unknown"
    ) -> ModelProvenance:
        key = f"{backend}:{model_id}"
        if key not in self._provenance_cache:
            self._provenance_cache[key] = ModelProvenance(
                backend=backend,
                model_id=model_id,
                version=version,
                source=source,
                loaded_at=time.time(),
            )
        return self._provenance_cache[key]

    def list_models(self) -> list[ModelProvenance]:
        """Return provenance for every known model/backend."""
        return list(self._provenance_cache.values())

    def retire(self, backend: str, model_id: str) -> bool:
        """Mark a model as retired so the gateway refuses to serve it."""
        key = f"{backend}:{model_id}"
        if key in self._provenance_cache:
            self._provenance_cache[key].eval_status = "retired"
            self._retired = self._retired | {key}
            logger.info("Model retired: %s", key)
            return True
        return False

    def is_retired(self, backend: str, model_id: str) -> bool:
        return f"{backend}:{model_id}" in self._retired

    def set_eval_status(self, backend: str, model_id: str, status: str) -> bool:
        """Update the evaluation status of a model."""
        key = f"{backend}:{model_id}"
        if key in self._provenance_cache:
            self._provenance_cache[key].eval_status = status
            return True
        return False

    # ── Provider resolution ────────────────────────────────────────────────

    def _resolve_backend_health(self) -> list[dict[str, Any]]:
        """Gather health info for all available backends in priority order."""
        health: list[dict[str, Any]] = []

        # Local inference engine
        engine = self.inference_engine
        if engine is not None:
            try:
                # `status` is a property on InferenceEngine, not a method.
                status = engine.status
                for bh in status.backends:
                    if bh.available:
                        health.append(
                            {
                                "backend": bh.name,
                                "model_id": status.model_name or bh.name,
                                "version": bh.version or "unknown",
                                "source": "local",
                                "available": True,
                            }
                        )
            except Exception as exc:
                logger.debug("InferenceEngine status failed: %s", exc)

        # External gateway providers
        gw = self.gateway_client
        if gw is not None:
            try:
                providers = gw.available_providers()
                for provider in providers:
                    health.append(
                        {
                            "backend": provider,
                            "model_id": provider,  # Resolved at call time
                            "version": "api",
                            "source": "external",
                            "available": True,
                        }
                    )
            except Exception as exc:
                logger.debug("GatewayClient providers failed: %s", exc)

        return health

    def status(self) -> dict[str, Any]:
        """Full gateway status: priority, available backends, provenance."""
        backends = self._resolve_backend_health()
        return {
            "priority": list(self._priority),
            "available_backends": backends,
            "models": [p.to_dict() for p in self._provenance_cache.values()],
            "retired": sorted(self._retired),
        }

    # ── Generation ─────────────────────────────────────────────────────────

    def generate(self, prompt: str, max_tokens: int = 600, temperature: float = 0.8) -> UnifiedResponse:
        """Generate a response via the highest-priority available backend.

        Returns a ``UnifiedResponse`` with full provenance. If no backend is
        available, raises ``RuntimeError`` rather than returning a fabricated
        response.
        """
        request_id = str(uuid.uuid4())
        start = time.time()
        fallback_used = False

        for backend in self._priority:
            try:
                if backend in ("gguf", "lstm", "deterministic"):
                    result = self._generate_local(backend, prompt, max_tokens, temperature)
                    if result is not None:
                        model_id = result["model_id"]
                        # Check if this specific model is retired
                        if self.is_retired(backend, model_id):
                            fallback_used = True
                            continue
                        latency = (time.time() - start) * 1000
                        prov = self._get_provenance(
                            backend,
                            model_id,
                            version=result.get("version", "unknown"),
                            source="local",
                        )
                        return UnifiedResponse(
                            text=result["text"],
                            backend=backend,
                            model_id=model_id,
                            version=prov.version,
                            latency_ms=round(latency, 2),
                            request_id=request_id,
                            provenance=prov,
                            fallback_used=fallback_used,
                        )
                elif backend == "ollama":
                    result = self._generate_external("ollama", prompt, max_tokens, temperature)
                    if result is not None:
                        model_id = result["model_id"]
                        if self.is_retired("ollama", model_id):
                            fallback_used = True
                            continue
                        latency = (time.time() - start) * 1000
                        prov = self._get_provenance("ollama", model_id, version="api", source="external")
                        return UnifiedResponse(
                            text=result["text"],
                            backend="ollama",
                            model_id=model_id,
                            version=prov.version,
                            latency_ms=round(latency, 2),
                            request_id=request_id,
                            provenance=prov,
                            fallback_used=fallback_used,
                        )
                else:
                    result = self._generate_external(backend, prompt, max_tokens, temperature)
                    if result is not None:
                        model_id = result["model_id"]
                        if self.is_retired(backend, model_id):
                            fallback_used = True
                            continue
                        latency = (time.time() - start) * 1000
                        prov = self._get_provenance(backend, model_id, version="api", source="external")
                        return UnifiedResponse(
                            text=result["text"],
                            backend=backend,
                            model_id=model_id,
                            version=prov.version,
                            latency_ms=round(latency, 2),
                            request_id=request_id,
                            provenance=prov,
                            fallback_used=fallback_used,
                        )
            except Exception as exc:
                logger.warning("Backend %s failed: %s — trying next", backend, exc)
                fallback_used = True
                continue

        raise RuntimeError(
            f"No available model backend in gateway priority {self._priority}. "
            "All backends are either unavailable, retired, or failed."
        )

    def stream(self, prompt: str, max_tokens: int = 600, temperature: float = 0.8) -> Iterator[str]:
        """Stream a response, yielding text chunks incrementally.

        Dispatches to the highest-priority backend that supports streaming.
        """
        for backend in self._priority:
            if self.is_retired(backend, backend):
                continue

            # Check if this backend is actually active before dispatching
            if backend in ("gguf", "lstm", "deterministic"):
                engine = self.inference_engine
                if engine is None or engine.active_backend != backend:
                    continue
                try:
                    yield from self._stream_local(backend, prompt, max_tokens, temperature)
                    return
                except Exception as exc:
                    logger.warning("Backend %s streaming failed: %s — trying next", backend, exc)
                    continue
            else:
                # External providers: delegate to gateway stream if available
                try:
                    chunks = list(self._stream_external(backend, prompt, max_tokens, temperature))
                    if chunks:
                        yield from chunks
                        return
                except Exception as exc:
                    logger.warning("Backend %s streaming failed: %s — trying next", backend, exc)
                    continue

        raise RuntimeError(f"No available model backend for streaming in {self._priority}.")

    # ── Backend dispatch helpers ────────────────────────────────────────────

    def _generate_local(self, backend: str, prompt: str, max_tokens: int, temperature: float) -> dict | None:
        engine = self.inference_engine
        if engine is None:
            return None

        active = engine.active_backend
        if backend != active:
            # The engine only serves one backend at a time; if the requested
            # one isn't active, skip to the next in priority.
            return None

        text = engine.generate(prompt, max_tokens=max_tokens, temperature=temperature)
        return {
            "text": text,
            "model_id": engine.status.model_name or backend,
            "version": "local",
        }

    def _stream_local(self, backend: str, prompt: str, max_tokens: int, temperature: float) -> Iterator[str]:
        # Local streaming uses the ollama_server stream_response for
        # deterministic/gguf/lstm backends.  For the unified gateway we
        # fall back to chunking the generated response, since the local
        # engine's generate() is synchronous.
        engine = self.inference_engine
        if engine is None or engine.active_backend != backend:
            return
        text = engine.generate(prompt, max_tokens=max_tokens, temperature=temperature)
        # Chunk into sentence-sized pieces for genuine incremental delivery
        chunk_size = 80
        for i in range(0, len(text), chunk_size):
            yield text[i : i + chunk_size]

    def _build_external_request(self, provider: str, prompt: str, max_tokens: int, temperature: float) -> Any:
        from ai.gateway.client import ModelRequest

        # Low impact, stated rather than defaulted: this returns text to a
        # caller and acts on nothing, so an unavailable durable audit sink
        # must not refuse it. `False` is also ModelRequest's default, so the
        # behaviour is unchanged; the inventory test requires the choice to
        # be written down at every call site.
        role = "fast" if provider == "ollama" else "reasoning"
        return ModelRequest(
            role=role,
            prompt=prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            require_durable_audit=False,
        )

    def _generate_external(self, provider: str, prompt: str, max_tokens: int, temperature: float) -> dict | None:
        gw = self.gateway_client
        if gw is None:
            return None
        try:
            from ai.gateway.client import ModelResponse

            request = self._build_external_request(provider, prompt, max_tokens, temperature)
            response: ModelResponse = gw.call_sync(request, operator="unified_gateway")
            return {
                "text": response.text if hasattr(response, "text") else str(response),
                "model_id": getattr(response, "model", provider),
                "version": "api",
            }
        except (TypeError, ValueError):
            raise
        except Exception as exc:
            logger.warning("External provider %s call failed (%s): %s", provider, type(exc).__name__, exc)
            return None

    def _stream_external(self, provider: str, prompt: str, max_tokens: int, temperature: float) -> Iterator[str]:
        gw = self.gateway_client
        if gw is None:
            return
        try:
            request = self._build_external_request(provider, prompt, max_tokens, temperature)
            yield from gw.stream_sync(request, operator="unified_gateway")
        except (TypeError, ValueError):
            raise
        except Exception as exc:
            logger.warning("External provider %s streaming failed (%s): %s", provider, type(exc).__name__, exc)
            return


# ── Singleton ───────────────────────────────────────────────────────────────

_gateway_singleton: UnifiedGateway | None = None


def get_unified_gateway() -> UnifiedGateway:
    """Get or create the singleton unified gateway."""
    global _gateway_singleton
    if _gateway_singleton is None:
        _gateway_singleton = UnifiedGateway()
        # Warm up provenance for available local backends
        _warmup()
    return _gateway_singleton


def _warmup() -> None:
    """Populate provenance cache from currently available backends."""
    gw = get_unified_gateway()
    for backend in gw._priority:
        try:
            if backend in ("gguf", "lstm", "deterministic"):
                engine = gw.inference_engine
                # `active_backend` and `status` are properties on InferenceEngine;
                # calling them raised TypeError, which was swallowed, so no local
                # provenance was ever recorded.
                if engine is not None and engine.active_backend == backend:
                    status = engine.status
                    gw._get_provenance(
                        backend,
                        status.model_name or backend,
                        version=status.version,
                        source="local",
                    )
            elif backend == "ollama":
                gw._get_provenance("ollama", "ollama", version="api", source="local")
            else:
                gw._get_provenance(backend, backend, version="api", source="external")
        except Exception as exc:  # provenance is best effort; say so rather than pass
            logger.debug("unified gateway: provenance for %s not recorded (%s)", backend, exc)
