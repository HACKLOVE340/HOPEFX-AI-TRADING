"""Initialisation, tracing and degradation paths of ``langfuse_integration``.

The Langfuse SDK is not installed in CI, so a fake client class is injected
into the module namespace. Each test resets the process-wide singleton via
``monkeypatch`` (restored afterwards) so no instance leaks between tests.
"""

from __future__ import annotations

import json

import pytest

from ai.observability import langfuse_integration as li
from ai.observability.langfuse_integration import LangfuseObservability, ObservabilityStatus

pytestmark = pytest.mark.unit


class FakeLangfuse:
    instances: list = []
    fail_init = False

    def __init__(self, public_key, secret_key, host):
        if FakeLangfuse.fail_init:
            raise RuntimeError("bad keys")
        self.public_key, self.secret_key, self.host = public_key, secret_key, host
        self.updates: list = []
        self.scores: list = []
        self.flushed = 0
        self.flush_exc = None
        self.update_exc = None
        FakeLangfuse.instances.append(self)

    def get_current_trace_id(self):
        return "trace-123"

    def update_current_trace(self, **kw):
        if self.update_exc:
            raise self.update_exc
        self.updates.append(kw)

    def score_current_trace(self, **kw):
        self.scores.append(kw)

    def flush(self):
        if self.flush_exc:
            raise self.flush_exc
        self.flushed += 1


class FakeSpan:
    def __init__(self, name, kind, attributes):
        self.name, self.kind, self.attributes = name, kind, attributes
        self.ended = False

    def end(self):
        self.ended = True


class FakeTracer:
    def __init__(self, spans):
        self.spans = spans

    def start_span(self, name, kind, attributes):
        span = FakeSpan(name, kind, attributes)
        self.spans.append(span)
        return span


