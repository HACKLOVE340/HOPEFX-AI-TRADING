"""tracing/setup.py was measured at 15.6% before these tests.

Its omission from coverage (`*/setup.py` in `.coveragerc`) hid it from the
per-module gate, so the exporter selection, the probe, the instrumentor
idempotency, and the Redis trace-context round trip had no direct test.

Every test patches module globals with monkeypatch and stubs the process-wide
tracer provider, so nothing leaks into other tests.
"""

from __future__ import annotations

import socket
import sys
import threading

import pytest

from tracing import setup as ts


@pytest.fixture(autouse=True)
def _isolated_tracing_state(monkeypatch):
    monkeypatch.setattr(ts, "_tracer_provider", None)
    monkeypatch.setattr(ts, "_instrumented", set())
    yield


# ── probe ─────────────────────────────────────────────────────────────────────


def test_probe_reports_a_listening_endpoint_as_reachable():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    stop = threading.Event()

    def _accept():
        server.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = server.accept()
                conn.close()
            except OSError:
                pass

    t = threading.Thread(target=_accept, daemon=True)
    t.start()
    try:
        assert ts._probe_otlp_endpoint(f"http://127.0.0.1:{port}", timeout=1.0) is True
    finally:
        stop.set()
        t.join(timeout=2)
        server.close()


def test_probe_reports_a_closed_port_as_unreachable():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens on this port now
    assert ts._probe_otlp_endpoint(f"http://127.0.0.1:{port}", timeout=0.5) is False


def test_probe_defaults_to_the_otlp_grpc_port_when_none_is_given(monkeypatch):
    seen = {}

    def _fake_connect(addr, timeout):
        seen["addr"] = addr
        raise OSError("refused")

    monkeypatch.setattr(socket, "create_connection", _fake_connect)
    assert ts._probe_otlp_endpoint("http://collector") is False
    assert seen["addr"] == ("collector", 4317)


# ── setup_tracing ─────────────────────────────────────────────────────────────


def test_setup_tracing_is_a_no_op_when_disabled(monkeypatch):
    monkeypatch.setattr(ts, "_ENABLED", False)
    assert ts.setup_tracing() is False
    assert ts._tracer_provider is None


def test_setup_tracing_reports_false_when_the_sdk_is_missing(monkeypatch):
    monkeypatch.setattr(ts, "_ENABLED", True)
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk.trace", None)
    assert ts.setup_tracing() is False
    assert ts._tracer_provider is None


def test_setup_tracing_configures_a_provider_and_instruments_once(monkeypatch):
    from opentelemetry import trace

    monkeypatch.setattr(ts, "_ENABLED", True)
    monkeypatch.setattr(ts, "_EXPORTER", "console")
    set_calls = []
    monkeypatch.setattr(trace, "set_tracer_provider", lambda p: set_calls.append(p))

    calls = []
    monkeypatch.setattr(ts, "_instrument_fastapi", lambda app: calls.append(("fastapi", app)))
    monkeypatch.setattr(ts, "_instrument_sqlalchemy", lambda: calls.append(("sqlalchemy",)))
    monkeypatch.setattr(ts, "_instrument_redis", lambda: calls.append(("redis",)))
    monkeypatch.setattr(ts, "_instrument_aiohttp", lambda: calls.append(("aiohttp",)))

    app = object()
    assert ts.setup_tracing(app) is True
    assert ts._tracer_provider is not None
    assert set_calls == [ts._tracer_provider]
    assert ("fastapi", app) in calls
    assert {c[0] for c in calls} == {"fastapi", "sqlalchemy", "redis", "aiohttp"}

    # A second call re-instruments only a NEW app, and only when fastapi is not recorded yet.
    calls.clear()
    monkeypatch.setattr(ts, "_instrumented", set())
    assert ts.setup_tracing(app) is True
    assert calls == [("fastapi", app)]
    assert set_calls == [ts._tracer_provider]  # the provider is set once, not again


# ── exporter selection ────────────────────────────────────────────────────────


def test_console_exporter_is_selected_for_console(monkeypatch):
    from opentelemetry.sdk.trace.export import ConsoleSpanExporter

    monkeypatch.setattr(ts, "_EXPORTER", "console")
    assert isinstance(ts._build_exporter(), ConsoleSpanExporter)


def test_jaeger_without_the_package_falls_back_to_none(monkeypatch):
    monkeypatch.setattr(ts, "_EXPORTER", "jaeger")
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter.jaeger.thrift", None)
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter.jaeger", None)
    monkeypatch.setattr(ts, "_probe_otlp_endpoint", lambda *_a, **_k: False)
    # The jaeger branch logs and continues to the OTLP default, which is unreachable here.
    assert ts._build_exporter() is None


