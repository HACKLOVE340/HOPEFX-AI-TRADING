"""Owner policy 2026-11-20: a broker-confirmed fill with no price.

The fill is never abandoned, and it is never given a price nobody executed:
- the position is tracked with an UNKNOWN entry price (``entry_price=None`` and
  ``price_unknown=True``), never the order's reference price or a mark;
- nothing computes P&L from an unknown price (it reads as unmeasured, not zero);
- a reconciliation alert goes out through ``notifications.send_alert``;
- new orders on that symbol are refused, naming the unreconciled fill, until a
  reconcile attaches the broker-confirmed price;
- the reconcile requires an actor and a source, is audited, and posts the fill.

`PRICELESS-CONFIRMED-FILL-POLICY-INCOMPLETE` in docs/audit/CORRECTION_REGISTER.md.
"""

from __future__ import annotations

import logging
import math
from unittest.mock import AsyncMock, MagicMock

import pytest

pytestmark = pytest.mark.unit


def _unknown_position(**kw):
    from execution.position_tracker import Position

    args = {"id": "ord-u1", "symbol": "XAU_USD", "side": "long", "quantity": 1.0}
    args.update(kw)
    return Position.with_unknown_price(**args)


# ── Position ───────────────────────────────────────────────────────────────────


def test_an_unknown_price_cannot_be_given_a_number():
    from execution.position_tracker import Position

    with pytest.raises(ValueError):
        Position(
            id="x",
            symbol="XAU_USD",
            side="long",
            quantity=1.0,
            entry_price=3300.0,
            current_price=3300.0,
            price_unknown=True,
        )
    with pytest.raises(ValueError):
        Position(id="x", symbol="XAU_USD", side="long", quantity=1.0, entry_price=None, current_price=None)


@pytest.mark.parametrize("mark", [0.01, 1.0, 1999.5, 3300.0, 1e6])
def test_no_mark_produces_a_pnl_for_an_unknown_price_position(mark):
    pos = _unknown_position()
    assert pos.entry_price is None and pos.price_unknown is True
    assert pos.unrealized_pnl is None and pos.total_pnl is None
    pos.update_price(mark)
    assert pos.current_price == mark, "the mark is a measurement and is kept"
    assert pos.unrealized_pnl is None, "P&L was computed from an unknown entry price"
    assert pos.total_pnl is None
    assert pos.market_value == pytest.approx(mark)


def test_attaching_the_confirmed_price_makes_pnl_measurable():
    pos = _unknown_position()
    pos.update_price(3310.0)
    pos.attach_confirmed_price(3300.0)
    assert pos.price_unknown is False and pos.entry_price == 3300.0
    assert pos.unrealized_pnl == pytest.approx(10.0)
    for bad in (None, 0.0, -1.0, math.nan, math.inf):
        with pytest.raises(ValueError):
            _unknown_position().attach_confirmed_price(bad)


# ── PositionTracker ───────────────────────────────────────────────────────────


async def _tracker_with(*positions):
    from execution.position_tracker import PositionTracker

    tracker = PositionTracker()
    for p in positions:
        await tracker.add_position(p)
    return tracker


@pytest.mark.asyncio
async def test_portfolio_pnl_is_unmeasured_while_any_price_is_unknown():
    from execution.position_tracker import Position

    known = Position(id="k", symbol="EUR_USD", side="long", quantity=1.0, entry_price=1.1, current_price=1.2)
    known.update_price(1.2)
    tracker = await _tracker_with(known, _unknown_position())
    pnl = tracker.get_total_pnl()
    assert pnl["unrealized"] is None and pnl["total"] is None
    assert pnl["unknown_price_positions"] == ["ord-u1"]
    assert tracker.unreconciled_fills() == {"XAU_USD": ["ord-u1"]}


@pytest.mark.asyncio
async def test_closing_an_unknown_price_position_removes_exposure_but_books_no_pnl():
    tracker = await _tracker_with(_unknown_position())
    closed = await tracker.close_position("ord-u1", exit_price=3320.0, commission=0.0)
    assert closed is not None
    assert closed.realized_pnl is None, "realized P&L was computed from an unknown entry price"
    assert tracker.get_exposure() == {"long": 0, "short": 0, "net": 0}


# ── TradeExecutor ─────────────────────────────────────────────────────────────


def _filled(fill_price, order_id="ord-u1"):
    order = MagicMock()
    order.id = order_id
    order.order_id = order_id
    order.status = MagicMock(value="filled")
    order.average_fill_price = fill_price
    order.filled_quantity = 0.1
    order.commission = 0.0
    return order


def _signal(symbol="XAU_USD"):
    return {"symbol": symbol, "action": "buy", "size": 0.1, "price": 2350.0, "risk_approval_token": "rat-test-fixture"}


