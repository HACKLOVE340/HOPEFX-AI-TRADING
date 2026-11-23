"""Dispatch, refusal and status behaviour of ``ai.gateway.unified.UnifiedGateway``.

``test_unified_gateway.py`` runs the gateway against whatever backend the
machine happens to have. These tests inject the backends, so each assertion is
about the gateway's own rules:

* it serves the highest-priority backend that is actually active, and the
  response names the backend and model that REALLY answered;
* a retired model is never served; when nothing can answer it raises instead
  of fabricating text;
* status reports the real engine's backends (``InferenceEngine.status`` and
  ``.active_backend`` are properties, not methods);
* the external seam classifies its request as low-impact audit explicitly and
  fails closed (returns ``None``) when the client is absent or raises.

The inference engine is a real ``InferenceEngine`` with its status preset, so
the property semantics are the production ones. No network, no model.
"""

from __future__ import annotations

from typing import Any

import pytest

from ai.gateway import unified
from ai.assistant.inference import BackendHealth, InferenceEngine, InferenceStatus
from ai.gateway.unified import UnifiedGateway, _gateway_priority

pytestmark = pytest.mark.unit


def _engine(
    active: str = "deterministic",
    *,
    text: str = "a deterministic answer",
    model: str = "llama3",
    backends: list[BackendHealth] | None = None,
) -> InferenceEngine:
    engine = InferenceEngine(model_name=model)
    engine._status = InferenceStatus(
        backend=active,
        healthy=True,
        backends=backends
        if backends is not None
        else [
            BackendHealth(name="gguf", available=False),
            BackendHealth(name="deterministic", available=True, version="1.0"),
        ],
        model_name=model,
        version="9.9.9",
    )
    engine.calls: list[tuple[str, int, float]] = []  # type: ignore[misc]

    def generate(prompt: str, max_tokens: int = 600, temperature: float = 0.8) -> str:
        engine.calls.append((prompt, max_tokens, temperature))
        return text

    engine.generate = generate  # type: ignore[method-assign]
    return engine


class _Resp:
    def __init__(self, text: str, model: str) -> None:
        self.text = text
        self.model = model


class _Client:
    """Stand-in for GatewayClient: records calls, can be told to fail."""

    def __init__(self, providers=("anthropic",), *, fail: bool = False, text: str = "external text") -> None:
        self._providers = frozenset(providers)
        self.fail = fail
        self.text = text
        self.requests: list[Any] = []
        self.operators: list[str] = []

    def available_providers(self):
        return self._providers

    def call_sync(self, request, *, operator):
        self.requests.append(request)
        self.operators.append(operator)
        if self.fail:
            raise RuntimeError("provider down")
        return _Resp(self.text, f"{request.model}-model")

    def stream_sync(self, **kwargs):
        if self.fail:
            raise RuntimeError("stream down")
        yield from ("alpha ", "beta")


def _gateway(monkeypatch, *, priority: str | None = None, engine=None, client=None) -> UnifiedGateway:
    if priority is None:
        monkeypatch.delenv("UNIFIED_GATEWAY_PRIORITY", raising=False)
    else:
        monkeypatch.setenv("UNIFIED_GATEWAY_PRIORITY", priority)
    gw = UnifiedGateway()
    gw._inference_engine = engine
    gw._gateway_client = client
    return gw


@pytest.fixture(autouse=True)
def _no_lazy_backends(monkeypatch):
    """A gateway built without an injected backend must not boot a real one."""

    def boom(*_a, **_k):
        raise RuntimeError("unavailable in this test")

    monkeypatch.setattr("ai.assistant.inference.get_inference_engine", boom)
    monkeypatch.setattr("ai.gateway.client.GatewayClient", boom)


# --------------------------------------------------------------------------
# priority
# --------------------------------------------------------------------------


class TestPriority:
    def test_default_priority_is_local_first(self, monkeypatch):
        monkeypatch.delenv("UNIFIED_GATEWAY_PRIORITY", raising=False)
        assert _gateway_priority()[:3] == ("gguf", "lstm", "deterministic")
        assert "anthropic" in _gateway_priority()

    def test_env_override_is_normalised(self, monkeypatch):
        monkeypatch.setenv("UNIFIED_GATEWAY_PRIORITY", " Deterministic , ,ANTHROPIC ")
        assert _gateway_priority() == ("deterministic", "anthropic")

    def test_blank_override_falls_back_to_default(self, monkeypatch):
        monkeypatch.setenv("UNIFIED_GATEWAY_PRIORITY", "   ")
        assert _gateway_priority() == unified._DEFAULT_PRIORITY


