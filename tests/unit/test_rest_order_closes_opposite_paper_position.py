# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A REST order that reduces or closes an opposite paper position posts a close, not an open.

The defect: ``_record_fill`` posted every filled REST order as ``trade_open``,
whatever the broker actually did with it. The paper broker correctly merges an
opposite-side fill into a close/reduce of the existing position (and measures
its gross P&L and exit fee), but the ledger post never looked at what stood
there before the order was routed, so a position-reducing fill invented a
fresh ``trade_open`` row instead of the close the broker actually performed.

These tests drive the REAL order lifecycle (``_run_order_lifecycle`` via
``place_order``), with only the pre-trade gates, the decision ledger and the
best-effort notification side effects stubbed out. Everything else -- the
broker call, the pre-order position read, the close-record match and the
final ledger write -- runs for real, including the real
``_post_rest_close_to_ledger``; only the one shared writer underneath it,
``finance.fill_posting.record_fill_in_one_transaction``, is spied on, so the
assertions below see exactly what would have been written to the ledger.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import Response

from api.auth import TokenPayload

pytestmark = pytest.mark.unit

USER = "u-lane2-item9"


@pytest.fixture(autouse=True)
def _clear_position_manager_xauusd():
    """The harness lets the real process-wide `position_manager` singleton
    run (it is not stubbed), so each placed order leaves an XAUUSD entry in
    its in-memory `_positions` dict. Clear it before and after each test so
    these tests do not leak state into each other or into unrelated tests
    that happen to run later in the same process."""
    from execution.position_manager import position_manager as _pm

    _pm._positions.pop("XAUUSD", None)
    yield
    _pm._positions.pop("XAUUSD", None)


def _broker():
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)
    broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2.0)
    return broker


async def _async_noop(*_a, **_k):
    return None


