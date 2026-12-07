"""A retried order executed twice, and nothing anywhere said so.

`client_order_id` arrived at `PaperTradingBroker.place_order` through `**kwargs`,
was never read, and was discarded. A caller retrying after a timeout — the ordinary
thing a network layer does, and the reason every real venue accepts a client order
id — got a second fill for one intent.

Measured before this guard, four submissions in one process:

    first :  OrderStatus.FILLED
    second:  OrderStatus.FILLED     <- same client_order_id
    third :  OrderStatus.FILLED     <- different client_order_id
    fourth:  OrderStatus.FILLED     <- no client_order_id

Nothing raised. The position simply grew. For a simulator that exists to decide
whether a strategy's results are real, that is not a nuisance: a strategy retried by
a flaky network reports double the position, double the P&L, and a Sharpe computed
over a trade count that never happened.

The id lives in the order's `metadata` and is persisted with it, because the retry
that matters most happens AFTER a restart — and `_restore_state_from_redis` clears
and rebuilds `self.orders` from Redis, so any side index built at submission time is
empty exactly when it is needed.

`--id F275`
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
    """A connected paper broker that will fill at a stale price rather than raise.

    The stale-price refusal is a separate guard (and a correct one); letting it fire
    here would turn every case below into a test of it.
    """
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    from brokers import paper_trading

    b = paper_trading.PaperTradingBroker(initial_balance=100_000)
    asyncio.run(b.connect())
    yield b, paper_trading
    try:
        asyncio.run(b.disconnect())
    except Exception:  # noqa: BLE001 - teardown must not mask the assertion
        pass


def _place(b, pt, client_order_id=None, quantity=1.0):
    kwargs = {"client_order_id": client_order_id} if client_order_id is not None else {}
    return b.place_order(
        symbol="XAUUSD",
        side=pt.OrderSide.BUY,
        order_type=pt.OrderType.MARKET,
        quantity=quantity,
        **kwargs,
    )


def _unique() -> str:
    """A client id no earlier run can have used.

    The broker's state persists to Redis, so a duplicated id used by a previous test
    run would make this test pass for the wrong reason — or fail for one.
    """
    return f"test-{uuid.uuid4().hex}"


# ---------------------------------------------------------------------------
# The defect
# ---------------------------------------------------------------------------


def test_the_same_client_order_id_does_not_fill_twice(broker):
    """The whole finding."""
    b, pt = broker
    cid = _unique()

    first = _place(b, pt, cid)
    second = _place(b, pt, cid)

    assert second.id == first.id, (
        "a retried client_order_id executed a second fill; the caller retried one intent "
        "and the book recorded two"
    )


def test_the_duplicate_does_not_move_the_position(broker):
    """The consequence, measured directly, rather than trusting the returned object."""
    b, pt = broker
    cid = _unique()

    _place(b, pt, cid)
    position_after_one = b.positions["XAUUSD"].quantity
    _place(b, pt, cid)
    position_after_two = b.positions["XAUUSD"].quantity

    assert position_after_two == position_after_one, (
        f"the position grew from {position_after_one} to {position_after_two} on a repeat "
        "of the same client order id"
    )


def test_a_different_client_order_id_still_fills(broker):
    """The complement. A guard that refuses everything is not a guard."""
    b, pt = broker

    first = _place(b, pt, _unique())
    other = _place(b, pt, _unique())

    assert other.id != first.id
    assert other.status == first.status


def test_an_order_without_a_client_order_id_still_fills_every_time(broker):
    """Absence is not a duplicate. Two anonymous orders are two orders."""
    b, pt = broker

    first = _place(b, pt)
    second = _place(b, pt)

    assert second.id != first.id, (
        "orders with no client_order_id were treated as duplicates of each other"
    )


def test_the_duplicate_is_reported_not_silent(broker, caplog):
    """An operator has to be able to see that a retry was absorbed."""
    import logging

    b, pt = broker
    cid = _unique()
    _place(b, pt, cid)

    with caplog.at_level(logging.WARNING):
        _place(b, pt, cid)

    messages = [rec.getMessage() for rec in caplog.records]
    assert any("duplicate client_order_id" in m for m in messages), messages


# ---------------------------------------------------------------------------
# The case the guard exists for: a retry after a restart
# ---------------------------------------------------------------------------


def test_the_client_id_survives_the_persistence_round_trip(broker):
    """`_restore_state_from_redis` rebuilds `self.orders`. The id must come back with it.

    This is why the id is stored in the order's `metadata` instead of a side index:
    the restore clears `self.orders` and repopulates it from Redis, so a side index
    is empty at exactly the moment a retry arrives after a crash.
    """
    b, pt = broker
    cid = _unique()
    first = _place(b, pt, cid)

    # Simulate the restart: the order objects are rebuilt from persisted state.
    b._restore_state_from_redis(log_restored=False)  # noqa: SLF001

    found = b._order_for_client_id(cid)  # noqa: SLF001
    if b._redis_state is None:  # pragma: no cover - no persistence in this configuration
        pytest.skip("this configuration has no Redis state to restore from")
    assert found is not None, (
        "the client order id did not survive the persistence round trip, so a retry after a "
        "restart would execute a second fill"
    )
    assert found.id == first.id


def test_both_persistence_paths_carry_the_metadata():
    """There are TWO ways an order reaches Redis, and both must carry the id.

    `save_order` is the per-order write; `_snapshot_payload` is what
    `invoke_consistent` publishes while `save_order` is suspended, and the restore
    rebuilds orders from the snapshot. A source test was not enough: dropping the
    field from `save_order` alone left every behavioural test green, because the
    snapshot path covered for it. That is the same "one of two paths" shape as the
    account-identity finding, so it is asserted structurally on both call sites.
    """
    source = (REPO / "brokers" / "paper_trading.py").read_text()

    save_order_ix = source.index("self._redis_state.save_order(")
    save_order_block = source[save_order_ix : save_order_ix + 1200]
    assert '"metadata": getattr(order, "metadata", None),' in save_order_block, (
        "save_order no longer persists the order metadata, so client_order_id is lost on restart"
    )

    snapshot_ix = source.index("def _snapshot_payload")
    snapshot_block = source[snapshot_ix : snapshot_ix + 2500]
    assert '"metadata": getattr(order, "metadata", None),' in snapshot_block, (
        "_snapshot_payload no longer carries the order metadata, so the id is lost on the path "
        "invoke_consistent actually uses"
    )

    assert 'metadata=raw.get("metadata"),' in source, (
        "the restore path no longer reads back the order metadata"
    )
