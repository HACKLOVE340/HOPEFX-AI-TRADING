"""Langfuse client lifecycle: configured, misconfigured and failing clients all degrade to local capture.

The real SDK is not installed here, so a fake `Langfuse` class stands in for it.
Each test builds a fresh instance (the class is a singleton).
"""

from __future__ import annotations

import logging

import pytest

import ai.observability.langfuse_integration as lf

pytestmark = pytest.mark.unit


class _FakeLangfuse:
    instances: list = []

    def __init__(self, *, public_key, secret_key, host, fail=False):
        self.public_key, self.secret_key, self.host = public_key, secret_key, host
        self.updates, self.scores = [], []
        _FakeLangfuse.instances.append(self)

    def get_current_trace_id(self):
        return "trace-123"

    def update_current_trace(self, **kw):
        self.updates.append(kw)

    def score_current_trace(self, **kw):
        self.scores.append(kw)

    def flush(self):
        raise ConnectionError("server down")


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(lf.LangfuseObservability, "_instance", None)
    monkeypatch.setattr(lf, "_LANGFUSE_AVAILABLE", True)
    monkeypatch.setattr(lf, "Langfuse", _FakeLangfuse, raising=False)
    _FakeLangfuse.instances = []
    yield
    lf.LangfuseObservability._instance = None


def test_configured_keys_build_an_active_client_that_receives_traces(fresh):
    obs = lf.LangfuseObservability(host="http://lf", public_key="pk", secret_key="sk", enabled=True)
    assert obs.is_active and obs.get_status().langfuse_configured
    rec = obs._capture_trace("chat", "in", "out", "m1", {"k": "v"}, 12.345, 3, 4)
    assert rec.trace_id == "trace-123"
    (client,) = _FakeLangfuse.instances
    assert client.updates[0]["metadata"]["model"] == "m1" and client.updates[0]["metadata"]["k"] == "v"
    assert client.scores[0] == {"name": "chat_latency", "value": 12.35}
    assert obs.get_local_records()[0].name == "chat"


def test_enabled_without_keys_uses_local_placeholder_keys(fresh):
    obs = lf.LangfuseObservability(host="http://lf", public_key="", secret_key="", enabled=True)
    (client,) = _FakeLangfuse.instances
    # The module's fixed local placeholders, not keys.
    placeholder_secret = "sk-lf-local"  # pragma: allowlist secret
    assert client.public_key == "pk-lf-local"
    assert client.secret_key == placeholder_secret
    assert obs.get_status().langfuse_configured is False


def test_a_client_that_cannot_be_built_falls_back_to_local_only(fresh, monkeypatch, caplog):
    def broken(**kw):
        raise ValueError("bad host")

    monkeypatch.setattr(lf, "Langfuse", broken)
    with caplog.at_level(logging.WARNING, logger=lf.__name__):
        obs = lf.LangfuseObservability(host="http://lf", public_key="pk", secret_key="sk", enabled=True)
    assert obs.is_active is False and obs.get_status().langfuse_enabled is False
    assert "local-only mode" in caplog.text
    obs._capture_trace("chat", "in", "out", "m1", {}, 1.0)
    assert len(obs.get_local_records()) == 1


def test_a_flush_or_send_failure_never_raises(fresh, caplog):
    obs = lf.LangfuseObservability(host="http://lf", public_key="pk", secret_key="sk", enabled=True)

    def bad_update(**kw):
        raise ConnectionError("down")

    obs._langfuse.update_current_trace = bad_update
    obs._langfuse.get_current_trace_id = lambda: (_ for _ in ()).throw(RuntimeError("no ctx"))
    with caplog.at_level(logging.DEBUG, logger=lf.__name__):
        obs.flush()
        rec = obs._capture_trace("chat", "in", "out", "m1", {}, 1.0)
    assert rec.trace_id == ""
    assert "Langfuse flush error" in caplog.text and "Langfuse trace send error" in caplog.text
    assert "trace id unavailable" in caplog.text