@pytest.fixture
def harness(monkeypatch):
    """The real order lifecycle with only the pre-trade gates/notifications stubbed."""
    from api import trading

    broker = _broker()

    async def _resolve(_user_id):
        return SimpleNamespace(broker=broker, isolated=True)

    async def _no_gate(_gates, _gate, _awaitable_call):
        return None

    async def _no_risk_check(*_args, **_kwargs):
        return None

    posted: list[dict] = []

    import finance.fill_posting as fp

    def _spy(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _no_risk_check)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a, **k: True))
    # Spy on the ONE shared writer both the open path and
    # `_post_rest_close_to_ledger` (unstubbed, running for real) end up
    # calling, so these assertions see exactly what reaches the ledger.
    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)
    monkeypatch.setattr(trading, "_broadcast_fill_ws", _async_noop)
    monkeypatch.setattr(trading, "_send_fill_push", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_send_fill_email", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_increment_fill_metrics", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_notify_paper_gate_and_online_learner", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **k: None)

    async def place(side: str, quantity: float):
        order = trading.OrderRequest(symbol="XAUUSD", side=side, quantity=quantity)
        return await trading.place_order(
            order=order,
            response=Response(),
            user=TokenPayload(sub=USER, role="trader"),
            _role=TokenPayload(sub=USER, role="trader"),
            _rl=None,
            idempotency_key=None,
        )

    return SimpleNamespace(place=place, broker=broker, posted=posted)


def _opens(posted):
    return [p for p in posted if p.get("entry_type") == "trade_open"]


def _closes(posted):
    return [p for p in posted if p.get("entry_type") == "trade_close"]


@pytest.mark.asyncio
async def test_a_reducing_opposite_order_posts_a_close_not_an_open(harness):
    """Pre-fix: this posted entry_type='trade_open'. It must post a close."""
    opening_position_id = harness.broker.positions["XAUUSD"].id
    harness.broker.update_market_price("XAUUSD", 2010.0)
    await harness.place("sell", 0.5)

    assert not _opens(harness.posted), "a reducing opposite fill must NOT be posted as a fresh trade_open"
    (close,) = _closes(harness.posted)
    assert close["side"] == "SELL", "the closing fill's side -- opposite the long it reduced"
    # Open 2 @ 2000 (fee 14.0); closing 0.5 @ 2010: gross 5.0, exit fee 3.5.
    assert close["realized_pnl"] == pytest.approx(5.0)
    assert close["commission"] == pytest.approx(3.5), "the EXIT fee only"
    assert close["entry_commission"] == pytest.approx(14.0), "the WHOLE position's fee, not the closed share"
    assert close["pnl_basis"] == "gross"
    assert close["order_ref"] == opening_position_id


@pytest.mark.asyncio
async def test_a_reduce_of_more_than_half_still_posts_a_close(harness):
    """A reduce that leaves less than half the position open: the live broker
    Position object is mutated by the fill, so the pre-order snapshot must not
    be re-read after the fill or this would wrongly look like a same-side add."""
    harness.broker.update_market_price("XAUUSD", 2010.0)
    await harness.place("sell", 1.5)  # 2.0 open, reduce by 1.5 -> 0.5 left

    assert not _opens(harness.posted)
    (close,) = _closes(harness.posted)
    assert close["quantity"] == pytest.approx(1.5)
    assert close["realized_pnl"] == pytest.approx(15.0)


@pytest.mark.asyncio
async def test_an_exact_full_close_posts_a_close(harness):
    harness.broker.update_market_price("XAUUSD", 2010.0)
    await harness.place("sell", 2.0)

    assert not _opens(harness.posted)
    (close,) = _closes(harness.posted)
    assert close["quantity"] == pytest.approx(2.0)
    assert close["realized_pnl"] == pytest.approx(20.0)
    assert not harness.broker.positions


@pytest.mark.asyncio
async def test_a_same_side_add_is_still_posted_as_an_open(harness):
    """Adding to an existing position in the SAME direction is still an open."""
    harness.broker.update_market_price("XAUUSD", 2010.0)
    await harness.place("buy", 0.5)

    (opened,) = _opens(harness.posted)
    assert opened["side"] == "BUY"
    assert not _closes(harness.posted)


@pytest.mark.asyncio
async def test_an_opposite_fill_with_no_matching_close_record_falls_through_to_an_open(harness, monkeypatch):
    """Without broker-measured evidence tying a closed-trade record to THIS
    fill, the route must not guess that it was a close -- it falls through to
    the ordinary `trade_open` posting, unchanged from before this fix."""
    from api import trading

    async def _no_record(*_a, **_k):
        return None

    monkeypatch.setattr(trading, "_closed_trade_record_for_symbol", _no_record)

    harness.broker.update_market_price("XAUUSD", 2010.0)
    await harness.place("sell", 0.5)

    assert not _closes(harness.posted)
    (opened,) = _opens(harness.posted)
    assert opened["side"] == "SELL"


@pytest.mark.asyncio
async def test_the_close_matches_the_order_ref_the_open_was_posted_under(monkeypatch):
    """Both the open and the close are placed through the real REST route
    (`place_order`), starting from a flat broker. The close's `order_ref`
    must equal the open's: the real ledger writer (`record_fill_in_one_transaction`,
    see finance/fill_posting.py) looks an existing open trade row up by
    `Trade.client_order_id == order_ref` (or `trade_id`), so a close posted
    under any other reference finds nothing and is refused 'unconfirmed' --
    the one thing a spy on the writer's inputs alone cannot show."""
    from api import trading

    broker_module = __import__("brokers.paper_trading", fromlist=["PaperTradingBroker"])
    broker = broker_module.PaperTradingBroker(
        initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero"
    )
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)

    async def _resolve(_user_id):
        return SimpleNamespace(broker=broker, isolated=True)

    async def _no_gate(_gates, _gate, _awaitable_call):
        return None

    async def _no_risk_check(*_args, **_kwargs):
        return None

    posted: list[dict] = []
    import finance.fill_posting as fp

    def _spy(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _no_risk_check)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a, **k: True))
    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)
    monkeypatch.setattr(trading, "_broadcast_fill_ws", _async_noop)
    monkeypatch.setattr(trading, "_send_fill_push", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_send_fill_email", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_increment_fill_metrics", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_notify_paper_gate_and_online_learner", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **k: None)
    from execution.position_manager import position_manager as _pm

    _pm._positions.pop("XAUUSD", None)

    async def place(side: str, quantity: float):
        order = trading.OrderRequest(symbol="XAUUSD", side=side, quantity=quantity)
        return await trading.place_order(
            order=order,
            response=Response(),
            user=TokenPayload(sub=USER, role="trader"),
            _role=TokenPayload(sub=USER, role="trader"),
            _rl=None,
            idempotency_key=None,
        )

    await place("buy", 1.0)
    (opened,) = _opens(posted)

    broker.update_market_price("XAUUSD", 2010.0)
    await place("sell", 1.0)
    (closed,) = _closes(posted)

    _pm._positions.pop("XAUUSD", None)

    assert closed["order_ref"] == opened["order_ref"], (
        "the close must reference the SAME order_ref the open posted under, "
        "or finance.fill_posting's own Trade lookup finds no open row to close"
    )
