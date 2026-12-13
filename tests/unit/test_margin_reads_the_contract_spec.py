"""WP-H: two margin authorities, both wrong.

REST (/account, /summary, the limits view) computed margin as a flat 2% of
notional for every instrument and every broker; the paper broker -- the
account those routes describe -- reported margin_used=0 and
margin_available=equity, so its own margin gate measured nothing.
"""

from __future__ import annotations

import asyncio
import inspect
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def test_the_spec_states_the_paper_margin_rate_per_instrument():
    from core.contract_spec import margin_required

    # XAUUSD: OANDA's published 5.00% since 2026-12-07 (§A33.4); EURUSD: the 2% placeholder.
    assert margin_required("XAUUSD", 10, 2000.0) == pytest.approx(1000.0)
    assert margin_required("EURUSD", 100_000, 1.1) == pytest.approx(2200.0)


def test_the_paper_broker_reports_the_margin_its_positions_use():
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 10.0)
    info = broker._get_account_info_sync()
    assert info.margin_used == pytest.approx(1000.0)
    assert info.margin_available == pytest.approx(info.equity - 1000.0)


def test_a_position_the_spec_cannot_price_leaves_no_free_margin():
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, slippage_model="zero")
    # These tests put positions straight into memory to model a book the spec
    # cannot price. With a reachable Redis (CI has one) every account operation
    # first restores the shared snapshot, which never held them, so they vanish
    # and the test measures an empty book. Margin is under test, not persistence.
    broker._redis_state = None
    broker.positions["DOGEUSD"] = SimpleNamespace(
        symbol="DOGEUSD", quantity=1.0, current_price=1.0, entry_price=1.0, unrealized_pnl=0.0, side="BUY"
    )
    broker._get_positions_sync = lambda: list(broker.positions.values())  # type: ignore[method-assign]
    info = broker._get_account_info_sync()
    assert info.margin_available == 0.0


def test_rest_reads_the_broker_margin_and_has_no_flat_rate():
    import api.trading as t

    assert "_MARGIN_RATE = 0.02" not in inspect.getsource(t)


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        (SimpleNamespace(margin_used=400.0, margin_available=9600.0), (400.0, 9600.0)),
        (SimpleNamespace(margin_used=None, margin_available=None), (None, None)),
        (SimpleNamespace(margin_used=float("nan"), margin_available=1.0), (None, None)),
        (None, (None, None)),
    ],
)
def test_broker_margin_is_the_brokers_figure_or_unknown(monkeypatch, info, expected):
    import api.trading as t

    async def fake(user_id, method, *a, **k):
        assert method == "get_account_info"
        return info

    monkeypatch.setattr(t, "_user_broker_call", fake)
    assert asyncio.run(t._broker_margin("u")) == expected