class FakeProvider:
    def __init__(self):
        self.spans: list = []
        self.processors: list = []
        self.tracer_exc = None

    def add_span_processor(self, p):
        self.processors.append(p)

    def get_tracer(self, name):
        if self.tracer_exc:
            raise self.tracer_exc
        return FakeTracer(self.spans)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(LangfuseObservability, "_instance", None)
    monkeypatch.setattr(li, "_obs_instance", None)
    FakeLangfuse.instances = []
    FakeLangfuse.fail_init = False
    for var in ("LANGFUSE_ENABLED", "LANGFUSE_HOST", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def sdk(monkeypatch):
    """Pretend the Langfuse SDK is installed; keep OTel out of the way."""
    monkeypatch.setattr(li, "_LANGFUSE_AVAILABLE", True)
    monkeypatch.setattr(li, "Langfuse", FakeLangfuse, raising=False)
    monkeypatch.setattr(li, "_OTEL_AVAILABLE", False)


class TestEnabledFlag:
    @pytest.mark.parametrize("value", ["true", "1", "YES", "On"])
    def test_truthy_values(self, monkeypatch, value):
        monkeypatch.setenv("LANGFUSE_ENABLED", value)
        assert li._langfuse_enabled() is True

    @pytest.mark.parametrize("value", ["false", "0", "", "maybe"])
    def test_falsy_values(self, monkeypatch, value):
        monkeypatch.setenv("LANGFUSE_ENABLED", value)
        assert li._langfuse_enabled() is False

    def test_status_is_active_needs_both_flags(self):
        base = dict(
            langfuse_host="h",
            langfuse_configured=True,
            otel_available=False,
            otel_provider_initialized=False,
        )
        assert ObservabilityStatus(langfuse_available=True, langfuse_enabled=True, **base).is_active is True
        assert ObservabilityStatus(langfuse_available=True, langfuse_enabled=False, **base).is_active is False
        assert ObservabilityStatus(langfuse_available=False, langfuse_enabled=True, **base).is_active is False


class TestInitialisation:
    def test_enabled_with_keys_builds_client_from_args(self, sdk):
        obs = LangfuseObservability(host="http://lf:3000", public_key="pk", secret_key="sk", enabled=True)
        client = FakeLangfuse.instances[0]
        assert (client.public_key, client.secret_key, client.host) == ("pk", "sk", "http://lf:3000")
        assert obs.is_active is True
        status = obs.get_status()
        assert status.langfuse_configured is True
        assert status.langfuse_host == "http://lf:3000"
        assert status.records_captured == 0

    def test_env_supplies_defaults(self, sdk, monkeypatch):
        monkeypatch.setenv("LANGFUSE_ENABLED", "true")
        monkeypatch.setenv("LANGFUSE_HOST", "http://env:9")
        monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-env")
        monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-env")
        obs = LangfuseObservability()
        assert obs.get_status().langfuse_host == "http://env:9"
        assert FakeLangfuse.instances[0].public_key == "pk-env"

    def test_second_construction_does_not_reinitialise(self, sdk):
        a = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")
        b = LangfuseObservability(enabled=True, public_key="other", secret_key="other")
        assert a is b
        assert len(FakeLangfuse.instances) == 1

    def test_client_init_failure_disables_but_still_traces_locally(self, sdk):
        FakeLangfuse.fail_init = True
        obs = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")
        assert obs._enabled is False
        assert obs.is_active is False
        rec = obs.trace_llm_call("n", "p", "r")
        assert obs.get_local_records() == [rec]

    def test_enabled_without_keys_uses_placeholder_client(self, sdk):
        obs = LangfuseObservability(enabled=True)
        client = FakeLangfuse.instances[0]
        assert (client.public_key, client.secret_key) == ("pk-lf-local", "sk-lf-local")
        assert obs.get_status().langfuse_configured is False

    def test_enabled_without_keys_and_failing_client_leaves_none(self, sdk):
        FakeLangfuse.fail_init = True
        obs = LangfuseObservability(enabled=True)
        assert obs._langfuse is None
        assert obs.is_active is False

    def test_disabled_never_builds_client(self, sdk):
        obs = LangfuseObservability(enabled=False)
        assert FakeLangfuse.instances == []
        assert obs._langfuse is None

    def test_otel_provider_initialised_when_available(self, monkeypatch):
        monkeypatch.setattr(li, "_LANGFUSE_AVAILABLE", False)
        monkeypatch.setattr(li, "_OTEL_AVAILABLE", True)
        provider = FakeProvider()
        installed = []
        monkeypatch.setattr(li, "TracerProvider", lambda: provider, raising=False)
        monkeypatch.setattr(li, "InMemorySpanExporter", lambda: "exporter", raising=False)
        monkeypatch.setattr(li, "SimpleSpanProcessor", lambda exp: ("proc", exp), raising=False)

        class FakeTrace:
            @staticmethod
            def set_tracer_provider(p):
                installed.append(p)

        monkeypatch.setattr(li, "trace", FakeTrace, raising=False)
        obs = LangfuseObservability(enabled=False)
        assert installed == [provider]
        assert provider.processors == [("proc", "exporter")]
        assert obs.get_status().otel_provider_initialized is True

    def test_otel_init_failure_is_swallowed(self, monkeypatch):
        monkeypatch.setattr(li, "_LANGFUSE_AVAILABLE", False)
        monkeypatch.setattr(li, "_OTEL_AVAILABLE", True)

        def boom():
            raise RuntimeError("otel broken")

        monkeypatch.setattr(li, "InMemorySpanExporter", boom, raising=False)
        obs = LangfuseObservability(enabled=False)
        assert obs.get_status().otel_provider_initialized is False


class TestFlush:
    def test_flush_calls_client(self, sdk):
        obs = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")
        obs.flush()
        assert FakeLangfuse.instances[0].flushed == 1

    def test_flush_error_is_swallowed(self, sdk, caplog):
        obs = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")
        FakeLangfuse.instances[0].flush_exc = RuntimeError("net")
        with caplog.at_level("DEBUG"):
            assert obs.flush() is None  # must not raise
        assert any("Langfuse flush error: net" in r.getMessage() for r in caplog.records)
        # the client is kept, so the next flush still reaches it
        FakeLangfuse.instances[0].flush_exc = None
        obs.flush()
        assert FakeLangfuse.instances[0].flushed == 1


class TestCapture:
    def test_active_capture_sends_trace_and_latency_score(self, sdk):
        obs = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")
        rec = obs.trace_llm_call(
            "gen", "prompt", "answer", model="m", tokens_in=3, tokens_out=4, metadata={"u": 1}, latency_ms=12.3456
        )
        client = FakeLangfuse.instances[0]
        assert rec.trace_id == "trace-123"
        assert client.updates[0]["name"] == "gen"
        assert client.updates[0]["metadata"] == {
            "model": "m",
            "latency_ms": 12.35,
            "tokens_in": 3,
            "tokens_out": 4,
            "u": 1,
        }
        assert client.scores == [{"name": "gen_latency", "value": 12.35}]

    def test_send_error_is_swallowed_and_record_kept(self, sdk):
        obs = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")
        FakeLangfuse.instances[0].update_exc = RuntimeError("down")
        rec = obs.trace_llm_call("gen", "p", "r")
        assert obs.get_local_records() == [rec]

    def test_client_without_trace_id_method_gives_empty_id(self, sdk, monkeypatch):
        obs = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")
        monkeypatch.delattr(FakeLangfuse, "get_current_trace_id")
        assert obs.trace_llm_call("g", "p", "r").trace_id == ""

    def test_trace_id_lookup_failure_is_suppressed(self, sdk, monkeypatch):
        obs = LangfuseObservability(enabled=True, public_key="pk", secret_key="sk")

        def boom(self):
            raise RuntimeError("ctx")

        monkeypatch.setattr(FakeLangfuse, "get_current_trace_id", boom)
        assert obs.trace_llm_call("g", "p", "r").trace_id == ""

    def test_export_truncates_long_text_to_500(self):
        obs = LangfuseObservability(enabled=False)
        obs.trace_llm_call("g", "p" * 900, "r" * 900, model="m")
        data = json.loads(obs.export_records_json())
        assert len(data[0]["input"]) == 500
        assert len(data[0]["output"]) == 500


class TestOtelSpans:
    def _obs_with_provider(self, monkeypatch, provider):
        obs = LangfuseObservability(enabled=False)
        obs._otel_provider = provider
        monkeypatch.setattr(li, "_OTEL_AVAILABLE", True)
        monkeypatch.setattr(li, "SpanKind", type("SK", (), {"CLIENT": "client"}), raising=False)
        return obs

    def test_span_emitted_attributes_and_ended(self, monkeypatch):
        provider = FakeProvider()
        obs = self._obs_with_provider(monkeypatch, provider)
        with obs.trace("gen", model="m", metadata={"tenant": 7}) as ctx:
            ctx["output"] = "ok"
        (span,) = provider.spans
        assert span.name == "llm.gen"
        assert span.kind == "client"
        assert span.attributes == {
            "gen_ai.system": "hopefx",
            "gen_ai.request.model": "m",
            "hopefx.tenant": "7",
        }
        assert span.ended is True

    def test_span_still_ended_when_body_raises(self, monkeypatch):
        provider = FakeProvider()
        obs = self._obs_with_provider(monkeypatch, provider)
        with pytest.raises(ValueError, match="boom"):
            with obs.trace("gen"):
                raise ValueError("boom")
        assert provider.spans[0].ended is True
        rec = obs.get_local_records()[0]
        assert rec.status == "error"
        assert rec.error == "boom"

    def test_span_creation_failure_does_not_break_the_call(self, monkeypatch):
        provider = FakeProvider()
        provider.tracer_exc = RuntimeError("no tracer")
        obs = self._obs_with_provider(monkeypatch, provider)
        with obs.trace("gen") as ctx:
            ctx["output"] = "fine"
        assert obs.get_local_records()[0].output == "fine"


class TestAccessor:
    def test_get_observability_returns_cached_instance(self):
        a = li.get_observability()
        b = li.get_observability()
        assert a is b
        assert isinstance(a, LangfuseObservability)
