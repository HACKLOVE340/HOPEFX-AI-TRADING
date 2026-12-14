"""Review of a3c3b502c/e56992ef5: a close whose Redis write AND marker write both fail.

The broker closed XAUUSD, ``remove_position`` failed and the marker file could
not be written. Nothing durable records the close. Measured on the pre-fix tree:
a restart with ``broker=None`` restored the closed 3.0 BUY from Redis with
``unresolved_persistence() == {}``, so new risk in XAUUSD was admitted against a
position the venue no longer holds, and the retry tick could not tell anything
was wrong.

Without a broker there is no way to know the record is stale, so the fix is to
fail closed: every position restored without a broker reconcile is unresolved
(new risk refused), and a Redis re-write alone does not clear it -- only a
restore that reconciles with the broker does.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import pytest

import execution.position_manager as mod
from execution.position_manager import PositionManager, PositionStateUnresolved

pytestmark = pytest.mark.unit


class _Store:
    def __init__(self) -> None:
        self.positions: dict[str, dict[str, Any]] = {}
        self.fail = False

    async def save_position(self, pos):
        if self.fail:
            raise RuntimeError("redis down")
        self.positions[pos["symbol"]] = dict(pos)

    async def remove_position(self, symbol):
        if self.fail:
            raise RuntimeError("redis down")
        self.positions.pop(symbol, None)

    async def load_state_on_boot(self):
        return {"positions": [dict(p) for p in self.positions.values()]}

    async def load_orders(self):
        return []


def _pm(store, path) -> PositionManager:
    pm = PositionManager(unresolved_marker_path=str(path))
    pm._redis_store = store
    return pm


def _close_with_both_writes_failing(store, pm, monkeypatch):
    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        real_replace = os.replace

        def broken_replace(src, dst):
            if str(dst).endswith(".json"):
                raise OSError("disk full")
            return real_replace(src, dst)

        monkeypatch.setattr(mod.os, "replace", broken_replace)
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2001.0)
        monkeypatch.setattr(mod.os, "replace", real_replace)
        store.fail = False

    asyncio.run(go())


def test_the_restart_refuses_new_risk_in_the_unverifiable_symbol(tmp_path, monkeypatch):
    store = _Store()
    marker = tmp_path / "u.json"
    _close_with_both_writes_failing(store, _pm(store, marker), monkeypatch)
    assert "XAUUSD" in store.positions and not marker.exists()  # nothing recorded the close

    restarted = _pm(store, marker)
    asyncio.run(restarted.restore_from_redis(broker=None))
    assert "XAUUSD" in restarted.unresolved_persistence()
    with pytest.raises(RuntimeError, match="unresolved"):
        asyncio.run(restarted.open_position("XAUUSD", "BUY", 1.0, 2002.0, position_id="p2"))


def test_a_redis_rewrite_alone_does_not_clear_it(tmp_path, monkeypatch):
    store = _Store()
    marker = tmp_path / "u.json"
    _close_with_both_writes_failing(store, _pm(store, marker), monkeypatch)
    restarted = _pm(store, marker)
    asyncio.run(restarted.restore_from_redis(broker=None))
    outcome = asyncio.run(restarted.retry_all_unresolved_persistence())
    assert outcome.get("XAUUSD") is False
    assert "XAUUSD" in restarted.unresolved_persistence()


def test_a_restore_with_a_broker_is_not_marked_unverified(tmp_path):
    class _Broker:
        async def get_positions(self):
            return []

    store = _Store()
    pm = _pm(store, tmp_path / "u.json")
    asyncio.run(pm.open_position("EURUSD", "BUY", 1.0, 1.1, position_id="e1"))
    restarted = _pm(store, tmp_path / "u.json")
    asyncio.run(restarted.restore_from_redis(broker=_Broker()))
    assert "EURUSD" not in restarted.unresolved_persistence()