# --------------------------------------------------------------------------
# generate
# --------------------------------------------------------------------------


class TestGenerate:
    def test_serves_the_active_local_backend_and_names_it(self, monkeypatch):
        engine = _engine("deterministic", text="hello trader", model="llama3")
        gw = _gateway(monkeypatch, engine=engine)
        resp = gw.generate("what is RSI?", max_tokens=123, temperature=0.2)
        assert (resp.text, resp.backend, resp.model_id) == ("hello trader", "deterministic", "llama3")
        assert resp.fallback_used is False
        assert resp.provenance.backend == "deterministic" and resp.provenance.source == "local"
        assert resp.latency_ms >= 0 and resp.request_id
        assert engine.calls == [("what is RSI?", 123, 0.2)]
        assert [m.backend for m in gw.list_models()] == ["deterministic"]

    def test_a_backend_that_is_not_the_active_one_is_not_asked(self, monkeypatch):
        engine = _engine("lstm", text="lstm answer")
        gw = _gateway(monkeypatch, engine=engine)
        assert gw.generate("x").backend == "lstm"

    def test_each_call_gets_its_own_request_id(self, monkeypatch):
        gw = _gateway(monkeypatch, engine=_engine())
        assert gw.generate("a").request_id != gw.generate("b").request_id

    def test_response_serialises_with_provenance(self, monkeypatch):
        d = _gateway(monkeypatch, engine=_engine()).generate("a").to_dict()
        assert d["backend"] == "deterministic" and d["provenance"]["model_id"] == "llama3"
        assert set(d) >= {"text", "model_id", "version", "latency_ms", "request_id", "fallback_used"}

    def test_nothing_available_raises_instead_of_fabricating(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="gguf,anthropic")
        with pytest.raises(RuntimeError, match="No available model backend"):
            gw.generate("anything")

    def test_when_every_backend_fails_it_raises_rather_than_returning_text(self, monkeypatch):
        engine = _engine("deterministic")

        def broken(*_a, **_k):
            raise OSError("model file vanished")

        engine.generate = broken  # type: ignore[method-assign]
        gw = _gateway(monkeypatch, priority="deterministic,anthropic", engine=engine, client=_Client(fail=True))
        with pytest.raises(RuntimeError):
            gw.generate("x")

    def test_a_retired_local_model_is_never_served(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="deterministic", engine=_engine())
        first = gw.generate("x")
        assert gw.retire(first.backend, first.model_id) is True
        assert gw.is_retired(first.backend, first.model_id)
        assert gw.list_models()[0].eval_status == "retired"
        with pytest.raises(RuntimeError, match="retired"):
            gw.generate("again")

    def test_retiring_an_unknown_model_changes_nothing(self, monkeypatch):
        gw = _gateway(monkeypatch, engine=_engine())
        assert gw.retire("deterministic", "never-served") is False
        assert gw.is_retired("deterministic", "never-served") is False
        assert gw.set_eval_status("deterministic", "never-served", "passed") is False

    def test_eval_status_updates_the_recorded_provenance(self, monkeypatch):
        gw = _gateway(monkeypatch, engine=_engine())
        r = gw.generate("x")
        assert gw.set_eval_status(r.backend, r.model_id, "failed") is True
        assert gw.status()["models"][0]["eval_status"] == "failed"

    def test_external_providers_are_used_after_local_and_flag_the_fallback(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="deterministic,anthropic", engine=_engine())
        first = gw.generate("x")
        gw.retire(first.backend, first.model_id)

        def fake_external(provider, prompt, max_tokens, temperature):
            return {"text": f"{provider}:{prompt}", "model_id": "claude-test", "version": "api"}

        gw._generate_external = fake_external  # type: ignore[method-assign]
        resp = gw.generate("hi")
        assert (resp.backend, resp.model_id, resp.text) == ("anthropic", "claude-test", "anthropic:hi")
        assert resp.fallback_used is True
        assert resp.provenance.source == "external" and resp.version == "api"

    def test_a_retired_external_model_is_skipped_too(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="anthropic,openai")
        served: list[str] = []

        def fake_external(provider, prompt, max_tokens, temperature):
            served.append(provider)
            return {"text": provider, "model_id": f"{provider}-m", "version": "api"}

        gw._generate_external = fake_external  # type: ignore[method-assign]
        first = gw.generate("x")
        assert first.backend == "anthropic"
        gw.retire("anthropic", "anthropic-m")
        second = gw.generate("x")
        assert second.backend == "openai" and second.fallback_used is True

    def test_ollama_is_served_as_an_external_backend(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="ollama")
        gw._generate_external = lambda *a, **k: {"text": "o", "model_id": "llama3:8b", "version": "api"}  # type: ignore[method-assign]
        r = gw.generate("x")
        assert (r.backend, r.model_id, r.provenance.source) == ("ollama", "llama3:8b", "external")
        gw.retire("ollama", "llama3:8b")
        with pytest.raises(RuntimeError):
            gw.generate("x")

    def test_an_exception_in_a_backend_is_recorded_as_a_fallback_not_raised(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="anthropic,openai")

        def flaky(provider, prompt, max_tokens, temperature):
            if provider == "anthropic":
                raise RuntimeError("500")
            return {"text": "ok", "model_id": "gpt", "version": "api"}

        gw._generate_external = flaky  # type: ignore[method-assign]
        r = gw.generate("x")
        assert (r.backend, r.fallback_used) == ("openai", True)