def _executor(order, monkeypatch):
    import kill_switch as ks_module
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from database.models import Base
    import finance.unreconciled_fills as durable_fill_store
    from execution.position_tracker import PositionTracker

    store_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(store_engine)
    monkeypatch.setattr(durable_fill_store, "_session_factory", lambda: sessionmaker(bind=store_engine))
    from execution.trade_executor import TradeExecutor
    from risk.manager import RiskManager

    ks_module.kill_switch.reset_for_testing()
    risk = RiskManager()
    risk.update_equity(100_000.0)
    broker = MagicMock()
    broker.account_id = "acc-u"
    broker.place_market_order = AsyncMock(return_value=order)
    alerts: list[tuple[str, str]] = []

    async def _alert(level, message, immediate=False, **kw):
        alerts.append((level, message))
        return True

    import notifications

    monkeypatch.setattr(notifications, "send_alert", _alert)
    return TradeExecutor(broker=broker, risk_manager=risk, position_tracker=PositionTracker()), broker, alerts


@pytest.mark.asyncio
async def test_a_priceless_fill_is_tracked_unknown_alerted_and_blocks_its_symbol(monkeypatch):
    import kill_switch as ks_module

    ex, broker, alerts = _executor(_filled(None), monkeypatch)
    try:
        first = await ex.execute_signal(_signal())
        pos = ex.position_tracker.get_position("ord-u1")
        assert first.success is True, "the broker filled it"
        assert pos is not None, "a confirmed fill was abandoned"
        assert pos.price_unknown is True and pos.entry_price is None
        assert pos.entry_price != 2350.0, "the order's reference price was used as a fill price"
        assert any(level.lower() in {"critical", "error"} and "ord-u1" in msg for level, msg in alerts), alerts

        broker.place_market_order.reset_mock()
        second = await ex.execute_signal(_signal())
        assert second.success is False
        assert "UNRECONCILED" in (second.message or "") and "ord-u1" in (second.message or "")
        broker.place_market_order.assert_not_awaited()
    finally:
        ks_module.kill_switch.reset_for_testing()


@pytest.mark.asyncio
async def test_the_block_is_per_symbol(monkeypatch):
    import kill_switch as ks_module

    ex, broker, _alerts = _executor(_filled(None), monkeypatch)
    try:
        await ex.execute_signal(_signal())
        assert "EUR_USD" not in ex.position_tracker.unreconciled_fills()
        assert "XAU_USD" in ex.position_tracker.unreconciled_fills()
    finally:
        ks_module.kill_switch.reset_for_testing()


@pytest.mark.asyncio
@pytest.mark.parametrize("symbol", ["XAUUSD", "xau_usd", "xau/usd"])
async def test_priceless_fill_blocks_every_canonical_symbol_spelling(symbol, monkeypatch):
    import kill_switch as ks_module

    ex, broker, _alerts = _executor(_filled(None), monkeypatch)
    try:
        first = await ex.execute_signal(_signal("XAU_USD"))
        assert first.success is True
        broker.place_market_order.reset_mock()

        second = await ex.execute_signal(_signal(symbol))
        assert second.success is False
        assert "UNRECONCILED_FILL" in (second.message or "")
        assert "ord-u1" in (second.message or "")
        broker.place_market_order.assert_not_awaited()
    finally:
        ks_module.kill_switch.reset_for_testing()


@pytest.mark.asyncio
async def test_invalid_unreconciled_tracker_response_fails_closed(monkeypatch):
    import kill_switch as ks_module

    ex, broker, _alerts = _executor(_filled(None), monkeypatch)
    ex.position_tracker.unreconciled_fills = lambda: None
    try:
        result = await ex.execute_signal(_signal())
        assert result.success is False
        assert "UNRECONCILED_FILL" in (result.message or "")
        broker.place_market_order.assert_not_awaited()
    finally:
        ks_module.kill_switch.reset_for_testing()


@pytest.mark.asyncio
async def test_durable_fill_rehydrates_after_tracker_restart(monkeypatch):
    import kill_switch as ks_module
    import execution.unreconciled_fills as durable_store
    from execution.position_tracker import PositionTracker

    ex, _broker, _alerts = _executor(_filled(None), monkeypatch)
    try:
        durable_store.record_unreconciled_fill(
            account_id="acc-u",
            order_ref="persisted-fill",
            symbol="XAU_USD",
            side="buy",
            quantity="0.1",
        )
        ex.position_tracker = PositionTracker()
        await ex.restore_unreconciled_fills()
        restored = ex.position_tracker.get_position("persisted-fill")
        assert restored is not None and restored.price_unknown is True
        assert ex.position_tracker.unreconciled_fills() == {"XAU_USD": ["persisted-fill"]}
    finally:
        ks_module.kill_switch.reset_for_testing()


