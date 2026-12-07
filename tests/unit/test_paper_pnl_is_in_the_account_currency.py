"""Paper P&L is in the account currency (USD), the same rule as margin.

The paper broker computed P&L as (price difference) x quantity, which is in the
QUOTE currency. It added that straight to a USD balance and a USD equity:

* unrealized: a 100,000-unit USDJPY long marked from 150.00 to 151.00 showed
  +100,000 "USD" of equity, where the real gain is 100,000 JPY = $662.25;
* realized: closing it credited +100,000 to the USD balance.

Rule (``core.contract_spec.pnl_to_usd``), shared with ``margin_required``:
* quote USD (XAUUSD, EURUSD, ...): unchanged;
* base USD (USDJPY, USDCHF, USDCAD): divide by the pair's own price at that
  moment (the mark for unrealized, the exit price for realized), exactly;
* crosses (EURGBP, EURJPY, GBPJPY): a live quote->USD rate from a source-backed
  quote, never the seeded table and never 1.0. Without one the figure is
  refused (``MarginConversionUnavailable``).

What the paper broker does with a cross that has no live rate is the owner's
decision (a close cannot be refused). It is pinned here as not converted, so a
change to it is visible.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_pnl_to_usd_follows_the_margin_rule():
    from core.contract_spec import MarginConversionUnavailable, pnl_to_usd

    assert pnl_to_usd("XAUUSD", 250.0, 2000.0) == pytest.approx(250.0)
    assert pnl_to_usd("USDJPY", 100_000.0, 151.0) == pytest.approx(100_000 / 151)
    assert pnl_to_usd("USD_CHF", -880.0, 0.88) == pytest.approx(-1_000.0)
    assert pnl_to_usd("EURJPY", 160_000.0, 160.0, usd_rate=lambda p: 150.0 if p == "USDJPY" else None) == (
        pytest.approx(160_000 / 150)
    )
    with pytest.raises(MarginConversionUnavailable):
        pnl_to_usd("EURJPY", 160_000.0, 160.0)
    with pytest.raises(MarginConversionUnavailable):
        pnl_to_usd("EURGBP", 10.0, 0.85, usd_rate=lambda p: 0.0)


def _broker():
    from brokers.paper_trading import PaperTradingBroker

    b = PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero")
    b.connected = True
    return b


def _open_long(broker, symbol, qty, price):
    from brokers.base import OrderSide, OrderType

    broker.update_market_price(symbol, price)
    broker.place_order(symbol, OrderSide.BUY, OrderType.MARKET, qty)


def test_a_usdjpy_mark_moves_equity_by_dollars_not_yen():
    broker = _broker()
    _open_long(broker, "USDJPY", 100_000.0, 150.0)
    before = broker._get_account_info_sync()
    broker.update_market_price("USDJPY", 151.0)
    after = broker._get_account_info_sync()
    gain = 100_000 * (151.0 - 150.0) / 151.0  # 100,000 JPY at 151 JPY per USD
    assert after.unrealized_pnl == pytest.approx(gain, rel=1e-9)
    assert after.equity - before.equity == pytest.approx(gain, rel=1e-6)
    assert after.margin_available == pytest.approx(after.equity - after.margin_used)


def test_closing_a_usdjpy_position_credits_dollars_to_the_balance():
    from brokers.base import OrderSide, OrderType

    broker = _broker()
    _open_long(broker, "USDJPY", 100_000.0, 150.0)
    start = broker.balance
    broker.update_market_price("USDJPY", 151.0)
    broker.place_order("USDJPY", OrderSide.SELL, OrderType.MARKET, 100_000.0)
    assert broker.balance - start == pytest.approx(100_000 * 1.0 / 151.0, rel=1e-9, abs=1e-6)


def test_usd_quoted_pnl_is_unchanged():
    broker = _broker()
    _open_long(broker, "XAUUSD", 10.0, 2000.0)
    broker.update_market_price("XAUUSD", 2010.0)
    assert broker._get_account_info_sync().unrealized_pnl == pytest.approx(100.0)


def test_a_cross_converts_with_a_live_rate():
    broker = _broker()
    broker.update_market_price("USDJPY", 150.0)  # live, source-stamped
    _open_long(broker, "EURJPY", 100_000.0, 160.0)
    broker.update_market_price("EURJPY", 161.0)
    assert broker._get_account_info_sync().unrealized_pnl == pytest.approx(100_000 / 150.0, rel=1e-9)


def test_a_cross_without_a_live_rate_is_left_unconverted_and_opens_no_free_margin():
    """Owner decision pending: pinned so a change to it is visible."""
    broker = _broker()
    _open_long(broker, "EURJPY", 100_000.0, 160.0)
    broker._live_usd_rate = lambda pair: None  # no live JPY->USD rate
    broker.update_market_price("EURJPY", 161.0)
    info = broker._get_account_info_sync()
    assert info.unrealized_pnl == pytest.approx(100_000.0)  # still yen
    assert info.margin_available == 0.0
