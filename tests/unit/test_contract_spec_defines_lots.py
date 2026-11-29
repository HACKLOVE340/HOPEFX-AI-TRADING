"""D7 + D6: one versioned contract spec defines a lot per instrument (owner decision 2026-11-29).

XAUUSD = 100 oz, FX = 100,000 units of the base currency. Paper commission divided
every fill by 100,000 whatever the instrument, so `commission_per_lot=5` charged
$0.00001 on a 0.2-oz XAUUSD fill (D6).
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_the_spec_is_versioned_and_names_the_owner_lots():
    from core.contract_spec import CONTRACT_SPEC_VERSION, units_per_lot

    assert CONTRACT_SPEC_VERSION
    assert units_per_lot("XAUUSD") == 100
    assert units_per_lot("XAU_USD") == 100
    for fx in ("EURUSD", "GBPUSD", "USDJPY", "EUR_USD"):
        assert units_per_lot(fx) == 100_000


def test_an_unknown_instrument_is_refused_not_guessed():
    from core.contract_spec import UnknownInstrumentError, units_per_lot

    with pytest.raises(UnknownInstrumentError):
        units_per_lot("DOGEUSD")


def test_lots_and_units_convert_both_ways():
    from core.contract_spec import lots_to_units, units_to_lots

    assert units_to_lots("XAUUSD", 50) == 0.5
    assert lots_to_units("XAUUSD", 0.2) == 20
    assert units_to_lots("EURUSD", 250_000) == 2.5


def test_paper_commission_reads_the_spec_for_gold():
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=10_000.0, commission_per_lot=5.0, slippage_model="zero")
    start = broker.balance
    # 20 oz of XAUUSD is 0.2 lots at 100 oz/lot: $1.00 at $5/lot, not $0.001.
    assert broker._deduct_commission(20.0, "XAUUSD") == pytest.approx(1.0)
    assert broker.balance == pytest.approx(start - 1.0)


def test_paper_commission_for_fx_is_per_100k():
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=10_000.0, commission_per_lot=7.0, slippage_model="zero")
    assert broker._deduct_commission(100_000.0, "EURUSD") == pytest.approx(7.0)
