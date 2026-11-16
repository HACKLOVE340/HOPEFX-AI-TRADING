"""
Tests for the HOPEFX inference engine (ai/assistant/inference.py).

Covers:
  - Inference engine initialization
  - Backend health reporting
  - Deterministic fallback when no model is available
  - GGUF fallback (when llama-cpp-python is not available)
  - LSTM fallback (when checkpoint is not available)
  - Generation with different backends
  - Shutdown and recovery
"""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Ensure project root is in path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from ai.assistant.inference import (
    InferenceEngine,
    BackendHealth,
    InferenceStatus,
)


# ── Engine initialization ───────────────────────────────────────────────────

class TestEngineInit:
    """Test inference engine initialization."""

    def test_engine_creation(self):
        engine = InferenceEngine(model_name="test")
        assert engine.model_name == "test"
        assert engine._gguf_llm is None
        assert engine._lstm_generator is None

    def test_engine_status_before_startup(self):
        engine = InferenceEngine(model_name="test")
        # Status should trigger startup
        status = engine.status
        assert status.backend in ("gguf", "lstm", "deterministic")
        assert status.healthy is True
        assert len(status.backends) == 3

    def test_active_backend_property(self):
        engine = InferenceEngine(model_name="test")
        assert engine.active_backend in ("gguf", "lstm", "deterministic")


# ── Backend health reporting ───────────────────────────────────────────────

class TestBackendHealth:
    """Test backend health reporting."""

    def test_health_dict(self):
        health = BackendHealth(name="test", available=True, detail="ok", version="1.0")
        d = health.to_dict()
        assert d["name"] == "test"
        assert d["available"] is True
        assert d["detail"] == "ok"
        assert d["version"] == "1.0"

    def test_status_dict(self):
        status = InferenceStatus(
            backend="deterministic",
            healthy=True,
            backends=[BackendHealth(name="gguf", available=False, detail="no model")],
            model_name="llama3",
        )
        d = status.to_dict()
        assert d["backend"] == "deterministic"
        assert d["healthy"] is True
        assert len(d["backends"]) == 1
        assert d["backends"][0]["name"] == "gguf"

    def test_deterministic_always_available(self):
        engine = InferenceEngine(model_name="test")
        status = engine.startup()
        # Find deterministic backend
        det = [b for b in status.backends if b.name == "deterministic"]
        assert len(det) == 1
        assert det[0].available is True

    def test_gguf_unavailable_without_model(self, tmp_path):
        engine = InferenceEngine(
            model_name="test",
            gguf_paths=(str(tmp_path / "nonexistent.gguf"),),
        )
        health = engine.load_gguf()
        assert health.name == "gguf"
        assert health.available is False

    def test_lstm_unavailable_without_checkpoint(self, tmp_path):
        engine = InferenceEngine(
            model_name="test",
            lstm_path=str(tmp_path / "nonexistent.pt"),
        )
        health = engine.load_lstm()
        assert health.name == "lstm"
        assert health.available is False


# ── Fallback chain ─────────────────────────────────────────────────────────

class TestFallbackChain:
    """Test the fallback chain behavior."""

    def test_deterministic_fallback(self, tmp_path):
        """With no GGUF and no LSTM, deterministic backend is active."""
        engine = InferenceEngine(
            model_name="test",
            gguf_paths=(str(tmp_path / "nonexistent.gguf"),),
            lstm_path=str(tmp_path / "nonexistent.pt"),
        )
        status = engine.startup()
        assert status.backend == "deterministic"

        # Generation should work via deterministic engine
        result = engine.generate("What is a stop-loss?")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_gguf_fallback_when_generation_fails(self, tmp_path, monkeypatch):
        """If GGUF generation fails, should fall through to deterministic."""
        engine = InferenceEngine(
            model_name="test",
            gguf_paths=(str(tmp_path / "nonexistent.gguf"),),
            lstm_path=str(tmp_path / "nonexistent.pt"),
        )

        # Mock a GGUF backend that fails
        fake_llm = MagicMock()
        fake_llm.side_effect = Exception("generation failed")
        engine._gguf_llm = fake_llm
        engine._status = InferenceStatus(
            backend="gguf",
            healthy=True,
            backends=[],
        )

        result = engine.generate("What is a stop-loss?")
        # Should fall through to deterministic and return a result
        assert isinstance(result, str)
        assert len(result) > 0

    def test_lstm_fallback_when_generation_fails(self, tmp_path, monkeypatch):
        """If LSTM generation fails, should fall through to deterministic."""
        engine = InferenceEngine(
            model_name="test",
            gguf_paths=(str(tmp_path / "nonexistent.gguf"),),
            lstm_path=str(tmp_path / "nonexistent.pt"),
        )

        # Mock an LSTM generator that fails
        fake_gen = MagicMock()
        fake_gen.available = True
        fake_gen.generate.side_effect = Exception("generation failed")
        engine._lstm_generator = fake_gen
        engine._status = InferenceStatus(
            backend="lstm",
            healthy=True,
            backends=[],
        )

        result = engine.generate("What is a stop-loss?")
        assert isinstance(result, str)
        assert len(result) > 0


# ── Shutdown and recovery ──────────────────────────────────────────────────

class TestShutdown:
    """Test shutdown and recovery behavior."""

    def test_shutdown_clears_resources(self):
        engine = InferenceEngine(model_name="test")
        engine.startup()
        engine.shutdown()
        assert engine._gguf_llm is None
        assert engine._lstm_generator is None
        assert engine._status.healthy is False

    def test_recovery_after_shutdown(self):
        """Engine should be able to restart after shutdown."""
        engine = InferenceEngine(model_name="test")
        engine.startup()
        engine.shutdown()

        # Restart
        status = engine.startup()
        assert status.healthy is True
        assert status.backend in ("gguf", "lstm", "deterministic")

    def test_generate_after_shutdown(self):
        """Generate should still work via deterministic even after shutdown."""
        engine = InferenceEngine(model_name="test")
        engine.startup()
        engine.shutdown()

        # Engine should re-startup on status access
        result = engine.generate("What is RSI?")
        assert isinstance(result, str)
        assert len(result) > 0


# ── Health reporting ──────────────────────────────────────────────────────

class TestHealthReporting:
    """Test that health reporting is accurate and doesn't misrepresent."""

    def test_does_not_claim_neural_when_deterministic(self, tmp_path):
        """Engine should report 'deterministic' when no neural model is loaded."""
        engine = InferenceEngine(
            model_name="test",
            gguf_paths=(str(tmp_path / "nonexistent.gguf"),),
            lstm_path=str(tmp_path / "nonexistent.pt"),
        )
        status = engine.startup()
        assert status.backend == "deterministic"
        # Should not claim gguf or lstm
        assert status.backend != "gguf"
        assert status.backend != "lstm"

    def test_backend_priority_order(self):
        """GGUF should be preferred over LSTM, LSTM over deterministic."""
        engine = InferenceEngine(model_name="test")
        # Backend order should be: gguf, lstm, deterministic
        assert engine.BACKEND_ORDER == ("gguf", "lstm", "deterministic")

    def test_status_includes_all_backends(self, tmp_path):
        engine = InferenceEngine(
            model_name="test",
            gguf_paths=(str(tmp_path / "nonexistent.gguf"),),
            lstm_path=str(tmp_path / "nonexistent.pt"),
        )
        status = engine.startup()
        names = {b.name for b in status.backends}
        assert "gguf" in names
        assert "lstm" in names
        assert "deterministic" in names