# --------------------------------------------------------------------------
# stream
# --------------------------------------------------------------------------


class TestStream:
    def test_local_text_is_chunked_and_loses_nothing(self, monkeypatch):
        text = "".join(chr(97 + (i % 26)) for i in range(200))
        gw = _gateway(monkeypatch, priority="deterministic", engine=_engine(text=text))
        chunks = list(gw.stream("x"))
        assert len(chunks) == 3 and all(len(c) <= 80 for c in chunks)
        assert "".join(chunks) == text

    def test_an_inactive_local_backend_is_skipped(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="gguf", engine=_engine("deterministic"))
        with pytest.raises(RuntimeError, match="streaming"):
            list(gw.stream("x"))

    def test_no_engine_means_no_local_stream(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="deterministic")
        with pytest.raises(RuntimeError):
            list(gw.stream("x"))

    def test_a_retired_backend_is_not_streamed(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="deterministic", engine=_engine())
        gw._retired = frozenset({"deterministic:deterministic"})
        with pytest.raises(RuntimeError):
            list(gw.stream("x"))

    def test_local_stream_failure_falls_through_to_the_next_backend(self, monkeypatch):
        engine = _engine("deterministic")

        def broken(*_a, **_k):
            raise OSError("boom")

        engine.generate = broken  # type: ignore[method-assign]
        gw = _gateway(monkeypatch, priority="deterministic,anthropic", engine=engine)
        gw._stream_external = lambda *a, **k: iter(["from ", "anthropic"])  # type: ignore[method-assign]
        assert "".join(gw.stream("x")) == "from anthropic"

    def test_external_chunks_are_passed_through(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="anthropic")
        gw._stream_external = lambda *a, **k: iter(["one ", "two"])  # type: ignore[method-assign]
        assert list(gw.stream("x")) == ["one ", "two"]

    def test_an_external_stream_that_yields_nothing_is_not_a_success(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="anthropic")
        gw._stream_external = lambda *a, **k: iter(())  # type: ignore[method-assign]
        with pytest.raises(RuntimeError):
            list(gw.stream("x"))

    def test_an_external_stream_that_raises_moves_on(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="anthropic,openai")

        def stream(provider, *_a, **_k):
            if provider == "anthropic":
                raise RuntimeError("down")
            return iter(["ok"])

        gw._stream_external = stream  # type: ignore[method-assign]
        assert list(gw.stream("x")) == ["ok"]


# --------------------------------------------------------------------------
# external seam
# --------------------------------------------------------------------------


