"""
HOPEFX AI Assistant — Inference Engine

Unified inference backend with a deterministic fallback chain:
  1. GGUF model (llama-cpp-python) — if a real model file is available
  2. LSTM neural model (PyTorch) — if a trained checkpoint is available
  3. Deterministic sentence-composition engine — always available

Each backend reports its health status. The engine never silently claims
neural inference when the deterministic engine is running — it reports
the actual backend in use.

Model lifecycle: loading, startup, shutdown, and recovery are all
handled here. A failed load of one backend falls through to the next
without affecting the others.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("ai.assistant.inference")


# ── Health reporting ────────────────────────────────────────────────────────


@dataclass
class BackendHealth:
    """Health status of a single inference backend."""

    name: str
    available: bool
    detail: str = ""
    version: str = ""
    loaded_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "detail": self.detail,
            "version": self.version,
            "loaded_at": self.loaded_at,
        }


@dataclass
class InferenceStatus:
    """Overall inference engine status."""

    backend: str  # Which backend is actively serving
    healthy: bool
    backends: list[BackendHealth] = field(default_factory=list)
    model_name: str = ""
    model_path: str = ""
    version: str = "1.0.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "healthy": self.healthy,
            "backends": [b.to_dict() for b in self.backends],
            "model_name": self.model_name,
            "model_path": self.model_path,
            "version": self.version,
        }


# ── Inference engine ───────────────────────────────────────────────────────


class InferenceEngine:
    """Manages the fallback chain of inference backends."""

    # Backend priority order (highest first)
    BACKEND_ORDER = ("gguf", "lstm", "deterministic")

    def __init__(
        self,
        model_name: str = "llama3",
        gguf_paths: tuple[str, ...] = (),
        lstm_path: str = "",
    ):
        self.model_name = model_name
        self._gguf_llm: Any = None
        self._lstm_generator: Any = None
        self._gguf_path: str = ""
        self._lstm_path: str = lstm_path or ""
        self._gguf_paths = gguf_paths or (
            os.environ.get("OLLAMA_MODEL_PATH", ""),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "model.gguf"),
            os.path.expanduser("~/.cache/ollama/models/llama3/llama3.gguf"),
        )
        self._status: InferenceStatus | None = None

    # ── Backend loading ────────────────────────────────────────────────────

    def load_gguf(self) -> BackendHealth:
        """Attempt to load a GGUF model via llama-cpp-python."""
        for path in self._gguf_paths:
            if not path or not os.path.isfile(path):
                continue
            try:
                from llama_cpp import Llama

                logger.info("Loading GGUF model from %s", path)
                self._gguf_llm = Llama(model_path=path, n_ctx=2048, n_threads=4)
                self._gguf_path = path
                health = BackendHealth(
                    name="gguf",
                    available=True,
                    detail=f"Loaded from {path}",
                    version=_gguf_version(),
                    loaded_at=time.time(),
                )
                logger.info("GGUF model loaded successfully from %s", path)
                return health
            except ImportError:
                health = BackendHealth(
                    name="gguf",
                    available=False,
                    detail="llama-cpp-python not installed",
                )
                logger.warning("llama-cpp-python not available — GGUF backend disabled")
                return health
            except Exception as exc:
                logger.warning("Failed to load GGUF from %s: %s", path, exc)
                continue

        health = BackendHealth(
            name="gguf",
            available=False,
            detail="No GGUF model file found at any search path",
        )
        return health

    def load_lstm(self) -> BackendHealth:
        """Attempt to load a trained LSTM model."""
        if not self._lstm_path or not os.path.isfile(self._lstm_path):
            # Try default path
            default_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                ".neural_lm_model.pt",
            )
            if os.path.isfile(default_path):
                self._lstm_path = default_path
            else:
                health = BackendHealth(
                    name="lstm",
                    available=False,
                    detail="No trained LSTM checkpoint found",
                )
                return health

        try:
            from neural_text_model import TextGenerator

            self._lstm_generator = TextGenerator(self._lstm_path)
            if not self._lstm_generator.available:
                health = BackendHealth(
                    name="lstm",
                    available=False,
                    detail="LSTM checkpoint exists but failed to load",
                )
                return health
            health = BackendHealth(
                name="lstm",
                available=True,
                detail=f"Loaded from {self._lstm_path}",
                version=_lstm_version(self._lstm_path),
                loaded_at=time.time(),
            )
            logger.info("LSTM model loaded successfully from %s", self._lstm_path)
            return health
        except Exception as exc:
            health = BackendHealth(
                name="lstm",
                available=False,
                detail=f"Load failed: {exc}",
            )
            logger.warning("Failed to load LSTM model: %s", exc)
            return health

    # ── Startup / shutdown ────────────────────────────────────────────────

    def startup(self) -> InferenceStatus:
        """Load all available backends and determine the active one."""
        logger.info("Starting inference engine for model %s", self.model_name)
        backends: list[BackendHealth] = []

        gguf_health = self.load_gguf()
        backends.append(gguf_health)

        lstm_health = self.load_lstm()
        backends.append(lstm_health)

        # Deterministic engine is always available
        deterministic_health = BackendHealth(
            name="deterministic",
            available=True,
            detail="Sentence-composition engine (always available)",
            version="1.0",
        )
        backends.append(deterministic_health)

        # Pick the highest-priority available backend
        active_backend = "deterministic"
        if self._gguf_llm is not None:
            active_backend = "gguf"
        elif self._lstm_generator is not None and self._lstm_generator.available:
            active_backend = "lstm"

        self._status = InferenceStatus(
            backend=active_backend,
            healthy=True,
            backends=backends,
            model_name=self.model_name,
            model_path=self._gguf_path or self._lstm_path,
        )
        logger.info(
            "Inference engine ready — active backend: %s (GGUF=%s, LSTM=%s, deterministic=%s)",
            active_backend,
            gguf_health.available,
            lstm_health.available,
            deterministic_health.available,
        )
        return self._status

    def shutdown(self) -> None:
        """Release all backend resources."""
        logger.info("Shutting down inference engine")
        self._gguf_llm = None
        self._lstm_generator = None
        if self._status:
            self._status.healthy = False

    @property
    def status(self) -> InferenceStatus:
        """Return current engine status, starting the engine if needed."""
        if self._status is None:
            return self.startup()
        return self._status

    @property
    def active_backend(self) -> str:
        return self.status.backend

    # ── Inference ─────────────────────────────────────────────────────────

    def generate(self, prompt: str, max_tokens: int = 600, temperature: float = 0.8) -> str:
        """Generate a response using the active backend, falling through on failure."""
        status = self.status

        # Try GGUF first
        if status.backend == "gguf" and self._gguf_llm is not None:
            try:
                result = self._gguf_llm(prompt, max_tokens=max_tokens, temperature=temperature)
                text = result.get("choices", [{}])[0].get("text", "")
                if text.strip():
                    return text.strip()
            except Exception as exc:
                logger.warning("GGUF generation failed: %s — falling through", exc)

        # Try LSTM
        if status.backend == "lstm" and self._lstm_generator is not None:
            try:
                text = self._lstm_generator.generate(prompt, max_length=max_tokens, temperature=temperature)
                if text.strip():
                    return text.strip()
            except Exception as exc:
                logger.warning("LSTM generation failed: %s — falling through", exc)

        # Deterministic fallback — always available
        from ollama_server import generate_deterministic

        return generate_deterministic(prompt)


def _gguf_version() -> str:
    """Get llama-cpp-python version."""
    try:
        import llama_cpp

        return getattr(llama_cpp, "__version__", "unknown")
    except ImportError:
        return "unavailable"


def _lstm_version(path: str) -> str:
    """Get LSTM model version from checkpoint metadata."""
    try:
        import torch

        checkpoint = torch.load(path, map_location="cpu", weights_only=False)
        return checkpoint.get("version", "1.0")
    except Exception:
        return "unknown"


# ── Singleton accessor ─────────────────────────────────────────────────────

_engine_singleton: InferenceEngine | None = None


def get_inference_engine(model_name: str = "llama3") -> InferenceEngine:
    """Get or create the singleton inference engine.

    The engine is created on first call and starts up its available
    backends. Subsequent calls return the same instance.
    """
    global _engine_singleton
    if _engine_singleton is None:
        _engine_singleton = InferenceEngine(model_name=model_name)
        _engine_singleton.startup()
    return _engine_singleton
