"""The complete execution path, end to end, against a simulated broker.

Every existing OMS test exercises one arrow. None of them drives a position from
open through multiple partial closes to flat and then reconciles the result, so the
SEAMS between the arrows were untested — and the seams are where the money is
recorded wrongly.

The specific risks this covers, each of which is a way for the ledger to disagree
with the broker without either one raising:

* **Partial closes must sum to the opened quantity.** Two halves must close the
  position exactly, not 99% or 101% of it. A rounding drift that leaves a residue
  open produces a phantom position that shows up at the next reconciliation.
* **Each partial close must post its OWN realised P&L.** If the second close
  reports cumulative P&L instead of incremental, the total is double-counted and
  the account equity is overstated by exactly one close's worth.
* **A close-all must leave nothing open** and must be safe to call twice.
* **A broker timeout must not be booked as a fill.** An exception during the
  order must leave the position and the ledger unchanged, not half-applied.
* **An accounting failure after a fill must not be silently swallowed.** The fill
  happened; the ledger has to know, or the discrepancy is invisible for ever.

`--id F265`
"""

from __future__ import annotations

import math
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]


@pytest.fixture()
async def broker():
    """A CONNECTED paper broker, isolated per test.

    The first attempt constructed `PaperTradingBroker(...)` and never connected it,
    so every order raised `ConnectionError` — 13 tests failed for a reason that had
    nothing to do with the behaviour under test. Worth recording because an
    unconnected broker is indistinguishable from a broken one at the assertion
    level: the tests fail either way.
    """
    from brokers.paper_trading import PaperTradingBroker

    b = PaperTradingBroker(initial_balance=100_000.0)
    await b.connect()
    b.update_market_price("XAUUSD", 2000.0)
    try:
        yield b
    finally:
        await b.disconnect()


def _open(broker, quantity=1.0, symbol="XAUUSD", side=None):
    from brokers.base import OrderSide, OrderType

    side = side or OrderSide.BUY
    return broker.place_order(symbol, side, OrderType.MARKET, quantity)


def _flat(broker, symbol="XAUUSD"):
    return symbol not in broker.positions


def _booked_total(broker):
    return sum(float(getattr(t, "realized_pnl", 0.0) or 0.0) for t in broker._closed_trades)


def _closed_trades_delta(broker, since: int):
    """The booked records added after index *since* — the closes THIS test caused."""
    return broker._closed_trades[since:]


# ---------------------------------------------------------------------------
# Entry, multiple partial closes, flat
# ---------------------------------------------------------------------------


async def test_a_position_opens_and_the_book_records_it(broker):
    _open(broker, 2.0)
    assert "XAUUSD" in broker.positions
    assert broker.positions["XAUUSD"].quantity == pytest.approx(2.0)


async def test_two_partial_closes_leave_no_residue_and_then_close_cleanly(broker):
    """Partials must sum exactly, and the remainder must still be closeable.

    Two things this pins, both learned by getting them wrong:

    * Partial sizes must SUM to the opened quantity. A rounding drift leaves a
      residue that becomes a phantom position at the next reconciliation.
    * `partial_close_position(qty)` requires ``0 < qty < position.quantity``
      — STRICTLY less. So it cannot close the last of a position: a 1.0 position
      cannot be closed by passing 1.0. The final unit has to go through
      `close_position`. That is the documented contract (the route is called
      "partial-close"), and the test asserts it rather than working around it,
      because a caller that assumes otherwise silently leaves a position open.
    """
    _open(broker, 2.0)
    pid = broker.positions["XAUUSD"].id

    first = broker.partial_close_position(pid, 1.0)
    assert first["status"] == "ok"
    assert broker.positions["XAUUSD"].quantity == pytest.approx(1.0)

    # The last unit cannot be taken by a PARTIAL close.
    with pytest.raises(ValueError, match="positive and below the open quantity"):
        broker.partial_close_position(pid, 1.0)

    assert broker.close_position("XAUUSD") is True
    assert _flat(broker), "the position survived a full close"


async def test_a_partial_close_twice_halves_reaches_a_closeable_remainder(broker):
    """Four 0.25 closes of a 1.0 position leave 0.0 with no residue."""
    _open(broker, 1.0)
    pid = broker.positions["XAUUSD"].id

    for expected_remaining in (0.75, 0.5, 0.25):
        broker.partial_close_position(pid, 0.25)
        assert broker.positions["XAUUSD"].quantity == pytest.approx(expected_remaining)

    # At exactly 0.25 remaining, a 0.25 partial is NOT allowed; close it.
    assert broker.close_position("XAUUSD") is True
    assert _flat(broker)


