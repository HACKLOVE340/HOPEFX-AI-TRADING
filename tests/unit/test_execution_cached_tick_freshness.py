"""Market-order enrichment must not reuse stale or uncheckable cached ticks."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest
import risk.lookahead_guard as guard_module


def _request():
    return ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1, order_type="MARKET")


def _engine(tick):
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._last_ticks = {"XAUUSD": tick}
    return engine


def _tick(timestamp, mid=2000.0):
    return SimpleNamespace(timestamp=timestamp, mid=mid, source="test")


@pytest.mark.parametrize(
    "timestamp,mid",
    [
        (None, 2000.0),
        ("invalid", 2000.0),
        (float("nan"), 2000.0),
        (float("inf"), 2000.0),
        ("now", float("nan")),
        ("now", float("inf")),
        ("now", 0.0),
    ],
)
def test_uncheckable_timestamp_or_price_is_not_used(monkeypatch, timestamp, mid):
    monkeypatch.setattr(guard_module, "live_guard", guard_module.LiveTradingGuard(strict=True))
    if timestamp == "now":
        timestamp = datetime.now(timezone.utc)
    engine = _engine(_tick(timestamp, mid))
    request = _request()
    assert engine._enrich_price_from_tick_feed(request) is request
    assert "XAUUSD" not in engine._last_ticks


def test_tick_that_ages_after_cache_insertion_is_not_used(monkeypatch):
    monkeypatch.setattr(guard_module, "live_guard", guard_module.LiveTradingGuard(strict=True))
    engine = _engine(_tick(datetime.now(timezone.utc) - timedelta(seconds=60)))
    request = _request()
    assert engine._enrich_price_from_tick_feed(request) is request
    assert "XAUUSD" not in engine._last_ticks


def test_non_strict_or_broken_guard_does_not_authorize_enrichment(monkeypatch):
    tick = _tick(datetime.now(timezone.utc))
    for guard in (
        guard_module.LiveTradingGuard(strict=False),
        SimpleNamespace(strict=True, validate_tick=lambda *_a, **_k: 1 / 0),
    ):
        monkeypatch.setattr(guard_module, "live_guard", guard)
        engine = _engine(tick)
        request = _request()
        assert engine._enrich_price_from_tick_feed(request) is request
        assert "XAUUSD" not in engine._last_ticks


def test_fresh_tick_is_enriched(monkeypatch):
    monkeypatch.setattr(guard_module, "live_guard", guard_module.LiveTradingGuard(strict=True))
    tick = _tick(datetime.now(timezone.utc))
    engine = _engine(tick)
    request = _request()
    result = engine._enrich_price_from_tick_feed(request)
    assert result.price == tick.mid
    assert result.metadata["tf_ts"] == tick.timestamp.isoformat()
    assert engine._last_ticks["XAUUSD"] is tick


def test_numeric_epoch_timestamp_is_accepted_and_reported(monkeypatch):
    import time

    monkeypatch.setattr(guard_module, "live_guard", guard_module.LiveTradingGuard(strict=True))
    engine = _engine(_tick(time.time()))
    result = engine._enrich_price_from_tick_feed(_request())
    assert result.price == 2000.0
    assert datetime.fromisoformat(result.metadata["tf_ts"]).tzinfo is not None


def test_newer_replacement_is_not_cleared_when_old_tick_fails(monkeypatch):
    old = _tick(datetime.now(timezone.utc))
    new = _tick(datetime.now(timezone.utc), 2001.0)
    engine = _engine(old)

    def replace_then_fail(*_args, **_kwargs):
        engine._last_ticks["XAUUSD"] = new
        raise ValueError("injected old-tick failure")

    monkeypatch.setattr(guard_module, "live_guard", SimpleNamespace(strict=True, validate_tick=replace_then_fail))
    request = _request()
    assert engine._enrich_price_from_tick_feed(request) is request
    assert engine._last_ticks["XAUUSD"] is new
