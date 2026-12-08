"""An unresolved position-state marker must clear, survive a restart and gate risk.

Review of f7794e728, item (d): ``PositionStateUnresolved`` marked a symbol whose
broker-proven close/reduce was in memory but not in Redis. Four gaps remained:

1. a later successful write for that symbol never cleared the marker, so opens
   stayed refused forever;
2. nothing in production called ``retry_unresolved_persistence``;
3. the marker lived only in memory, so ``restore_from_redis(broker=None)`` after a
   restart reloaded the stale Redis record -- a phantom position;
4. the REST order route consulted the marker only in ``open_position``, i.e.
   AFTER the broker fill, so it refused tracking, not risk.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from execution.position_manager import PositionManager, PositionStateUnresolved


class _FlakyStore:
    """An AsyncRedisStateStore stand-in whose writes can be made to fail."""

    def __init__(self) -> None:
        self.positions: dict[str, dict[str, Any]] = {}
        self.fail = False

    async def save_position(self, pos: dict[str, Any]) -> None:
        if self.fail:
            raise RuntimeError("redis down")
        self.positions[pos["symbol"]] = dict(pos)

    async def remove_position(self, symbol: str) -> None:
        if self.fail:
            raise RuntimeError("redis down")
        self.positions.pop(symbol, None)

    async def load_state_on_boot(self) -> dict[str, Any]:
        return {"positions": list(self.positions.values())}

    async def load_orders(self) -> list[dict[str, Any]]:
        return []


def _pm(store: _FlakyStore, marker_path) -> PositionManager:
    pm = PositionManager(unresolved_marker_path=str(marker_path))
    pm._redis_store = store
    return pm


def _run(coro):
    return asyncio.run(coro)


def test_a_later_successful_write_clears_the_marker(tmp_path):
    store = _FlakyStore()
    pm = _pm(store, tmp_path / "u.json")

    async def go():
        pos = await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.reduce_position("XAUUSD", 1.0, position_id=pos.position_id)
        assert "XAUUSD" in pm.unresolved_persistence()
        store.fail = False
        await pm.close_position("XAUUSD", 2001.0)

    _run(go())
    assert pm.unresolved_persistence() == {}
    assert "XAUUSD" not in store.positions

    # And new risk is admitted again.
    _run(pm.open_position("XAUUSD", "SELL", 1.0, 2002.0))


def test_a_restart_without_a_broker_does_not_resurrect_a_closed_position(tmp_path):
    marker = tmp_path / "u.json"
    store = _FlakyStore()
    pm = _pm(store, marker)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 2.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2010.0)

    _run(go())
    # Redis still holds the closed position: the phantom.
    assert "XAUUSD" in store.positions

    store.fail = False
    restarted = _pm(store, marker)
    _run(restarted.restore_from_redis(broker=None))
    assert restarted.get_position("XAUUSD") is None
    assert "XAUUSD" in restarted.unresolved_persistence()
    with pytest.raises(RuntimeError, match="unresolved"):
        _run(restarted.open_position("XAUUSD", "BUY", 1.0, 2000.0))


def test_a_restart_without_a_broker_restores_the_reduced_not_the_stale_quantity(tmp_path):
    marker = tmp_path / "u.json"
    store = _FlakyStore()
    pm = _pm(store, marker)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.reduce_position("XAUUSD", 1.0, position_id="p1")

    _run(go())
    assert store.positions["XAUUSD"]["quantity"] == 3.0

    store.fail = False
    restarted = _pm(store, marker)
    _run(restarted.restore_from_redis(broker=None))
    assert restarted.get_position("XAUUSD").quantity == pytest.approx(2.0)
    assert "XAUUSD" in restarted.unresolved_persistence()


def test_the_marker_file_is_removed_when_the_retry_succeeds(tmp_path):
    marker = tmp_path / "u.json"
    store = _FlakyStore()
    pm = _pm(store, marker)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 2.0, 2000.0)
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2010.0)

    _run(go())
    assert "XAUUSD" in json.loads(marker.read_text())
    store.fail = False
    assert _run(pm.retry_unresolved_persistence("XAUUSD")) is True
    assert "XAUUSD" not in json.loads(marker.read_text())
    assert "XAUUSD" not in store.positions


def test_the_reconcile_tick_retries_unresolved_persistence(monkeypatch, tmp_path):
    import core.position_reconciler as recon_mod
    import execution.position_manager as pm_mod

    store = _FlakyStore()
    pm = _pm(store, tmp_path / "u.json")

    async def go():
        await pm.open_position("XAUUSD", "BUY", 2.0, 2000.0)
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2010.0)
        store.fail = False

        monkeypatch.setattr(pm_mod, "position_manager", pm)

        class _Stop(Exception):
            pass

        def _no_db():
            raise _Stop  # the DB half of the tick is not what this test measures

        reconciler = recon_mod.PositionReconciler(session_factory=_no_db, broker=None)
        try:
            await reconciler._reconcile_once()
        except _Stop:
            pass

    _run(go())
    assert pm.unresolved_persistence() == {}
    assert "XAUUSD" not in store.positions


# --- REST: the refusal is a PRE-trade gate, not a post-fill tracking error ------------------


def _rest_call(monkeypatch, pm: PositionManager, side: str, quantity: float, symbol: str = "XAU/USD"):
    from api import trading
    import execution.position_manager as pm_mod

    monkeypatch.setattr(pm_mod, "position_manager", pm)
    order = trading.OrderRequest(symbol=symbol, side=side, quantity=quantity)
    gates: list[dict[str, Any]] = []
    return trading, asyncio.run(_gate(trading, order, gates)), gates


async def _gate(trading, order, gates):
    try:
        return await trading._run_gate_async(
            gates, "position_state_resolved", lambda: trading._check_position_state_resolved(order)
        )
    except Exception as exc:
        return exc


def _unresolved_pm(tmp_path, *, keep_open: bool) -> PositionManager:
    store = _FlakyStore()
    pm = _pm(store, tmp_path / "u.json")

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            if keep_open:
                await pm.reduce_position("XAUUSD", 1.0, position_id="p1")
            else:
                await pm.close_position("XAUUSD", 2010.0)

    asyncio.run(go())
    return pm


def test_rest_refuses_new_risk_in_an_unresolved_symbol_before_the_broker(monkeypatch, tmp_path):
    from fastapi import HTTPException

    pm = _unresolved_pm(tmp_path, keep_open=False)
    _, result, gates = _rest_call(monkeypatch, pm, "buy", 1.0)
    assert isinstance(result, HTTPException)
    assert result.status_code == 409
    assert result.detail["error"] == "position_state_unresolved"
    assert gates[-1]["gate"] == "position_state_resolved"
    assert gates[-1]["decision"] == "refuse"


def test_rest_still_admits_a_reduce_of_the_tracked_position(monkeypatch, tmp_path):
    pm = _unresolved_pm(tmp_path, keep_open=True)  # BUY 2.0 tracked, unresolved
    _, result, gates = _rest_call(monkeypatch, pm, "sell", 1.0)
    assert not isinstance(result, Exception)
    assert gates[-1]["decision"] == "permit"


def test_rest_refuses_a_reversal_through_an_unresolved_symbol(monkeypatch, tmp_path):
    from fastapi import HTTPException

    pm = _unresolved_pm(tmp_path, keep_open=True)  # BUY 2.0 tracked
    _, result, _ = _rest_call(monkeypatch, pm, "sell", 5.0)
    assert isinstance(result, HTTPException) and result.status_code == 409


def test_the_order_lifecycle_runs_the_position_state_gate_before_risk_checks():
    import inspect

    from api import trading

    src = inspect.getsource(trading._run_order_lifecycle)
    gate = src.index('"position_state_resolved"')
    assert gate < src.index("_apply_risk_checks(order")