@pytest.mark.asyncio
async def test_reconcile_attaches_the_broker_price_audits_posts_and_clears_the_block(monkeypatch, caplog):
    import kill_switch as ks_module
    from finance import fill_posting

    posted: list[dict] = []

    def _record(**kw):
        posted.append(kw)
        return "posted", None

    monkeypatch.setattr(fill_posting, "record_fill_in_one_transaction", _record)
    ex, _broker, _alerts = _executor(_filled(None), monkeypatch)
    try:
        await ex.execute_signal(_signal())
        posted.clear()
        with pytest.raises(ValueError):
            await ex.reconcile_unknown_fill("ord-u1", confirmed_price=2351.0, actor="", source="statement-1")
        with pytest.raises(ValueError):
            await ex.reconcile_unknown_fill("ord-u1", confirmed_price=math.nan, actor="ops", source="statement-1")
        assert ex.position_tracker.unreconciled_fills() == {"XAU_USD": ["ord-u1"]}

        with caplog.at_level(logging.WARNING):
            result = await ex.reconcile_unknown_fill(
                "ord-u1", confirmed_price=2351.0, actor="ops@example", source="broker statement 2026-11-20 #77"
            )
        pos = ex.position_tracker.get_position("ord-u1")
        assert pos.entry_price == 2351.0 and pos.price_unknown is False
        assert ex.position_tracker.unreconciled_fills() == {}
        assert posted and posted[0]["price"] == 2351.0 and posted[0]["order_ref"] == "ord-u1"
        assert result["accounting_state"] == "posted"
        assert "RECONCILED" in caplog.text and "ops@example" in caplog.text and "#77" in caplog.text
    finally:
        ks_module.kill_switch.reset_for_testing()


# ── Landing onto the 2026-11-26 tip: the close path and the trace ──────────────


@pytest.mark.asyncio
async def test_closing_an_unknown_price_position_books_no_pnl_and_releases_no_margin(monkeypatch, tmp_path):
    """The broker closes it; nothing is computed from, or posted against, the unknown entry.

    The tip's close path added ``current_balance + realized_pnl`` (a TypeError on None,
    raised after the broker had already closed) and posted a margin release at entry
    0.0, which the posting spec turns into a release at the EXIT notional for a
    position whose open was never booked.
    """
    import kill_switch as ks_module
    from execution.trade_executor import AccountingState
    from finance import fill_posting

    monkeypatch.setenv("HOPEFX_STATE_DIR", str(tmp_path))
    posted: list[dict] = []

    def _record(**kw):
        posted.append(kw)
        return "unconfirmed", "test double"

    monkeypatch.setattr(fill_posting, "record_fill_in_one_transaction", _record)
    ex, broker, _alerts = _executor(_filled(None), monkeypatch)
    broker.close_position = AsyncMock(return_value=True)
    broker.get_last_close_fill_price = MagicMock(return_value=2360.0)
    broker.get_last_close_commission = MagicMock(return_value=0.0)
    try:
        await ex.execute_signal(_signal())
        posted.clear()
        balance_before = ex.risk_manager.current_balance

        result = await ex.execute_signal({"symbol": "XAU_USD", "action": "close", "size": 0.1, "position_id": "ord-u1"})

        assert result.success is True, result.message
        assert ex.position_tracker.get_position("ord-u1") is None, "the closed exposure is still tracked"
        assert ex.risk_manager.current_balance == balance_before, "equity moved by a P&L nobody measured"
        assert not [p for p in posted if p.get("entry_type") == "trade_close"], (
            "a close was posted against an entry price that is not known"
        )
        assert result.accounting_state is AccountingState.UNCONFIRMED
        assert "unknown" in (result.accounting_error or "").lower()
        assert any(t.get("order_ref") == "ord-u1" for t in fill_posting.read_unconfirmed_fills()), (
            "the unbookable close left no trace for reconciliation"
        )
    finally:
        ks_module.kill_switch.reset_for_testing()


@pytest.mark.asyncio
async def test_reconcile_resolves_the_unconfirmed_trace_the_priceless_fill_left(monkeypatch, tmp_path):
    """After a successful reconcile the fill drops out of the unconfirmed list."""
    import kill_switch as ks_module
    from finance import fill_posting

    monkeypatch.setenv("HOPEFX_STATE_DIR", str(tmp_path))
    real_record = fill_posting.record_fill_in_one_transaction

    def _record(**kw):
        if kw.get("price") is None:
            return real_record(**kw)  # the real price guard writes the trace
        return "posted", None

    monkeypatch.setattr(fill_posting, "record_fill_in_one_transaction", _record)
    ex, _broker, _alerts = _executor(_filled(None), monkeypatch)
    try:
        await ex.execute_signal(_signal())
        assert any(t.get("order_ref") == "ord-u1" for t in fill_posting.read_unconfirmed_fills())

        await ex.reconcile_unknown_fill("ord-u1", confirmed_price=2351.0, actor="ops", source="statement #78")

        assert not any(t.get("order_ref") == "ord-u1" for t in fill_posting.read_unconfirmed_fills()), (
            "reconciliation would keep chasing a fill the books now hold"
        )
        with pytest.raises(ValueError):
            await ex.reconcile_unknown_fill("ord-u1", confirmed_price=2351.0, actor="ops", source="statement #78")
    finally:
        ks_module.kill_switch.reset_for_testing()
