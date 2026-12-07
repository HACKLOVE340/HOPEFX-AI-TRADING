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

A cross with no live rate (owner decision 2026-12-07, OWNER_DIRECTIVES 110):
* any order on it is REFUSED before a fee, fill or state change
  (``ConversionRateUnavailable``, a ``StalePriceError``), opening or closing;
* an open position whose rate later disappears has UNKNOWN unrealized P&L:
  ``None`` on the position, left out of equity, named in
  ``AccountInfo.pnl_unmeasured_symbols``; free margin is 0;
* a stop or take-profit hit then is not booked; the position stays open and
  the account stays readable, and it closes once the rate is back.
Never the quote-currency amount booked as dollars.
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


def _no_cross_rate(broker):
    broker._live_usd_rate = lambda pair: None  # no source-backed quote->USD rate


def _rate_back(broker):
    del broker._live_usd_rate  # the class method again: USDJPY's live quote


def _book(broker):
    return (
        broker.balance,
        {s: (p.quantity, p.entry_price) for s, p in broker.positions.items()},
        dict(broker.orders),
        len(broker._closed_trades),
    )


def test_opening_a_cross_without_a_live_rate_is_refused_before_any_state_change():
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import StalePriceError

    broker = _broker()
    broker.update_market_price("EURJPY", 160.0)
    _no_cross_rate(broker)
    before = _book(broker)
    with pytest.raises(StalePriceError, match="no live JPYUSD rate"):
        broker.place_order("EURJPY", OrderSide.BUY, OrderType.MARKET, 100_000.0, client_order_id="c1")
    assert _book(broker) == before  # no fee, no fill, no order, no position

    _rate_back(broker)
    broker.update_market_price("USDJPY", 150.0)
    order = broker.place_order("EURJPY", OrderSide.BUY, OrderType.MARKET, 100_000.0, client_order_id="c1")
    assert str(order.status).upper().endswith("FILLED")
    assert broker.positions["EURJPY"].quantity == 100_000.0


def test_a_cross_whose_rate_disappears_has_unknown_pnl_left_out_of_equity():
    broker = _broker()
    broker.update_market_price("USDJPY", 150.0)
    _open_long(broker, "EURJPY", 100_000.0, 160.0)
    _open_long(broker, "XAUUSD", 10.0, 2000.0)
    _no_cross_rate(broker)
    broker.update_market_price("EURJPY", 161.0)
    broker.update_market_price("XAUUSD", 2010.0)

    info = broker._get_account_info_sync()
    by_symbol = {p.symbol: p for p in broker._get_positions_sync()}
    assert by_symbol["EURJPY"].unrealized_pnl is None  # unknown, not 0 and not yen
    assert by_symbol["XAUUSD"].unrealized_pnl == pytest.approx(100.0)
    assert info.unrealized_pnl == pytest.approx(100.0)
    assert info.equity == pytest.approx(broker.balance + 100.0)
    assert info.pnl_unmeasured_symbols == ("EURJPY",)
    assert info.margin_available == 0.0


def test_closing_a_cross_without_a_rate_books_nothing_then_books_dollars():
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import StalePriceError

    broker = _broker()
    broker.update_market_price("USDJPY", 150.0)
    _open_long(broker, "EURJPY", 100_000.0, 160.0)
    broker.update_market_price("EURJPY", 161.0)
    _no_cross_rate(broker)
    before = _book(broker)
    with pytest.raises(StalePriceError, match="no live JPYUSD rate"):
        broker.place_order("EURJPY", OrderSide.SELL, OrderType.MARKET, 100_000.0)
    with pytest.raises(StalePriceError, match="no live JPYUSD rate"):
        broker.close_position("EURJPY")
    assert _book(broker) == before

    _rate_back(broker)
    broker.place_order("EURJPY", OrderSide.SELL, OrderType.MARKET, 100_000.0)
    assert "EURJPY" not in broker.positions
    assert broker._closed_trades[-1].gross_pnl == pytest.approx(100_000 * 1.0 / 150.0, rel=1e-9)


