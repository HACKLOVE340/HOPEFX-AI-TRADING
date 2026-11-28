# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Paper `equity` never trails `balance` after a close.

The defect: `_update_position`'s close/reduce branch credited gross P&L to
`self.balance` AFTER `_deduct_commission` had already reset `self.equity =
self.balance` (at the point the fee was charged, before the gross was
credited). Every close therefore left the `self.equity` ATTRIBUTE short of
`self.balance` by exactly the gross P&L just realised, until another fill
touched it. `get_account_info` / `_snapshot_equity` recompute equity fresh
from balance plus live positions every call and never read this attribute,
so they were unaffected; no caller in this repository was found reading
`broker.equity` directly instead (repo-wide grep), but this fix keeps the
attribute correct for any caller that does, present or future.

Convention preserved, not changed: this broker tracks `equity` as a cached
mirror of `balance` (see `_deduct_commission`, which already sets
`self.equity = self.balance`), not a true mark-to-market including other open
positions' unrealised P&L -- that is a separate, broader design question and
out of scope here. This fix only makes the mirror consistent: `equity` must
equal `balance` once a close/reduce fill has finished crediting gross AND
debiting both fees, in every case, not just the ones that happen to leave no
open position behind.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def _broker():
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero", seed=1)
    broker.connected = True
    return broker


def test_equity_matches_balance_immediately_after_a_full_close():
    from brokers.base import OrderSide, OrderType

    broker = _broker()
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    broker.update_market_price("XAUUSD", 2010.0)
    assert broker.close_position("XAUUSD") is True
    assert not broker.positions, "the position closed; nothing is left unrealised"
    assert broker.equity == pytest.approx(broker.balance), (
        f"equity must equal balance exactly right after a close -- balance={broker.balance} equity={broker.equity}"
    )
    # Pinned absolute figure: open 1 @ 2000 (fee 7), close @ 2010 (fee 7, gross 10).
    assert broker.balance == pytest.approx(99_996.0)
    assert broker.equity == pytest.approx(99_996.0)


def test_equity_matches_balance_immediately_after_a_partial_close():
    from brokers.base import OrderSide, OrderType

    broker = _broker()
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    broker.update_market_price("XAUUSD", 2010.0)
    broker.partial_close_position("XAUUSD", 0.5)
    assert "XAUUSD" in broker.positions, "1.5 units remain open"
    assert broker.equity == pytest.approx(broker.balance), (
        "equity must equal balance exactly right after a partial close too, not "
        f"the stale pre-gross value -- balance={broker.balance} equity={broker.equity}"
    )


def test_equity_matches_balance_immediately_after_a_reversal():
    """A reversing order (sell more than the long holds) closes the long and
    opens a new short in one fill; equity must reflect the close's gross P&L,
    never the stale pre-gross balance."""
    from brokers.base import OrderSide, OrderType

    broker = _broker()
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    broker.update_market_price("XAUUSD", 2010.0)
    broker.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 3.0)
    new_position = broker.positions["XAUUSD"]
    assert new_position.quantity == pytest.approx(2.0)
    assert broker.equity == pytest.approx(broker.balance)


def test_equity_matches_balance_through_close_all():
    """Exercises the same sequence `test_paper_close_reports_gross_and_fees.py`
    pins, confirming equity no longer trails balance at the end of it."""
    import asyncio

    from brokers.base import OrderSide, OrderType

    broker = _broker()
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    broker.update_market_price("XAUUSD", 2010.0)
    broker.partial_close_position("XAUUSD", 0.5)
    broker.update_market_price("XAUUSD", 2020.0)
    broker.close_position("XAUUSD")
    broker.update_market_price("XAUUSD", 2030.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    broker.update_market_price("XAUUSD", 2040.0)
    broker.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 3.0)
    broker.update_market_price("EURUSD", 1.1)
    broker.place_order("EURUSD", OrderSide.BUY, OrderType.MARKET, 1000.0)
    broker.update_market_price("XAUUSD", 2030.0)
    broker.update_market_price("EURUSD", 1.2)
    asyncio.run(broker.close_all_positions())
    assert not broker.positions
    assert broker.equity == pytest.approx(broker.balance), f"balance={broker.balance} equity={broker.equity}"
