"""Tests for §15 Langfuse + OTel observability integration."""

from __future__ import annotations

import sys
import os
import json

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from ai.observability.langfuse_integration import (
    LangfuseObservability,
    TraceRecord,
    ObservabilityStatus,
    get_observability,
)


class TestLangfuseObservability:
    """Tests for the Langfuse observability wrapper."""

    def test_singleton_pattern(self):
        """LangfuseObservability should be a singleton."""
        obs1 = LangfuseObservability(enabled=False)
        obs2 = LangfuseObservability(enabled=False)
        assert obs1 is obs2

    def test_get_observability(self):
        """get_observability should return a singleton."""
        obs = get_observability()
        assert isinstance(obs, LangfuseObservability)

    def test_status_structure(self):
        """Status should contain all required fields."""
        obs = LangfuseObservability(enabled=False)
        status = obs.get_status()
        assert isinstance(status, ObservabilityStatus)
        assert hasattr(status, "langfuse_available")
        assert hasattr(status, "langfuse_enabled")
        assert hasattr(status, "langfuse_host")
        assert hasattr(status, "langfuse_configured")
        assert hasattr(status, "otel_available")
        assert hasattr(status, "otel_provider_initialized")

    def test_disabled_status(self):
        """When disabled, status should reflect that."""
        obs = LangfuseObservability(enabled=False)
        status = obs.get_status()
        assert status.langfuse_enabled is False

    def test_trace_capture_disabled(self):
        """When disabled, traces should still be captured locally."""
        obs = LangfuseObservability(enabled=False)
        obs.clear_records()

        with obs.trace("test_generate", model="llama3") as ctx:
            ctx["input"] = "What is RSI?"
            ctx["output"] = "RSI is the Relative Strength Index."
            ctx["tokens_in"] = 10
            ctx["tokens_out"] = 20

        records = obs.get_local_records()
        assert len(records) == 1
        assert records[0].name == "test_generate"
        assert records[0].input == "What is RSI?"
        assert records[0].output == "RSI is the Relative Strength Index."
        assert records[0].model == "llama3"
        assert records[0].tokens_input == 10
        assert records[0].tokens_output == 20

    def test_trace_capture_error(self):
        """Errors during traced operations should be captured."""
        obs = LangfuseObservability(enabled=False)
        obs.clear_records()

        try:
            with obs.trace("failing_op", model="llama3") as ctx:
                ctx["input"] = "test"
                raise ValueError("boom")
        except ValueError:
            pass

        records = obs.get_local_records()
        assert len(records) == 1
        assert records[0].status == "error"
        assert "boom" in records[0].error

    def test_trace_llm_call_direct(self):
        """Direct trace_llm_call should capture without context manager."""
        obs = LangfuseObservability(enabled=False)
        obs.clear_records()

        record = obs.trace_llm_call(
            name="generate",
            prompt="What is a stop-loss?",
            response="A stop-loss locks in your maximum loss.",
            model="llama3",
            tokens_in=5,
            tokens_out=15,
            latency_ms=42.5,
        )

        assert isinstance(record, TraceRecord)
        assert record.name == "generate"
        assert record.input == "What is a stop-loss?"
        assert record.output == "A stop-loss locks in your maximum loss."
        assert record.model == "llama3"
        assert record.latency_ms == 42.5

    def test_export_json(self):
        """Export should return valid JSON."""
        obs = LangfuseObservability(enabled=False)
        obs.clear_records()

        obs.trace_llm_call(
            name="test",
            prompt="Hello",
            response="World",
            model="llama3",
        )

        exported = obs.export_records_json()
        data = json.loads(exported)
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["name"] == "test"

    def test_clear_records(self):
        """Clear should empty the local records."""
        obs = LangfuseObservability(enabled=False)
        obs.trace_llm_call(name="a", prompt="x", response="y")
        assert len(obs.get_local_records()) > 0

        obs.clear_records()
        assert len(obs.get_local_records()) == 0

    def test_trace_metadata(self):
        """Trace should include metadata."""
        obs = LangfuseObservability(enabled=False)
        obs.clear_records()

        with obs.trace("test", model="llama3", metadata={"user_id": "u1"}) as ctx:
            ctx["input"] = "test"
            ctx["output"] = "response"

        records = obs.get_local_records()
        assert records[0].metadata["user_id"] == "u1"

    def test_flush_no_error(self):
        """Flush should not raise even when Langfuse is not active."""
        obs = LangfuseObservability(enabled=False)
        obs.flush()

    def test_is_available_property(self):
        """is_available should be True when at least local records work."""
        obs = LangfuseObservability(enabled=False)
        # Should be True since local records always work
        assert obs.is_available is True

    def test_is_active_property(self):
        """is_active should be False when disabled."""
        obs = LangfuseObservability(enabled=False)
        assert obs.is_active is False

    def test_trace_record_fields(self):
        """TraceRecord should have all required fields."""
        r = TraceRecord(
            name="test",
            trace_id="abc",
            input="hello",
            output="world",
            model="llama3",
            metadata={"k": "v"},
            latency_ms=10.0,
            tokens_input=5,
            tokens_output=10,
        )
        assert r.name == "test"
        assert r.trace_id == "abc"
        assert r.input == "hello"
        assert r.output == "world"
        assert r.model == "llama3"
        assert r.metadata["k"] == "v"
        assert r.latency_ms == 10.0
        assert r.tokens_input == 5
        assert r.tokens_output == 10
        assert r.status == "ok"
