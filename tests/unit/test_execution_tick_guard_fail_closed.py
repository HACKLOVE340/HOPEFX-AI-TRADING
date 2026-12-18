"""A rejected or uncheckable tick must not populate the execution price cache."""

import builtins
import time
from types import SimpleNamespace

import pytest

from execution.engine import ExecutionEngine
import risk.lookahead_guard as guard_module


def _engine_with_cached_tick():
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._last_ticks = {"XAUUSD": object(), "EURUSD": object()}
    return engine


@pytest.mark.parametrize(
    "timestamp_offset,price", [(float("nan"), 2000.0), (0, float("nan")), (0, -1.0), (1000, 2000.0)]
)
def test_invalid_tick_clears_its_cached_price(monkeypatch, timestamp_offset, price):
    tick = {"timestamp": time.time() + timestamp_offset, "price": price}
    monkeypatch.setattr(guard_module, "live_guard", guard_module.LiveTradingGuard(strict=True))
    engine = _engine_with_cached_tick()
    other = engine._last_ticks["EURUSD"]
    engine.update_last_tick("XAUUSD", tick)
    assert "XAUUSD" not in engine._last_ticks
    assert engine._last_ticks["EURUSD"] is other


def test_guard_failure_does_not_admit_tick_or_retain_old_price(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("injected guard failure")

    monkeypatch.setattr(guard_module, "live_guard", SimpleNamespace(validate_tick=broken))
    engine = _engine_with_cached_tick()
    engine.update_last_tick("XAUUSD", {"timestamp": time.time(), "price": 2000.0})
    assert "XAUUSD" not in engine._last_ticks
    assert "EURUSD" in engine._last_ticks


def test_missing_guard_module_does_not_admit_tick_or_retain_old_price(monkeypatch):
    real_import = builtins.__import__

    def missing_guard(name, *args, **kwargs):
        if name == "risk.lookahead_guard":
            raise ImportError("injected missing guard")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing_guard)
    engine = _engine_with_cached_tick()
    engine.update_last_tick("XAUUSD", {"timestamp": time.time(), "price": 2000.0})
    assert "XAUUSD" not in engine._last_ticks
    assert "EURUSD" in engine._last_ticks
