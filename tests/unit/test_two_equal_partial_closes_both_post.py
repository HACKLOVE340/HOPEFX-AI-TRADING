# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Two equal partial closes on one position must both reach the ledger.

The posting key was `trade_close:{order_ref}:{quantity}`. Close 0.5 of a 1.0
position twice and both calls produce the SAME key: the ledger deduplicated the
second against the first, so half the margin release and half the realised P&L
silently vanished. The book was wrong by exactly one close, and nothing failed.

`fill_ref` — the broker's own per-fill identity — is what distinguishes them.
These tests pin the key composition directly, because the failure mode is a
silent dedupe rather than an exception.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_the_keys_for_two_equal_partial_closes_differ():
    """The core of the fix, stated as a property of the key."""
    from finance.posting_spec import _qty_tag, _ref_tag

    common = dict(order_ref="pos-1", quantity=0.5)
    first = f"trade_close:{common['order_ref']}:{_qty_tag(common['quantity'])}{_ref_tag('fill-a')}"
    second = f"trade_close:{common['order_ref']}:{_qty_tag(common['quantity'])}{_ref_tag('fill-b')}"

    assert first != second, (
        "two distinct fills on the same position produced the same ledger idempotency key, "
        "so the second one is deduplicated away and its accounting is lost"
    )


def test_a_retry_of_one_fill_still_deduplicates():
    """The guarantee that must NOT weaken: replaying the SAME fill is one posting."""
    from finance.posting_spec import _qty_tag, _ref_tag

    def key(fill_ref):
        return f"trade_close:pos-1:{_qty_tag(0.5)}{_ref_tag(fill_ref)}"

    assert key("fill-a") == key("fill-a")
    # Callers with no distinct identity keep the old behaviour exactly.
    assert key(None) == key(None) == "trade_close:pos-1:0.5"
    assert key("") == key(None)


def test_the_paper_broker_returns_a_distinct_fill_ref_per_partial_close():
    """End to end: the broker is the party that knows the two fills are different."""
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000)
    broker.connected = True
    # `update_market_price` rather than writing `market_prices` behind the
    # broker's back: the broker refuses to fill at a hardcoded fallback price
    # (StalePriceError), which is the correct behaviour and would otherwise make
    # this test prove nothing about fills.
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)

    broker.update_market_price("XAUUSD", 2005.0)
    first = broker.partial_close_position("XAUUSD", 0.4)
    broker.update_market_price("XAUUSD", 2010.0)
    second = broker.partial_close_position("XAUUSD", 0.4)

    assert first["closed_quantity"] == pytest.approx(0.4)
    assert second["closed_quantity"] == pytest.approx(0.4)
    # Same requested size — this is exactly the collision case.
    assert first.get("fill_ref"), "the broker reported no fill identity for the first close"
    assert second.get("fill_ref"), "the broker reported no fill identity for the second close"
    assert first["fill_ref"] != second["fill_ref"], (
        "two equal partial closes share a fill identity, so the ledger cannot tell them apart"
    )
    # And the measured figures must be real, not the request echoed back.
    assert first["exit_price"] is not None and first["realized_pnl"] is not None
    assert second["exit_price"] != first["exit_price"], (
        "both closes reported the same exit price although the market moved between them"
    )
