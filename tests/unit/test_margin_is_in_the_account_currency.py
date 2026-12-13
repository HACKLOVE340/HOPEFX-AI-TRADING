"""Paper margin must be reported in the account currency (USD), not the quote currency.

Codex P2 on PR #434 (core/contract_spec.py:106). ``margin_required`` returned
|units| x price x rate, which is a QUOTE-currency figure. For USDJPY 100,000
units at 150 that is 300,000 (yen) x 2% = 6,000 reported as USD -- 150x the
real $2,000 -- and ``_margin_snapshot`` fed it into the paper account's
margin_used, so affordable orders could be refused.

Rule now:
* quote USD (XAUUSD, EURUSD, ...): notional = units x price, unchanged;
* base USD (USDJPY, USDCHF, USDCAD): notional = units, exactly, no rate needed;
* crosses (EURGBP, EURJPY, GBPJPY): need a live quote->USD rate. Without one the
  figure is refused (``MarginConversionUnavailable``, a ValueError, so the paper
  broker reports no free margin) -- never a rate of 1.0, never a seeded price.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def test_usd_base_pairs_are_margined_on_the_base_units():
    from core.contract_spec import margin_required

    assert margin_required("USDJPY", 100_000, 150.0) == pytest.approx(2_000.0)
    assert margin_required("USDCHF", -50_000, 0.88) == pytest.approx(1_000.0)
    assert margin_required("USD_CAD", 100_000, 1.37) == pytest.approx(2_000.0)


def test_usd_quoted_instruments_are_unchanged():
    from core.contract_spec import margin_required

    assert margin_required("EURUSD", 100_000, 1.1) == pytest.approx(2_200.0)
    assert margin_required("BTCUSD", 2, 50_000.0) == pytest.approx(2_000.0)


@pytest.mark.parametrize("symbol", ["EURJPY", "GBPJPY", "EURGBP"])
def test_a_cross_without_a_conversion_rate_is_refused_not_assumed(symbol):
    from core.contract_spec import MarginConversionUnavailable, margin_required

    with pytest.raises(MarginConversionUnavailable):
        margin_required(symbol, 100_000, 160.0)
    with pytest.raises(MarginConversionUnavailable):
        margin_required(symbol, 100_000, 160.0, usd_rate=lambda pair: None)
    assert issubclass(MarginConversionUnavailable, ValueError)


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf"), "x"])
def test_an_unusable_conversion_rate_is_refused(bad):
    from core.contract_spec import MarginConversionUnavailable, margin_required

    with pytest.raises(MarginConversionUnavailable):
        margin_required("EURJPY", 100_000, 160.0, usd_rate=lambda pair: bad)


def test_a_cross_converts_with_the_supplied_rate_in_either_direction():
    from core.contract_spec import margin_required

    # EURJPY: notional 100,000 x 160 = 16,000,000 JPY; USDJPY 150 -> $106,666.67; 2% -> $2,133.33
    asked = []

    def jpy(pair):
        asked.append(pair)
        return 150.0 if pair == "USDJPY" else None

    assert margin_required("EURJPY", 100_000, 160.0, usd_rate=jpy) == pytest.approx(16_000_000 / 150 * 0.02)
    assert "USDJPY" in asked
    # EURGBP: notional 100,000 x 0.85 = 85,000 GBP; GBPUSD 1.30 -> $110,500; 2% -> $2,210
    assert margin_required(
        "EURGBP", 100_000, 0.85, usd_rate=lambda p: 1.30 if p == "GBPUSD" else None
    ) == pytest.approx(2_210.0)


def _broker_with(position, live=None):
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero")
    # These tests put positions straight into memory to model a book the spec
    # cannot price. With a reachable Redis (CI has one) every account operation
    # first restores the shared snapshot, which never held them, so they vanish
    # and the test measures an empty book. Margin is under test, not persistence.
    broker._redis_state = None
    broker.positions[position.symbol] = position
    broker._get_positions_sync = lambda: list(broker.positions.values())  # type: ignore[method-assign]
    for sym, px in (live or {}).items():
        broker.update_market_price(sym, px)
    return broker


def test_the_paper_account_reports_usdjpy_margin_in_dollars():
    pos = SimpleNamespace(
        symbol="USDJPY", quantity=100_000.0, current_price=150.0, entry_price=150.0, unrealized_pnl=0.0, side="BUY"
    )
    info = _broker_with(pos)._get_account_info_sync()
    assert info.margin_used == pytest.approx(2_000.0)
    assert info.margin_available == pytest.approx(info.equity - 2_000.0)


def test_a_paper_cross_uses_only_a_live_rate_and_otherwise_leaves_no_free_margin():
    pos = SimpleNamespace(
        symbol="EURJPY", quantity=100_000.0, current_price=160.0, entry_price=160.0, unrealized_pnl=0.0, side="BUY"
    )
    # Only the seeded USDJPY table price exists: not market data, so no rate.
    seeded = _broker_with(pos)
    assert not seeded.has_live_price("USDJPY")
    assert seeded._get_account_info_sync().margin_available == 0.0

    fed = _broker_with(pos, live={"USDJPY": 150.0})
    info = fed._get_account_info_sync()
    assert info.margin_used == pytest.approx(16_000_000 / 150 * 0.02)