def test_otlp_in_dev_is_skipped_when_no_collector_is_listening(monkeypatch):
    monkeypatch.setattr(ts, "_EXPORTER", "otlp")
    monkeypatch.setattr(ts, "_APP_ENV", "development")
    monkeypatch.setattr(ts, "_probe_otlp_endpoint", lambda *_a, **_k: False)
    assert ts._build_exporter() is None


def test_otlp_in_dev_is_created_when_the_collector_answers(monkeypatch):
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

    monkeypatch.setattr(ts, "_EXPORTER", "otlp")
    monkeypatch.setattr(ts, "_APP_ENV", "development")
    monkeypatch.setattr(ts, "_OTLP_ENDPOINT", "http://localhost:4317")
    monkeypatch.setattr(ts, "_probe_otlp_endpoint", lambda *_a, **_k: True)
    assert isinstance(ts._build_exporter(), OTLPSpanExporter)


def test_otlp_in_production_skips_the_probe_and_always_connects(monkeypatch):
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

    probed = []
    monkeypatch.setattr(ts, "_EXPORTER", "otlp")
    monkeypatch.setattr(ts, "_APP_ENV", "production")
    monkeypatch.setattr(ts, "_probe_otlp_endpoint", lambda *a, **k: probed.append(a) or False)
    assert isinstance(ts._build_exporter(), OTLPSpanExporter)
    assert probed == []  # a missing collector in production is a deployment error, not a skip


# ── instrumentors ─────────────────────────────────────────────────────────────


def test_fastapi_instrumentation_is_idempotent(monkeypatch):
    from opentelemetry.instrumentation import fastapi as fi

    seen = []
    monkeypatch.setattr(fi.FastAPIInstrumentor, "instrument_app", staticmethod(lambda app, **kw: seen.append(kw)))
    ts._instrument_fastapi(object())
    ts._instrument_fastapi(object())  # second call: key already recorded
    assert len(seen) == 1
    assert seen[0]["excluded_urls"] == "/health,/metrics,/favicon.ico"
    assert "fastapi" in ts._instrumented


def test_an_instrumentor_that_raises_is_logged_not_propagated(monkeypatch):
    from opentelemetry.instrumentation import fastapi as fi

    def _boom(app, **kw):
        raise RuntimeError("bad app")

    monkeypatch.setattr(fi.FastAPIInstrumentor, "instrument_app", staticmethod(_boom))
    ts._instrument_fastapi(object())  # must not raise
    assert "fastapi" not in ts._instrumented


def test_a_missing_instrumentation_package_is_skipped_quietly(monkeypatch):
    monkeypatch.setitem(sys.modules, "opentelemetry.instrumentation.redis", None)
    ts._instrument_redis()
    assert "redis" not in ts._instrumented


# ── W3C trace context through Redis ───────────────────────────────────────────


def test_trace_context_round_trips_through_a_carrier(monkeypatch):
    from opentelemetry.sdk.trace import TracerProvider

    monkeypatch.setattr(ts, "_ENABLED", True)
    tracer = TracerProvider().get_tracer("test")
    with tracer.start_as_current_span("publisher") as span:
        carrier = ts.inject_trace_context()
        publisher_trace_id = span.get_span_context().trace_id
    assert "traceparent" in carrier

    ctx = ts.extract_trace_context(carrier)
    assert ctx is not None
    with tracer.start_as_current_span("consumer", context=ctx) as child:
        assert child.get_span_context().trace_id == publisher_trace_id


def test_trace_context_is_empty_and_none_when_disabled(monkeypatch):
    monkeypatch.setattr(ts, "_ENABLED", False)
    assert ts.inject_trace_context() == {}
    assert ts.extract_trace_context({"traceparent": "00-00000000000000000000000000000001-0000000000000001-01"}) is None


def test_extract_survives_a_malformed_carrier(monkeypatch):
    monkeypatch.setattr(ts, "_ENABLED", True)
    # A bad traceparent yields an empty context rather than an exception.
    from opentelemetry import trace

    ctx = ts.extract_trace_context({"traceparent": "not-a-traceparent"})
    # Whatever comes back must carry no valid remote span: a consumer must not
    # be linked to a trace that the publisher never sent.
    assert not trace.get_current_span(ctx).get_span_context().is_valid


# ── get_tracer and the no-op fallback ─────────────────────────────────────────


def test_get_tracer_returns_a_real_tracer_when_otel_is_installed():
    tracer = ts.get_tracer("unit")
    assert not isinstance(tracer, ts._NoOpTracer)
    with tracer.start_as_current_span("ok") as span:
        span.set_attribute("symbol", "XAUUSD")


def test_get_tracer_falls_back_to_the_no_op_tracer_without_otel(monkeypatch):
    monkeypatch.setitem(sys.modules, "opentelemetry", None)
    tracer = ts.get_tracer("unit")
    assert isinstance(tracer, ts._NoOpTracer)


