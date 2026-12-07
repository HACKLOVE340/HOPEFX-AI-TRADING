"""Tests for the unified model-provider gateway."""
import pytest

from ai.gateway.unified import (
    ModelProvenance,
    UnifiedGateway,
    UnifiedResponse,
    get_unified_gateway,
)


class TestModelProvenance:
    def test_provenance_to_dict(self):
        prov = ModelProvenance(
            backend="gguf",
            model_id="llama3",
            version="1.0",
            source="local",
            loaded_at=12345.0,
            eval_status="passed",
        )
        d = prov.to_dict()
        assert d["backend"] == "gguf"
        assert d["model_id"] == "llama3"
        assert d["version"] == "1.0"
        assert d["source"] == "local"
        assert d["eval_status"] == "passed"

    def test_provenance_defaults(self):
        prov = ModelProvenance(backend="deterministic", model_id="llama3")
        d = prov.to_dict()
        assert d["version"] == "unknown"
        assert d["source"] == "unknown"
        assert d["eval_status"] == "unevaluated"
        assert d["loaded_at"] is None


class TestUnifiedGateway:
    def test_get_singleton(self):
        gw = get_unified_gateway()
        assert gw is not None
        assert isinstance(gw, UnifiedGateway)

    def test_get_singleton_returns_same(self):
        gw1 = get_unified_gateway()
        gw2 = get_unified_gateway()
        assert gw1 is gw2

    def test_status_has_priority(self):
        gw = get_unified_gateway()
        status = gw.status()
        assert "priority" in status
        assert isinstance(status["priority"], list)
        assert len(status["priority"]) > 0

    def test_status_has_backends(self):
        gw = get_unified_gateway()
        status = gw.status()
        assert "available_backends" in status
        assert isinstance(status["available_backends"], list)

    def test_status_has_models(self):
        gw = get_unified_gateway()
        status = gw.status()
        assert "models" in status
        assert isinstance(status["models"], list)

    def test_generate_returns_unified_response(self):
        gw = get_unified_gateway()
        resp = gw.generate("What is a stop-loss?")
        assert isinstance(resp, UnifiedResponse)
        assert resp.backend in ("gguf", "lstm", "deterministic", "ollama")
        assert resp.model_id != ""
        assert resp.text != ""
        assert resp.request_id != ""
        assert resp.latency_ms >= 0

    def test_generate_carries_provenance(self):
        gw = get_unified_gateway()
        resp = gw.generate("What is RSI?")
        prov = resp.provenance
        assert prov.backend == resp.backend
        assert prov.model_id == resp.model_id
        assert prov.version != ""

    def test_generate_never_reports_wrong_backend(self):
        """The response backend must match the provenance backend."""
        gw = get_unified_gateway()
        resp = gw.generate("Explain leverage")
        assert resp.backend == resp.provenance.backend

    def test_stream_returns_chunks(self):
        gw = get_unified_gateway()
        chunks = list(gw.stream("What is RSI?"))
        assert len(chunks) > 0
        assert all(isinstance(c, str) for c in chunks)
        # Concatenated text should be non-trivial
        full = "".join(chunks)
        assert len(full) > 20

    def test_stream_chunks_are_incremental(self):
        """Streaming should yield multiple chunks, not one giant blob."""
        gw = get_unified_gateway()
        chunks = list(gw.stream("Tell me about trading"))
        if len(chunks) > 1:
            assert max(len(c) for c in chunks) < 200

    def test_list_models(self):
        gw = get_unified_gateway()
        models = gw.list_models()
        assert len(models) > 0
        assert all(isinstance(m, ModelProvenance) for m in models)

    def test_retire_model(self):
        gw = UnifiedGateway()
        # First register a model via generate
        gw.generate("test prompt")
        # Get a model to retire
        models = gw.list_models()
        if models:
            m = models[0]
            result = gw.retire(m.backend, m.model_id)
            assert result is True
            assert gw.is_retired(m.backend, m.model_id)

    def test_retire_unknown_model(self):
        gw = UnifiedGateway()
        result = gw.retire("nonexistent", "nonexistent")
        assert result is False

    def test_is_retired_false_by_default(self):
        gw = UnifiedGateway()
        assert gw.is_retired("gguf", "nonexistent") is False

    def test_set_eval_status(self):
        gw = UnifiedGateway()
        gw.generate("test prompt")
        models = gw.list_models()
        if models:
            m = models[0]
            result = gw.set_eval_status(m.backend, m.model_id, "passed")
            assert result is True
            # Verify
            refreshed = gw.list_models()
            for mm in refreshed:
                if mm.backend == m.backend and mm.model_id == m.model_id:
                    assert mm.eval_status == "passed"

    def test_unified_response_to_dict(self):
        prov = ModelProvenance(backend="deterministic", model_id="llama3")
        resp = UnifiedResponse(
            text="hello",
            backend="deterministic",
            model_id="llama3",
            version="1.0",
            latency_ms=10.0,
            request_id="abc",
            provenance=prov,
        )
        d = resp.to_dict()
        assert d["text"] == "hello"
        assert d["backend"] == "deterministic"
        assert d["model_id"] == "llama3"
        assert d["request_id"] == "abc"
        assert d["provenance"]["backend"] == "deterministic"

    def test_retired_backend_skipped(self):
        """A retired backend should not be selected for generation."""
        gw = UnifiedGateway()
        resp = gw.generate("test")
        # Retire the backend that just served
        gw.retire(resp.backend, resp.model_id)
        # The next generate should use a different backend or raise
        # (if deterministic was the only available one, it should raise)
        try:
            resp2 = gw.generate("test again")
            assert resp2.backend != resp.backend
        except RuntimeError:
            pass  # No other backend available — acceptable
