"""Live tick bars must be valid `OHLCVBar`s, or `/api/trading/ohlcv` answers 500.

`OHLCVBar.timestamp` is a float (epoch seconds, as the bundled-history source sends).
`data_layer.tick_bars._bar_to_dict` sent an ISO string, so every live 1m/5m/15m request
that had tick bars failed response validation with HTTP 500 (Greptile TREX P1 on PR 420:
"Live tick bars return HTTP 500 instead of candles"). A bar with no time at all came back
as `timestamp: None`, which fails the same way.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from api import trading
from data_layer.tick_bars import _bar_to_dict

CLOSE_TS = datetime(2026, 12, 6, 7, 1, tzinfo=UTC).timestamp()


def _bar(**kw):
    base = dict(open=2000.0, high=2004.0, low=2000.0, close=2004.0, volume=5.0, bar_close_ts=CLOSE_TS)
    base.update(kw)
    return SimpleNamespace(**base)


def test_a_tick_bar_validates_as_an_ohlcv_bar():
    bar = trading.OHLCVBar(**_bar_to_dict(_bar()))
    assert bar.timestamp == CLOSE_TS
    assert (bar.open, bar.high, bar.low, bar.close, bar.volume) == (2000.0, 2004.0, 2000.0, 2004.0, 5.0)


def test_the_timestamp_is_epoch_seconds_like_the_bundled_history():
    ts = _bar_to_dict(_bar())["timestamp"]
    assert isinstance(ts, int | float) and not isinstance(ts, bool)
    assert ts < 1e11, "milliseconds would put the bar thousands of years in the future"


def test_the_route_helper_never_returns_a_bar_that_would_fail_validation(monkeypatch):
    class Collector:
        def bars(self, symbol, timeframe, limit):
            return [_bar_to_dict(_bar()), _bar_to_dict(_bar(bar_close_ts=None))]

    import data_layer

    monkeypatch.setattr(data_layer, "get_tick_bar_collector", lambda: Collector())
    out = trading._live_tick_bars("XAUUSD", "1m", 10)
    assert len(out) == 1, "a bar with no time must be dropped, not sent as timestamp=None"
    for row in out:
        trading.OHLCVBar(**row)


def test_the_ohlcv_response_model_still_refuses_a_string_timestamp():
    """Pins the contract the fix conforms to, so the model is not loosened instead."""
    with pytest.raises(ValidationError):
        trading.OHLCVBar(timestamp="2026-12-06T07:01:00+00:00", open=1, high=1, low=1, close=1, volume=1)