def test_a_stop_hit_on_a_cross_without_a_rate_waits_for_the_rate():
    from brokers.base import OrderSide, OrderType

    broker = _broker()
    broker.update_market_price("USDJPY", 150.0)
    broker.update_market_price("EURJPY", 160.0)
    broker.place_order("EURJPY", OrderSide.BUY, OrderType.MARKET, 100_000.0, stop_loss=159.0)
    _no_cross_rate(broker)
    closed_before = len(broker._closed_trades)
    broker.update_market_price("EURJPY", 158.0)  # stop hit, no rate
    info = broker._get_account_info_sync()  # still readable
    assert "EURJPY" in broker.positions
    assert len(broker._closed_trades) == closed_before
    assert info.pnl_unmeasured_symbols == ("EURJPY",)

    _rate_back(broker)
    broker.update_market_price("USDJPY", 150.0)
    broker.update_market_price("EURJPY", 158.0)
    assert "EURJPY" not in broker.positions
    assert broker._closed_trades[-1].gross_pnl == pytest.approx(-200_000 / 150.0, rel=1e-9)


def test_usd_quoted_and_usd_base_pairs_need_no_cross_rate():
    broker = _broker()
    _no_cross_rate(broker)
    _open_long(broker, "XAUUSD", 10.0, 2000.0)
    _open_long(broker, "USDJPY", 100_000.0, 150.0)
    broker.update_market_price("USDJPY", 151.0)
    info = broker._get_account_info_sync()
    assert info.pnl_unmeasured_symbols == ()
    assert info.unrealized_pnl == pytest.approx(100_000 / 151.0, rel=1e-9)


def test_an_unknown_mark_survives_a_snapshot_restore():
    from contextlib import nullcontext

    from brokers.paper_trading import PaperTradingBroker

    broker = _broker()
    broker.update_market_price("USDJPY", 150.0)
    _open_long(broker, "EURJPY", 100_000.0, 160.0)
    _no_cross_rate(broker)
    broker._get_account_info_sync()
    payload = broker._snapshot_payload()
    assert payload["positions"][0]["unrealized_pnl"] is None

    class Store:
        def account_lock(self):
            return nullcontext()

        def load_balance(self):
            return payload["balance"]

        def load_state_on_boot(self):
            return payload

    restored = PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero")
    restored._redis_state = Store()
    restored._restore_state_from_redis()
    assert restored._account_restore_failed is False
    assert restored.positions["EURJPY"].quantity == 100_000.0


def test_cross_detection_reads_the_spec_row():
    from core.contract_spec import UnknownInstrumentError, usd_conversion_currency

    assert usd_conversion_currency("EUR_JPY") == "JPY"
    assert usd_conversion_currency("EURGBP") == "GBP"
    assert usd_conversion_currency("USDJPY") is None
    assert usd_conversion_currency("XAUUSD") is None
    with pytest.raises(UnknownInstrumentError):
        usd_conversion_currency("ABCDEF")


def _refuse_conversion(*_a, **_k):
    from brokers.paper_trading import ConversionRateUnavailable

    raise ConversionRateUnavailable("no live JPYUSD rate (nor USDJPY); cross-pair paper positions need one")


def test_the_order_route_answers_a_cross_refusal_with_409():
    import asyncio

    from fastapi import HTTPException

    from api import trading

    async def refuse(*a, **k):
        _refuse_conversion()

    import unittest.mock as m

    with m.patch.object(trading, "_user_broker_call", refuse):
        # The REST allow-list has no cross pair today; the mapping is what is tested.
        order = trading.OrderRequest(symbol="USDJPY", side="buy", quantity=1)
        with pytest.raises(HTTPException) as excinfo:
            asyncio.new_event_loop().run_until_complete(trading._route_to_broker(order, "probe-user"))
    assert excinfo.value.status_code == 409
    assert excinfo.value.detail["error"] == "conversion_rate_unavailable"
    assert "no live JPYUSD rate" in excinfo.value.detail["message"]


def test_the_close_route_answers_a_cross_refusal_with_409(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from fastapi import HTTPException

    from api import trading

    async def refuse(*a, **k):
        _refuse_conversion()

    async def isolated(_sub):
        return SimpleNamespace(isolated=True)

    async def no_record(*_a, **_k):
        return None

    monkeypatch.setattr(trading, "_user_broker_call", refuse)
    monkeypatch.setattr(trading, "_resolve_account", isolated)
    monkeypatch.setattr(trading, "_find_open_position", no_record)
    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=object()))
    user = SimpleNamespace(sub="probe-user", role="trader")
    with pytest.raises(HTTPException) as excinfo:
        asyncio.new_event_loop().run_until_complete(trading.close_position("EURJPY", user=user))
    assert excinfo.value.status_code == 409
    assert excinfo.value.detail["error"] == "conversion_rate_unavailable"
    assert excinfo.value.detail["position_id"] == "EURJPY"
