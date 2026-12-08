"""A failed Redis write after a broker close must not resurrect the position.

Independent review of #434 at ab440644e: once ``AsyncRedisStateStore`` raised
``PositionStateWriteError`` instead of swallowing it, ``PositionManager``'s
two-phase rollback put a position the broker had ALREADY closed (or reduced)
back into memory. A Redis blip then left a phantom open position -- one an
SL/TP monitor pointed at the manager would send market closes for again.

Close and reduce record a broker-proven change, so the in-memory state now
keeps that change; the failed write is recorded as unresolved (``broker
changed, state write failed -- reconcile``), raised as
``PositionStateUnresolved``, and new risk in that symbol is refused until the
write is retried successfully.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


class _Store:
    def __init__(self):
        self.down = False
        self.saved: dict[str, dict] = {}

    async def save_position(self, d):
        if self.down:
            from execution.redis_state import PositionStateWriteError

            raise PositionStateWriteError("save_position('XAUUSD') failed: connection refused")
        self.saved[d["symbol"]] = d

    async def remove_position(self, symbol):
        if self.down:
            from execution.redis_state import PositionStateWriteError

            raise PositionStateWriteError(f"remove_position({symbol!r}) failed: connection refused")
        self.saved.pop(symbol, None)


def _pm_with_open(qty=8.0):
    from execution.position_manager import PositionManager

    pm = PositionManager()
    store = _Store()
    pm._redis_store = store
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=qty, entry_price=2000.0, position_id="p1"))
    store.down = True
    return pm, store


def test_a_close_whose_remove_fails_stays_closed_and_is_unresolved():
    from execution.position_manager import PositionStateUnresolved

    pm, _ = _pm_with_open()
    with pytest.raises(PositionStateUnresolved, match="reconcile") as exc:
        asyncio.run(pm.close_position("XAUUSD", 2010.0))
    assert pm.get_position("XAUUSD") is None, "a broker-closed position came back"
    assert exc.value.result.realized_pnl == pytest.approx(80.0)
    assert "XAUUSD" in pm.unresolved_persistence()


def test_a_reduce_whose_save_fails_keeps_the_reduced_quantity():
    from execution.position_manager import PositionStateUnresolved

    pm, _ = _pm_with_open()
    with pytest.raises(PositionStateUnresolved):
        asyncio.run(pm.reduce_position("XAUUSD", 3.0, position_id="p1"))
    assert pm.get_position("XAUUSD").quantity == pytest.approx(5.0)
    assert "XAUUSD" in pm.unresolved_persistence()


def test_new_risk_in_an_unresolved_symbol_is_refused_until_the_write_is_retried():
    from execution.position_manager import PositionStateUnresolved

    pm, store = _pm_with_open()
    with pytest.raises(PositionStateUnresolved):
        asyncio.run(pm.close_position("XAUUSD", 2010.0))
    with pytest.raises(RuntimeError, match="unresolved"):
        asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=1.0, entry_price=2000.0))
    store.down = False
    assert asyncio.run(pm.retry_unresolved_persistence("XAUUSD")) is True
    assert "XAUUSD" not in store.saved and pm.unresolved_persistence() == {}
    asyncio.run(pm.open_position(symbol="XAUUSD", side="BUY", quantity=1.0, entry_price=2000.0))


def test_the_rest_path_reports_the_close_unresolved_without_reopening(monkeypatch):
    import api.trading as t
    import execution.position_manager as pm_mod

    pm, _ = _pm_with_open()
    monkeypatch.setattr(pm_mod, "position_manager", pm)
    state, err = asyncio.run(
        t._record_close_in_position_manager(
            "XAUUSD",
            closing_side="SELL",
            closed_side="BUY",
            filled_quantity=8.0,
            pre_order_quantity=8.0,
            fill_price=2010.0,
            closed_position_id="p1",
        )
    )
    assert state == "unresolved" and "reconcile" in err
    assert pm.get_position("XAUUSD") is None
