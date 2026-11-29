"""D4: the position manager drifted from the broker on a partial reduce.

`_record_close_in_position_manager` answered every broker-proven partial
reduce with "unresolved ... the position manager cannot lower a position's
quantity", so after a reduce the manager kept the pre-reduce size while the
broker held the remainder; exposure and open-position counts read a book the
broker did not hold.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


def _pm():
    from execution.position_manager import PositionManager

    return PositionManager()


def test_reduce_lowers_the_quantity_and_keeps_the_position(monkeypatch):
    pm = _pm()
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=1.0, entry_price=2000.0, position_id="p1"))
    asyncio.run(pm.reduce_position("XAUUSD", 0.3, position_id="p1"))
    held = pm.get_position("XAUUSD")
    assert held is not None and held.quantity == pytest.approx(0.7)


@pytest.mark.parametrize(("qty", "pid"), [(1.0, "p1"), (1.5, "p1"), (0.0, "p1"), (0.3, "other")])
def test_reduce_refuses_what_it_cannot_prove(qty, pid):
    pm = _pm()
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=1.0, entry_price=2000.0, position_id="p1"))
    with pytest.raises((ValueError, LookupError)):
        asyncio.run(pm.reduce_position("XAUUSD", qty, position_id=pid))
    assert pm.get_position("XAUUSD").quantity == 1.0


def test_the_rest_path_records_a_proven_reduce(monkeypatch):
    import api.trading as t
    import execution.position_manager as pm_mod

    pm = _pm()
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=1.0, entry_price=2000.0, position_id="p1"))
    monkeypatch.setattr(pm_mod, "position_manager", pm)
    state, err = asyncio.run(
        t._record_close_in_position_manager(
            "XAUUSD",
            closing_side="SELL",
            closed_side="BUY",
            filled_quantity=0.3,
            pre_order_quantity=1.0,
            fill_price=2010.0,
            closed_position_id="p1",
        )
    )
    assert (state, err) == ("reduced", None)
    assert pm.get_position("XAUUSD").quantity == pytest.approx(0.7)