def test_the_no_op_tracer_accepts_every_call_it_is_given():
    tracer = ts._NoOpTracer()
    with tracer.start_as_current_span("x", kind=None) as span:
        span.set_attribute("a", 1)
        span.record_exception(ValueError("x"))
        span.set_status("ok")
    span = tracer.start_span("y")
    span.set_attribute("b", 2)
    assert span.__exit__(None, None, None) is None


# ── the remaining instrumentors and the OTLP HTTP fallback ────────────────────

_INSTRUMENTORS = [
    ("sqlalchemy", "opentelemetry.instrumentation.sqlalchemy", "SQLAlchemyInstrumentor", "_instrument_sqlalchemy"),
    ("redis", "opentelemetry.instrumentation.redis", "RedisInstrumentor", "_instrument_redis"),
    ("aiohttp", "opentelemetry.instrumentation.aiohttp_client", "AioHttpClientInstrumentor", "_instrument_aiohttp"),
]


def _fake_instrumentor(already: bool, record: list, boom: bool = False):
    class _Fake:
        def __init__(self):
            self.is_instrumented_by_opentelemetry = already

        def instrument(self):
            if boom:
                raise RuntimeError("cannot patch")
            record.append("instrumented")

    return _Fake


@pytest.mark.parametrize("key,module,cls_name,fn_name", _INSTRUMENTORS)
def test_each_instrumentor_applies_once_and_records_itself(monkeypatch, key, module, cls_name, fn_name):
    import importlib

    mod = importlib.import_module(module)
    record: list = []
    monkeypatch.setattr(mod, cls_name, _fake_instrumentor(already=False, record=record))
    getattr(ts, fn_name)()
    assert record == ["instrumented"]
    assert key in ts._instrumented


@pytest.mark.parametrize("key,module,cls_name,fn_name", _INSTRUMENTORS)
def test_an_instrumentor_already_applied_elsewhere_is_recorded_not_reapplied(
    monkeypatch, key, module, cls_name, fn_name
):
    import importlib

    mod = importlib.import_module(module)
    record: list = []
    monkeypatch.setattr(mod, cls_name, _fake_instrumentor(already=True, record=record))
    getattr(ts, fn_name)()
    assert record == []  # no second patch
    assert key in ts._instrumented


@pytest.mark.parametrize("key,module,cls_name,fn_name", _INSTRUMENTORS)
def test_an_instrumentor_failure_is_logged_and_not_recorded(monkeypatch, key, module, cls_name, fn_name):
    import importlib

    mod = importlib.import_module(module)
    record: list = []
    monkeypatch.setattr(mod, cls_name, _fake_instrumentor(already=False, record=record, boom=True))
    getattr(ts, fn_name)()  # must not raise
    assert key not in ts._instrumented


@pytest.mark.parametrize("key,module,cls_name,fn_name", _INSTRUMENTORS)
def test_a_skipped_instrumentor_is_the_already_recorded_path(monkeypatch, key, module, cls_name, fn_name):
    import importlib

    mod = importlib.import_module(module)
    record: list = []
    monkeypatch.setattr(mod, cls_name, _fake_instrumentor(already=False, record=record))
    monkeypatch.setattr(ts, "_instrumented", {key})
    getattr(ts, fn_name)()
    assert record == []


def test_otlp_falls_back_to_http_when_the_grpc_exporter_is_missing(monkeypatch):
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter as OTLPHttp

    monkeypatch.setattr(ts, "_EXPORTER", "otlp")
    monkeypatch.setattr(ts, "_APP_ENV", "production")
    monkeypatch.setattr(ts, "_OTLP_ENDPOINT", "http://collector:4317")
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter.otlp.proto.grpc.trace_exporter", None)
    exporter = ts._build_exporter()
    assert isinstance(exporter, OTLPHttp)
    assert exporter._endpoint == "http://collector:4318/v1/traces"


def test_otlp_http_in_dev_is_skipped_when_unreachable(monkeypatch):
    monkeypatch.setattr(ts, "_EXPORTER", "otlp")
    monkeypatch.setattr(ts, "_APP_ENV", "development")
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter.otlp.proto.grpc.trace_exporter", None)
    monkeypatch.setattr(ts, "_probe_otlp_endpoint", lambda *_a, **_k: False)
    assert ts._build_exporter() is None


def test_no_exporter_at_all_returns_none_with_a_warning(monkeypatch):
    monkeypatch.setattr(ts, "_EXPORTER", "otlp")
    monkeypatch.setattr(ts, "_APP_ENV", "production")
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter.otlp.proto.grpc.trace_exporter", None)
    monkeypatch.setitem(sys.modules, "opentelemetry.exporter.otlp.proto.http.trace_exporter", None)
    assert ts._build_exporter() is None