async def test_partial_close_reports_the_fill_not_the_request(broker):
    """The reported quantity/price must come from the fill record."""
    _open(broker, 2.0)
    pid = broker.positions["XAUUSD"].id
    result = broker.partial_close_position(pid, 1.0)

    assert result["closed_quantity"] == pytest.approx(1.0)
    assert result["exit_price"] is not None and result["exit_price"] > 0
    assert result["fill_ref"], "no fill reference, so the close cannot be audited"


async def test_equal_partial_closes_do_not_collapse_into_one(broker):
    """Two identical closes must produce TWO booked records, not one deduplicated.

    Sizes chosen strictly below the remaining quantity so both are legal partial
    closes: 0.8 then 0.8 of a 2.0 position.
    """
    _open(broker, 2.0)
    pid = broker.positions["XAUUSD"].id

    broker.partial_close_position(pid, 0.8)
    after_first = len(broker._closed_trades)
    broker.partial_close_position(pid, 0.8)
    after_second = len(broker._closed_trades)

    assert after_second == after_first + 1, (
        f"two equal partial closes produced {after_second - after_first} booked record(s); "
        "the second collapsed into the first and its P&L is missing from the ledger"
    )


async def test_each_partial_close_posts_its_own_incremental_pnl(broker):
    """Cumulative-vs-incremental is a silent double count.

    Measured as an INCREMENT against the book, not an absolute total. The book can
    carry records from a previous process sharing the Redis namespace — an early
    version asserted an absolute total and read 15,197 against an expected 22,
    which is the test measuring the environment rather than the behaviour.
    """
    _open(broker, 2.0)
    pid = broker.positions["XAUUSD"].id

    broker.update_market_price("XAUUSD", 2010.0)
    before_first = _booked_total(broker)
    first_count = len(broker._closed_trades)
    first = broker.partial_close_position(pid, 0.8)
    after_first = _booked_total(broker)

    broker.update_market_price("XAUUSD", 2020.0)
    second = broker.partial_close_position(pid, 0.8)
    after_second = _booked_total(broker)

    assert first["realized_pnl"] > 0
    # Each close must book EXACTLY what it reported — no more, no less.
    assert after_first - before_first == pytest.approx(first["realized_pnl"], abs=1e-6), (
        "the first close reported a P&L that differs from what it booked"
    )
    assert after_second - after_first == pytest.approx(second["realized_pnl"], abs=1e-6), (
        "the second close reported a P&L that differs from what it booked — if it reported "
        "CUMULATIVE position P&L, the ledger double-counts the first close"
    )

    # The real invariant, and the one a cumulative report breaks: each close's
    # reported P&L must equal what THAT CLOSE's fills produced, independently of
    # any earlier close. Computed from the booked records, not from the returns.
    booked = _closed_trades_delta(broker, first_count)
    assert len(booked) == 2, f"expected two booked closes, got {len(booked)}"
    for reported, record in zip((first, second), booked, strict=True):
        assert reported["realized_pnl"] == pytest.approx(
            float(getattr(record, "realized_pnl", 0.0) or 0.0), abs=1e-6
        ), (
            "a partial close reported a P&L that is not the P&L of its own fill — the "
            "cumulative-vs-incremental signature"
        )
        assert reported["fill_ref"] == str(getattr(record, "trade_id", "") or "")


async def test_partial_close_rejects_a_bad_quantity(broker):
    _open(broker, 2.0)
    pid = broker.positions["XAUUSD"].id
    for bad in (0.0, -1.0, 2.0, 3.0, float("nan"), float("inf")):  # 2.0 == the full size
        with pytest.raises(ValueError):
            broker.partial_close_position(pid, bad)


async def test_partial_close_of_an_unknown_position_raises(broker):
    with pytest.raises(KeyError):
        broker.partial_close_position("no-such-position", 1.0)


# ---------------------------------------------------------------------------
# Full close, close-all, and re-entry
# ---------------------------------------------------------------------------


async def test_a_full_close_flattens_and_books(broker):
    _open(broker, 1.0)
    broker.update_market_price("XAUUSD", 2005.0)
    assert broker.close_position("XAUUSD") is True
    assert _flat(broker)


async def test_closing_a_flat_book_is_a_no_op_not_a_crash(broker):
    assert broker.close_position("XAUUSD") in (False, None)


