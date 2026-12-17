# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The paper broker reports gross P&L and each fee separately, without moving its cash.

Owner decision (2026-11-23): the books carry GROSS P&L, and each fee is its own
ledger line — the entry fee at open, the exit fee at close, never twice.

The paper broker charged both fees from its cash correctly but reported only
`realized_pnl = gross - entry_fee - exit_fee` and a combined `commission`, so a
caller could not post gross P&L and two fee lines: it could only post the net
figure with no fee line at all, which is what the REST partial-close route did.

The cash arithmetic itself was right, so the first test here pins the account's
end balance and equity for a scripted sequence (open, partial close, full close,
a reversing order, close-all) to the figures measured on the tree BEFORE this
change. Reporting more must not move a single cent of the account.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit

#: 7.0 per unit (oz) traded: 700 per 100-oz XAUUSD lot (D6/D7 contract spec).
_RATE = 700.0


def _broker():
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=_RATE, slippage_model="zero", seed=1)
    broker.connected = True
    return broker


def _script(broker):
    from brokers.base import OrderSide, OrderType

    out = {}
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    broker.update_market_price("XAUUSD", 2010.0)
    out["partial"] = broker.partial_close_position("XAUUSD", 0.5)
    broker.update_market_price("XAUUSD", 2020.0)
    broker.close_position("XAUUSD")
    out["full_close_record"] = broker._closed_trades[-1]
    # A reversing order: long 1, then sell 3 — closes 1 and opens a 2 short.
    broker.update_market_price("XAUUSD", 2030.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    broker.update_market_price("XAUUSD", 2040.0)
    broker.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 3.0)
    out["reversal_record"] = broker._closed_trades[-1]
    broker.update_market_price("EURUSD", 1.1)
    broker.place_order("EURUSD", OrderSide.BUY, OrderType.MARKET, 1000.0)
    broker.update_market_price("XAUUSD", 2030.0)
    broker.update_market_price("EURUSD", 1.2)
    asyncio.run(broker.close_all_positions())
    return out


def test_the_account_ends_exactly_where_it_did_before_this_change():
    """Measured on the pre-change tree (07765cce3): these are the figures to hold."""
    broker = _broker()
    _script(broker)
    assert not broker.positions
    assert broker.balance == pytest.approx(EXPECTED_BALANCE, abs=1e-9)
    assert broker.equity == pytest.approx(EXPECTED_EQUITY, abs=1e-9)
    assert [round(t.realized_pnl, 9) for t in broker._closed_trades] == EXPECTED_NET_PNLS


# Measured on 07765cce3 (before this change) with exactly `_script` above.
# `equity` no longer trails `balance`: that was a separate defect
# (Lane 2 item 10, "paper equity trails balance after a close"), where
# `_update_position` credited a close's gross P&L to `balance` AFTER
# `_deduct_commission` had already reset the `self.equity` ATTRIBUTE to
# `balance` at the point the fee was charged, before the gross was credited.
# Fixed in `_update_position`, which now re-syncs `equity` to `balance` once
# the gross credit lands -- see tests/unit/test_paper_equity_never_trails_balance.py.
# `equity` now equals `balance` exactly at the end of this script, since no
# position is left open.
# Re-pinned 2026-11-29 (D6/D7 contract spec): the XAUUSD legs are unchanged
# (rate 700 per 100-oz lot = 7/oz, as before), but the EURUSD leg is now
# charged per 100,000-unit FX lot: 1,000 units cost 2 x $7 instead of
# 2 x $7,000, so its net is 100 - 14 = 86, not -13,900, and the account ends
# 13,986 higher.
EXPECTED_BALANCE = 100081.0
EXPECTED_EQUITY = 100081.0
EXPECTED_NET_PNLS = [-2.0, 9.0, -4.0, -8.0, 86.0]


def test_redis_restoration_order_key_reconstructs_open_position_order():
    from datetime import datetime, timezone

    from brokers.paper_trading import _open_order_key

    later = {"timestamp": "2026-12-02T12:00:00+00:00"}
    earlier = {"timestamp": "2026-12-01T12:00:00+00:00"}
    restored_in_set_order = [later, earlier]
    restored_in_book_order = sorted(restored_in_set_order, key=_open_order_key)
    assert restored_in_book_order == [earlier, later]
    assert _open_order_key(earlier) == datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


def test_every_close_record_carries_gross_and_both_fees_that_reconcile_to_the_net():
    broker = _broker()
    _script(broker)
    for record in broker._closed_trades:
        assert record.gross_pnl is not None
        assert record.entry_commission is not None and record.exit_commission is not None
        # The net figure the broker always reported is exactly gross minus both fees.
        assert record.gross_pnl - record.entry_commission - record.exit_commission == pytest.approx(
            record.realized_pnl, abs=1e-9
        )
        assert record.entry_commission + record.exit_commission == pytest.approx(record.commission, abs=1e-9)


def test_partial_close_reports_gross_and_each_fee():
    broker = _broker()
    out = _script(broker)["partial"]
    # Open 2 @ 2000 paid 14; closing 0.5 @ 2010: gross 5, entry share 3.5, exit 3.5.
    assert out["gross_pnl"] == pytest.approx(5.0)
    assert out["entry_fee"] == pytest.approx(3.5)
    assert out["exit_fee"] == pytest.approx(3.5)
    # The whole position's entry fee, as it stood before this close: what a close
    # must post if the open never posted it (positions opened before this change).
    assert out["position_entry_fee"] == pytest.approx(14.0)
    assert out["realized_pnl"] == pytest.approx(-2.0), "the net figure is unchanged"


def test_a_full_close_exposes_its_record_and_its_exit_fee():
    from brokers.base import OrderSide, OrderType

    broker = _broker()
    broker.update_market_price("XAUUSD", 2000.0)
    order = broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    assert order.commission == pytest.approx(7.0), "the open's fill must say what fee it paid"
    position_id = broker.positions["XAUUSD"].id
    broker.update_market_price("XAUUSD", 2010.0)
    assert broker.close_position(position_id) is True
    record = broker.get_last_close_record(position_id)
    assert record["gross_pnl"] == pytest.approx(10.0)
    assert record["exit_fee"] == pytest.approx(7.0)
    assert record["entry_fee"] == pytest.approx(7.0)
    assert record["position_entry_fee"] == pytest.approx(7.0)
    assert record["closed_quantity"] == pytest.approx(1.0)
    assert record["exit_price"] == pytest.approx(2010.0)
    assert record["fill_ref"]
    # The executor reads this: it is the EXIT fee only, never entry + exit.
    assert broker.get_last_close_commission(position_id) == pytest.approx(7.0)
    assert broker.get_last_close_record("XAUUSD") == record
    assert broker.get_last_close_record("nope") is None
    assert broker.get_last_close_commission("nope") is None
