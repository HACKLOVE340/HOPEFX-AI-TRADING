"""A live order without a bound ExecutionEngine is refused unless the fallback is opted in.

Owner decision 2026-12-16 (A1 + A2): the canonical path is the bound engine; the
direct-broker fallback is kept, behind HOPEFX_LIVE_DIRECT_FALLBACK, default off.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest


def _engine(executor, broker, mode="live"):
    from hopefx_engine import HopeFXEngine

    e = HopeFXEngine.__new__(HopeFXEngine)
    e._execution_engine = executor
    e._broker = broker
    e.trading_mode = mode
    return e


@pytest.mark.parametrize("value", [None, "false", "0", "off", "", "nonsense"])
def test_unbound_live_order_is_refused_by_default(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("HOPEFX_LIVE_DIRECT_FALLBACK", raising=False)
    else:
        monkeypatch.setenv("HOPEFX_LIVE_DIRECT_FALLBACK", value)
    assert _engine(None, SimpleNamespace())._execution_binding_is_safe() is False


@pytest.mark.parametrize("value", ["true", "1", "yes", "on", "TRUE"])
def test_unbound_live_order_may_fall_back_only_on_opt_in(monkeypatch, value):
    monkeypatch.setenv("HOPEFX_LIVE_DIRECT_FALLBACK", value)
    assert _engine(None, SimpleNamespace())._execution_binding_is_safe() is True


def test_opt_in_never_admits_a_missing_broker(monkeypatch):
    monkeypatch.setenv("HOPEFX_LIVE_DIRECT_FALLBACK", "true")
    assert _engine(None, None)._execution_binding_is_safe() is False


def test_opt_in_never_admits_an_engine_bound_to_another_broker(monkeypatch):
    monkeypatch.setenv("HOPEFX_LIVE_DIRECT_FALLBACK", "true")
    other = SimpleNamespace(_broker=SimpleNamespace())
    assert _engine(other, SimpleNamespace())._execution_binding_is_safe() is False


def test_a_bound_engine_is_the_default_path(monkeypatch):
    monkeypatch.delenv("HOPEFX_LIVE_DIRECT_FALLBACK", raising=False)
    broker = SimpleNamespace()
    assert _engine(SimpleNamespace(_broker=broker), broker)._execution_binding_is_safe() is True


def test_the_opt_in_does_not_open_paper(monkeypatch):
    monkeypatch.setenv("HOPEFX_LIVE_DIRECT_FALLBACK", "true")
    assert _engine(None, SimpleNamespace(), mode="paper")._execution_binding_is_safe() is False