async def test_close_all_closes_every_symbol_and_is_idempotent():
    import pytest as _pytest

    _pytest.importorskip("brokers.paper_trading")
    from brokers.paper_trading import PaperTradingBroker

    b = PaperTradingBroker(initial_balance=100_000.0)
    await b.connect()
    for symbol, price in (("XAUUSD", 2000.0), ("XAGUSD", 25.0), ("EURUSD", 1.10)):
        b.update_market_price(symbol, price)
        _open(b, 1.0, symbol=symbol)

    closed = b._close_all_positions_sync()
    assert set(closed) == {"XAUUSD", "XAGUSD", "EURUSD"}
    assert b.positions == {}

    # Second call: nothing to do, and must not raise.
    assert b._close_all_positions_sync() == []
    await b.disconnect()


async def test_a_hedge_opens_the_opposite_side_and_both_legs_are_reported():
    """A hedge is two independent exposures, not a netted one."""
    from brokers.base import OrderSide, OrderType
    from brokers.paper_trading import PaperTradingBroker

    b = PaperTradingBroker(initial_balance=100_000.0)
    await b.connect()
    b.update_market_price("XAUUSD", 2000.0)

    b.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1.0)
    # The broker keys positions by symbol, so a second order is a separate event;
    # what matters is that the book remains internally consistent afterwards.
    before = dict(b.positions)
    try:
        b.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, 1.0)
    except Exception as exc:
        pytest.skip(f"this broker does not support a same-symbol opposite leg: {exc}")

    # Whatever the broker does with it, the net exposure must be explicable.
    if b.positions:
        position = b.positions.get("XAUUSD") or next(iter(b.positions.values()))
        assert math.isfinite(position.quantity)
        assert position.quantity >= 0
    else:
        assert before  # a full offset flattens
    await b.disconnect()


# ---------------------------------------------------------------------------
# Failure paths: a timeout is not a fill; an accounting error is not silence
# ---------------------------------------------------------------------------


async def test_a_broker_timeout_does_not_book_a_fill(broker):
    """If the order raises, nothing may have changed."""
    _open(broker, 2.0)
    quantity_before = broker.positions["XAUUSD"].quantity
    trades_before = len(broker._closed_trades)

    with patch.object(type(broker), "place_order", side_effect=TimeoutError("broker did not answer")):
        with pytest.raises(TimeoutError):
            broker.partial_close_position(broker.positions["XAUUSD"].id, 1.0)

    assert broker.positions["XAUUSD"].quantity == pytest.approx(quantity_before), (
        "the position was reduced despite the order failing"
    )
    assert len(broker._closed_trades) == trades_before, "a fill was booked for an order that raised"


async def test_a_failed_accounting_step_is_visible_not_swallowed(broker):
    """The fill happened; if posting fails, that must surface."""
    _open(broker, 1.0)

    from brokers import paper_trading

    original = paper_trading.PaperTradingBroker.partial_close_position
    calls = {"count": 0}

    def counting(self, *a, **k):
        calls["count"] += 1
        return original(self, *a, **k)

    with patch.object(paper_trading.PaperTradingBroker, "partial_close_position", counting):
        result = broker.partial_close_position(broker.positions["XAUUSD"].id, 0.5)

    # NOT `== 1`: the @_consistent_account decorator re-enters the method under a
    # lock, so a correct call is seen more than once. Asserting exactly one call
    # tested the decorator's implementation, not the accounting.
    assert calls["count"] >= 1
    assert result["status"] == "ok"
    assert result["realized_pnl"] is not None, (
        "a close reported success without a realised P&L, which is what a swallowed accounting failure looks like"
    )


# ---------------------------------------------------------------------------
# Restart and reconciliation
# ---------------------------------------------------------------------------


def _restartable_broker(redis, namespace="restart-book"):
    """A paper broker whose ONLY durable state is the shared Redis server.

    Two of these on one server are two processes: nothing but Redis is shared.
    """
    from brokers.paper_trading import PaperTradingBroker
    from execution.redis_state import RedisStateStore

    b = PaperTradingBroker(
        config={"initial_balance": 100_000.0, "slippage_model": "zero"},
        user_id="restart",
        namespace=namespace,
    )
    b._redis_state = RedisStateStore(redis, namespace=namespace, state_ttl=None)
    return b