class TestExternalSeam:
    def test_no_client_means_no_external_answer(self, monkeypatch):
        gw = _gateway(monkeypatch)
        assert gw._generate_external("anthropic", "x", 10, 0.1) is None
        assert list(gw._stream_external("anthropic", "x", 10, 0.1)) == []

    def test_the_request_is_classified_low_impact_and_attributed(self, monkeypatch):
        """The unified gateway returns text and acts on nothing, so it states
        ``require_durable_audit=False`` (the inventory test requires the choice to be
        explicit). ``ModelRequest`` is replaced by a recorder here because the real
        class takes ``role``/``prompt`` and has no ``model``/``max_tokens`` fields;
        see the report on that mismatch."""
        seen: dict[str, Any] = {}

        class Recorder:
            def __init__(self, **kwargs):
                seen.update(kwargs)
                self.model = kwargs["model"]

        monkeypatch.setattr("ai.gateway.client.ModelRequest", Recorder)
        client = _Client()
        gw = _gateway(monkeypatch, client=client)
        out = gw._generate_external("anthropic", "hello", 77, 0.3)
        assert seen["require_durable_audit"] is False
        assert (seen["prompt"], seen["max_tokens"], seen["temperature"]) == ("hello", 77, 0.3)
        assert client.operators == ["unified_gateway"]
        assert out == {"text": "external text", "model_id": "anthropic-model", "version": "api"}

    def test_a_client_failure_is_swallowed_to_none(self, monkeypatch):
        monkeypatch.setattr("ai.gateway.client.ModelRequest", lambda **kw: type("R", (), kw)())
        gw = _gateway(monkeypatch, client=_Client(fail=True))
        assert gw._generate_external("anthropic", "x", 10, 0.1) is None

    def test_external_stream_failure_ends_the_stream_quietly(self, monkeypatch):
        gw = _gateway(monkeypatch, client=_Client(fail=True))
        assert list(gw._stream_external("anthropic", "x", 10, 0.1)) == []

    def test_external_stream_passes_chunks_through(self, monkeypatch):
        gw = _gateway(monkeypatch, client=_Client())
        assert list(gw._stream_external("anthropic", "x", 10, 0.1)) == ["alpha ", "beta"]


# --------------------------------------------------------------------------
# status and warm-up
# --------------------------------------------------------------------------


class TestStatusAndWarmup:
    def test_status_lists_the_engines_available_backends(self, monkeypatch):
        """InferenceEngine.status is a PROPERTY. Calling it (``engine.status()``) raised
        TypeError, which the broad except swallowed, so the gateway reported no local
        backend at all."""
        gw = _gateway(monkeypatch, engine=_engine("deterministic"))
        local = [b for b in gw.status()["available_backends"] if b["source"] == "local"]
        assert local == [
            {
                "backend": "deterministic",
                "model_id": "llama3",
                "version": "1.0",
                "source": "local",
                "available": True,
            }
        ]

    def test_status_lists_reachable_external_providers(self, monkeypatch):
        gw = _gateway(monkeypatch, client=_Client(providers=("anthropic", "openai")))
        ext = sorted(b["backend"] for b in gw.status()["available_backends"] if b["source"] == "external")
        assert ext == ["anthropic", "openai"]

    def test_status_survives_a_broken_engine_and_client(self, monkeypatch):
        class BrokenEngine:
            @property
            def status(self):
                raise RuntimeError("engine down")

        class BrokenClient:
            def available_providers(self):
                raise RuntimeError("client down")

        gw = _gateway(monkeypatch, engine=BrokenEngine(), client=BrokenClient())
        st = gw.status()
        assert st["available_backends"] == []
        assert st["priority"] == list(unified._DEFAULT_PRIORITY) and st["retired"] == []

    def test_status_reports_retired_models(self, monkeypatch):
        gw = _gateway(monkeypatch, priority="deterministic", engine=_engine())
        r = gw.generate("x")
        gw.retire(r.backend, r.model_id)
        assert gw.status()["retired"] == ["deterministic:llama3"]

    def test_warmup_records_provenance_for_the_active_local_backend(self, monkeypatch):
        """``engine.active_backend()`` was called as a method; it is a property, so the
        local provenance was never recorded."""
        gw = _gateway(monkeypatch, priority="gguf,deterministic,ollama,anthropic", engine=_engine("deterministic"))
        monkeypatch.setattr(unified, "_gateway_singleton", gw)
        unified._warmup()
        by_key = {f"{m.backend}:{m.model_id}": m for m in gw.list_models()}
        assert set(by_key) == {"deterministic:llama3", "ollama:ollama", "anthropic:anthropic"}
        assert by_key["deterministic:llama3"].source == "local"
        assert by_key["deterministic:llama3"].version == "9.9.9"
        assert by_key["ollama:ollama"].source == "local"
        assert by_key["anthropic:anthropic"].source == "external"

    def test_singleton_is_built_once_and_warmed(self, monkeypatch):
        monkeypatch.setattr(unified, "_gateway_singleton", None)
        monkeypatch.delenv("UNIFIED_GATEWAY_PRIORITY", raising=False)
        first = unified.get_unified_gateway()
        assert unified.get_unified_gateway() is first
        assert {m.backend for m in first.list_models()} >= {"anthropic", "openai", "google"}
