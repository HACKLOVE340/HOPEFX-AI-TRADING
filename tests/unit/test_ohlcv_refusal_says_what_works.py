"""A 503 that names the timeframes it CAN serve is actionable; one that does not is a wall.

`/ai-chart-dashboard` renders six panels at 1h: XAU/USD, EUR/USD, GBP/USD,
USD/JPY, BTC/USD, ETH/USD. Measured 2026-09-15, five of those six have a working
yfinance ticker and one does not — **XAUUSD, the instrument this platform
actually trades**. Its ticker is deliberately empty because Yahoo delisted the
contract. So on that dashboard the gold panel is the one that failed, and it is
the first in the grid.

(The bundled **exports** — H1 and up, every symbol in the universe, back to 2015 —
now serve those charts, so 1h gold is no longer the failing case. What remains
true is the rule these tests exist for: the refusal must name the timeframes that
DO work, and must never claim one that does not.)

The endpoint already refuses honestly rather than fabricating bars, and its
message names the symbol, the timeframe and the feed to configure. What it does
not say is that **daily and weekly are sitting right there**. An operator who
cannot get 1h gold has no way to learn from the error that 1d works — so they
read "no data" as "this instrument is broken" rather than "this timeframe is".

This asserts the refusal carries what would work. It does not change what is
served, what is refused, or the status code.
"""

from __future__ import annotations


from api.trading import _servable_fallback_timeframes
from tests.unit._local_market_data import requires_local_dukascopy


def test_gold_reports_the_timeframes_its_bundled_history_covers():
    tfs = _servable_fallback_timeframes("XAUUSD")
    assert "1d" in tfs
    assert "1w" in tfs


@requires_local_dukascopy
def test_gold_claims_hourly_because_an_h1_export_exists():
    tfs = _servable_fallback_timeframes("XAUUSD")
    for served in ("1h", "4h", "1d", "1w", "1M"):
        assert served in tfs, f"{served} has an export and was not claimed"


def test_nothing_claims_minutes_that_no_export_contains():
    # The exports hold H1 and up. Listing 1m/5m/15m/30m would send the operator to
    # a timeframe that fails exactly as badly, with a longer walk back.
    for symbol in ("XAUUSD", "EURUSD", "BTCUSD"):
        tfs = _servable_fallback_timeframes(symbol)
        for intraday in ("1m", "5m", "15m", "30m"):
            assert intraday not in tfs, f"{symbol} claimed {intraday}, which no export contains"


@requires_local_dukascopy
def test_every_symbol_with_an_export_claims_the_timeframes_it_has():
    # The exports are the universe's history, not gold's alone.
    for symbol in ("EURUSD", "BTCUSD", "USDJPY"):
        assert "1h" in _servable_fallback_timeframes(symbol)
        assert "1d" in _servable_fallback_timeframes(symbol)


def test_a_symbol_with_no_bundled_history_claims_nothing():
    # No export, no promise: an unknown symbol must not advertise timeframes the
    # next request will fail to serve.
    assert _servable_fallback_timeframes("NOPE") == ()


def test_the_refusal_carries_them():
    """The 503 detail must include the alternatives, not just the failure."""
    from api import trading

    detail = trading._ohlcv_unavailable_detail("XAUUSD", "1h")
    assert detail["error"] == "ohlcv_unavailable"
    assert detail["symbol"] == "XAUUSD"
    assert detail["timeframe"] == "1h"
    # Machine-readable for the chart, and in the sentence for the operator.
    assert "1d" in detail["available_timeframes"]
    assert "1d" in detail["message"]


def test_the_refusal_stays_honest_when_nothing_would_work():
    """No alternatives must read as none — never as an empty promise.

    EURUSD used to be that case; it now has hourly exports like the rest of the
    universe, so the "nothing would work" case is a symbol with no export at all.
    """
    from api import trading

    detail = trading._ohlcv_unavailable_detail("NOPE", "1h")
    assert detail["available_timeframes"] == []
    # It must not end up saying "try one of: " with nothing after it.
    assert "try" not in detail["message"].lower() or "1d" in detail["message"]
    assert detail["message"].strip().endswith((".", ")"))


def test_it_still_names_the_feed_to_configure():
    """The existing guidance is the actionable half for an operator who owns the deploy."""
    from api import trading

    for sym in ("XAUUSD", "EURUSD"):
        msg = trading._ohlcv_unavailable_detail(sym, "1h")["message"]
        assert "OANDA_API_KEY" in msg or "feed" in msg.lower()