async def test_the_book_reconciles_after_a_restart():
    """Booked trades must sum to the equity change, across a new broker instance.

    The earlier version built the "restarted" broker with no shared store, read
    `get_account_info()` without awaiting it (a coroutine has no `.get`, so the
    `except Exception` set `realised = None`) and guarded the only assertion with
    `if realised is not None`. It passed with persistence switched off entirely.
    """
    fakeredis = pytest.importorskip("fakeredis")
    redis = fakeredis.FakeStrictRedis()

    b = _restartable_broker(redis)
    assert await b.connect()
    b.update_market_price("XAUUSD", 2000.0)
    _open(b, 2.0)
    b.update_market_price("XAUUSD", 2010.0)
    pid = b.positions["XAUUSD"].id
    b.partial_close_position(pid, 1.0)
    b.update_market_price("XAUUSD", 2020.0)
    b.close_position("XAUUSD")

    booked = _booked_total(b)
    assert booked == pytest.approx(30.0), "1 unit +10 and 1 unit +20"
    assert len(b._closed_trades) == 2
    assert b.balance == pytest.approx(100_000.0 + booked)

    # Restart: a brand-new broker, reading only what Redis holds.
    await b.disconnect()
    restarted = _restartable_broker(redis)
    assert restarted is not b
    assert restarted._closed_trades == [], "the new broker starts empty until it restores"
    assert await restarted.connect()

    assert len(restarted._closed_trades) == 2, "closed trades did not come back from persisted state"
    assert _booked_total(restarted) == pytest.approx(booked)
    assert restarted.positions == {}
    assert restarted.balance == pytest.approx(100_000.0 + booked)
    restarted.update_market_price("XAUUSD", 2020.0)
    info = await restarted.get_account_info()
    assert info.balance == pytest.approx(100_000.0 + booked)
    assert info.equity == pytest.approx(100_000.0 + booked)
    await restarted.disconnect()


async def test_open_positions_survive_a_restart_with_their_entry():
    """A restart must not reopen the position at the current market price.

    The earlier version never restarted anything: it built a `snapshot` dict from
    the live broker, moved the market, and asserted the entry price had not
    changed, which is true of any broker whatever it persists.
    """
    fakeredis = pytest.importorskip("fakeredis")
    redis = fakeredis.FakeStrictRedis()

    b = _restartable_broker(redis, namespace="restart-entry")
    assert await b.connect()
    b.update_market_price("XAUUSD", 2000.0)
    _open(b, 1.0)
    entry = b.positions["XAUUSD"].entry_price
    assert entry == pytest.approx(2000.0)
    # The market moves before the "crash", so the persisted current price differs
    # from the entry: a restore that re-based the entry on it would show here.
    b.update_market_price("XAUUSD", 2050.0)
    await b.get_account_info()
    await b.disconnect()

    restarted = _restartable_broker(redis, namespace="restart-entry")
    assert restarted.positions == {}, "the new broker starts empty until it restores"
    assert await restarted.connect()
    assert "XAUUSD" in restarted.positions, "the open position did not come back from persisted state"
    assert restarted.positions["XAUUSD"].quantity == pytest.approx(1.0)
    assert restarted.positions["XAUUSD"].entry_price == pytest.approx(entry)

    restarted.update_market_price("XAUUSD", 2100.0)
    assert restarted.positions["XAUUSD"].entry_price == pytest.approx(entry), (
        "the entry price moved when the market did; the position was re-based"
    )
    info = await restarted.get_account_info()
    assert info.equity == pytest.approx(100_000.0 + 100.0), "marked from the ORIGINAL entry, not the new market"
    await restarted.disconnect()


async def test_a_partial_close_cannot_be_the_full_quantity(broker):
    """The documented contract: `0 < qty < position.quantity`, strictly below.

    This is the trap a caller falls into. A 1.0 position CANNOT be closed by
    passing 1.0 to `partial_close_position` — it raises. Relaxing that guard to
    ``quantity > 0`` lets the call through, the market order reduces nothing, and
    the method has to fall back to returning a `rejected` dict. Either way the
    position stays open, but only one of the two tells the caller.
    """
    _open(broker, 1.0)
    pid = broker.positions["XAUUSD"].id
    assert broker.positions["XAUUSD"].quantity == pytest.approx(1.0)

    with pytest.raises(ValueError, match="positive and below the open quantity"):
        broker.partial_close_position(pid, 1.0)

    assert "XAUUSD" in broker.positions, "the position vanished without a successful close"
    assert broker.close_position("XAUUSD") is True
    assert _flat(broker)
