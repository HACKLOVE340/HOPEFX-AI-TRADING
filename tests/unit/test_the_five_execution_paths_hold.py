"""The five execution paths the checklist names, measured on the paper broker.

The scope asks for partial close, close-all, timeout, duplicate execution and the
accounting-failure path to be verified. F270 covered accounting failure and F275
covered duplicate execution; this file pins the other three plus the cancellation
semantics a timeout depends on.

Measured on a connected broker, in one process:

    1 open 2.0        -> pos 2.0
    2 partial 0.5     -> closed 0.5, pos 1.5, real P&L reported
    3 add 1.0         -> pos 2.5
    4 close_all       -> ['XAUUSD'], pos flat
    5 unfillable limit-> status open (stays pending, does not silently fill)
    7 partial FULL    -> refused ("must be positive and below the open quantity")
    8 close_position  -> True, pos flat

None of these are new behaviour. They are pinned because a change to the fill path
can break any of them without any single test noticing, and these are the paths an
operator relies on when closing real exposure.

`--id F276`
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


@pytest.fixture()
def broker(monkeypatch):
    """A connected paper broker with a fresh account.

    `initial_balance` is not enough to get a clean book: the broker restores state
    from Redis on connect, so a prior run's position is still there. Flattening
    first is what makes the observations below mean anything.
    """
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    from brokers import paper_trading

    b = paper_trading.PaperTradingBroker(initial_balance=100_000)
    asyncio.run(b.connect())
    asyncio.run(b.close_all_positions())
    yield b, paper_trading
    try:
        asyncio.run(b.close_all_positions())
        asyncio.run(b.disconnect())
    except Exception:  # noqa: BLE001 - teardown must not mask the assertion
        pass


def _qty(b, symbol="XAUUSD"):
    pos = b.positions.get(symbol)
    return None if pos is None else pos.quantity


def _open(b, pt, qty, order_type=None, price=None):
    return b.place_order(
        symbol="XAUUSD",
        side=pt.OrderSide.BUY,
        order_type=order_type or pt.OrderType.MARKET,
        quantity=qty,
        price=price,
        client_order_id=str(uuid.uuid4()),
    )


# ---------------------------------------------------------------------------
# Partial close
# ---------------------------------------------------------------------------


def test_a_partial_close_reduces_the_position_by_what_filled(broker):
    b, pt = broker
    _open(b, pt, 2.0)
    before = _qty(b)

    result = b.partial_close_position("XAUUSD", 0.5)

    assert result["closed_quantity"] == pytest.approx(0.5)
    assert _qty(b) == pytest.approx(before - 0.5)


def test_a_partial_close_reports_a_real_exit_price_and_pnl(broker):
    """The route used to post the MARK and the REQUESTED size. Both were wrong."""
    b, pt = broker
    _open(b, pt, 2.0)

    result = b.partial_close_position("XAUUSD", 0.5)

    assert result["realized_pnl"] is not None
    assert result["exit_price"] is not None and result["exit_price"] > 0, (
        "a partial close that reports no exit price forces the caller to invent one"
    )
    assert result["exit_price"] != pytest.approx(0.0)


def test_a_partial_close_of_the_whole_position_is_refused(broker):
    """`partial_close_position` cannot close the last unit; `close_position` can.

    Allowing a "partial" close of 100% would hide the difference between the two
    operations, and the callers that must use `close_position` (to record a close)
    would silently take the other path.
    """
    b, pt = broker
    _open(b, pt, 1.0)

    with pytest.raises(ValueError, match="below the open quantity"):
        b.partial_close_position("XAUUSD", 1.0)


def test_a_partial_close_of_more_than_the_position_is_refused(broker):
    b, pt = broker
    _open(b, pt, 1.0)

    with pytest.raises(ValueError):
        b.partial_close_position("XAUUSD", 5.0)


def test_a_partial_close_of_a_position_that_does_not_exist_is_refused(broker):
    b, _pt = broker
    with pytest.raises(KeyError):
        b.partial_close_position("NOT-A-SYMBOL", 0.1)


# ---------------------------------------------------------------------------
# Close-all
# ---------------------------------------------------------------------------


def test_close_all_flattens_every_position(broker):
    b, pt = broker
    _open(b, pt, 2.0)
    assert _qty(b) is not None

    closed = asyncio.run(b.close_all_positions())

    assert "XAUUSD" in closed
    assert _qty(b) is None, "close_all_positions left exposure open"


def test_close_all_on_a_flat_book_is_not_an_error(broker):
    """Idempotent: an operator running it twice must not get a failure."""
    b, _pt = broker
    first = asyncio.run(b.close_all_positions())
    second = asyncio.run(b.close_all_positions())
    assert first == [] or isinstance(first, list)
    assert second == []


# ---------------------------------------------------------------------------
# Timeout: an order that never fills, and what cancelling it means
# ---------------------------------------------------------------------------


def test_an_unfillable_limit_order_stays_pending_rather_than_filling(broker):
    """A limit 2,000 below the market must wait. Filling it is the failure."""
    b, pt = broker
    order = _open(b, pt, 1.0, order_type=pt.OrderType.LIMIT, price=1.0)

    assert order.status.value == "open"
    assert _qty(b) is None, "an unfillable limit order opened a position"


def test_cancelling_a_pending_order_marks_it_cancelled(broker):
    b, pt = broker
    order = _open(b, pt, 1.0, order_type=pt.OrderType.LIMIT, price=1.0)

    assert b.cancel_order(order.id) is True
    assert b.orders[order.id].status.value == "cancelled"


def test_cancelling_twice_reports_the_second_as_a_no_op(broker):
    """A timeout handler that retries must be able to tell it changed nothing."""
    b, pt = broker
    order = _open(b, pt, 1.0, order_type=pt.OrderType.LIMIT, price=1.0)

    assert b.cancel_order(order.id) is True
    assert b.cancel_order(order.id) is False


def test_cancelling_an_unknown_order_is_false_not_an_exception(broker):
    b, _pt = broker
    assert b.cancel_order(str(uuid.uuid4())) is False


def test_a_filled_order_cannot_be_cancelled(broker):
    """Cancelling a fill would imply a refund that never happens, and leave the position."""
    b, pt = broker
    filled = _open(b, pt, 1.0)

    assert b.cancel_order(filled.id) is False
    assert b.orders[filled.id].status.value == "filled"
    assert _qty(b) is not None, "the position vanished when a filled order was 'cancelled'"


# ---------------------------------------------------------------------------
# Close
# ---------------------------------------------------------------------------


def test_close_position_closes_the_last_unit(broker):
    """The operation `partial_close_position` cannot do, and must not pretend to."""
    b, pt = broker
    _open(b, pt, 0.75)

    assert b.close_position("XAUUSD") is True
    assert _qty(b) is None
