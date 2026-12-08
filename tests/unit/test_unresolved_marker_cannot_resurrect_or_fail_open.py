"""Re-review of #439 at 03e0729e1: the unresolved-position marker, items (1)-(3).

1. A stale marker could resurrect a closed position. Reduce write fails (marker
   snapshot 2.0), then the close's Redis write succeeds but the marker file write
   fails: the file kept snapshot 2.0, a restart with ``broker=None`` restored 2.0
   and the retry tick wrote it back to Redis. Now each entry records the Redis
   record it overrides; once Redis holds anything else, Redis wins. The in-memory
   entry is kept until the file write succeeds, and the failure log names the
   symbol (it listed '-').
2. An unreadable marker made ``restore_from_redis`` raise; startup caught it and
   ran with EMPTY state, no broker reconcile, nothing unresolved. Now restore
   proceeds: every restored symbol is unresolved (new risk refused), the broker
   reconcile still runs, the unreadable file is set aside, and writes are atomic
   (unique temp file, fsync of file and directory).
3. Several worker processes share one marker path: a write merges per symbol
   under an inter-process lock instead of last-writer-wins.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

import pytest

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


def _reduce_fails_then_close_succeeds_but_marker_write_fails(store, pm, monkeypatch):
    import execution.position_manager as mod

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.reduce_position("XAUUSD", 1.0, position_id="p1")
        store.fail = False
        real_replace = os.replace

        def broken_replace(src, dst):
            if str(dst).endswith(".json"):
                raise OSError("disk full")
            return real_replace(src, dst)

        monkeypatch.setattr(mod.os, "replace", broken_replace)
        await pm.close_position("XAUUSD", 2001.0)
        monkeypatch.setattr(mod.os, "replace", real_replace)

    asyncio.run(go())


def test_a_failed_marker_write_cannot_resurrect_a_closed_position(tmp_path, monkeypatch):
    marker = tmp_path / "u.json"
    store = _Store()
    pm = _pm(store, marker)
    _reduce_fails_then_close_succeeds_but_marker_write_fails(store, pm, monkeypatch)
    assert "XAUUSD" not in store.positions  # the close reached Redis
    # The in-memory entry is kept until the file says otherwise.
    assert "XAUUSD" in pm.unresolved_persistence()

    restarted = _pm(store, marker)
    asyncio.run(restarted.restore_from_redis(broker=None))
    assert restarted.get_position("XAUUSD") is None
    asyncio.run(restarted.retry_all_unresolved_persistence())
    assert "XAUUSD" not in store.positions


def test_the_failed_marker_write_log_names_the_symbol(tmp_path, monkeypatch, caplog):
    store = _Store()
    pm = _pm(store, tmp_path / "u.json")
    with caplog.at_level("CRITICAL"):
        _reduce_fails_then_close_succeeds_but_marker_write_fails(store, pm, monkeypatch)
    msgs = [r.getMessage() for r in caplog.records if "marker" in r.getMessage()]
    assert msgs and all("XAUUSD" in m for m in msgs), msgs


def test_a_later_retry_clears_the_marker_once_the_file_can_be_written(tmp_path, monkeypatch):
    marker = tmp_path / "u.json"
    store = _Store()
    pm = _pm(store, marker)
    _reduce_fails_then_close_succeeds_but_marker_write_fails(store, pm, monkeypatch)
    asyncio.run(pm.retry_all_unresolved_persistence())
    assert pm.unresolved_persistence() == {}
    assert "XAUUSD" not in json.loads(marker.read_text())


@pytest.mark.parametrize("content", ["", "{not json", "[1, 2]"])
def test_an_unreadable_marker_fails_closed_and_still_reconciles(tmp_path, content):
    marker = tmp_path / "u.json"
    marker.write_text(content)
    store = _Store()
    store.positions["XAUUSD"] = {
        "position_id": "p1", "symbol": "XAUUSD", "side": "BUY", "quantity": 3.0, "entry_price": 2000.0,
    }  # fmt: skip
    store.positions["EURUSD"] = {
        "position_id": "p2", "symbol": "EURUSD", "side": "SELL", "quantity": 1000.0, "entry_price": 1.1,
    }  # fmt: skip

    class _Broker:
        reconciled = False

        async def get_positions(self):
            _Broker.reconciled = True
            return []

    pm = _pm(store, marker)
    asyncio.run(pm.restore_from_redis(broker=_Broker()))  # must not raise
    assert _Broker.reconciled
    assert set(pm.unresolved_persistence()) >= {"XAUUSD", "EURUSD"}
    with pytest.raises(RuntimeError, match="unresolved"):
        asyncio.run(pm.open_position("XAUUSD", "BUY", 1.0, 2000.0))
    # The unreadable file is kept for the operator, not silently overwritten.
    assert any(p.name.startswith("u.json.unreadable") for p in tmp_path.iterdir())


def test_an_unreadable_marker_without_a_broker_still_restores_and_refuses_risk(tmp_path):
    marker = tmp_path / "u.json"
    marker.write_text("{oops")
    store = _Store()
    store.positions["XAUUSD"] = {
        "position_id": "p1", "symbol": "XAUUSD", "side": "BUY", "quantity": 3.0, "entry_price": 2000.0,
    }  # fmt: skip
    pm = _pm(store, marker)
    assert asyncio.run(pm.restore_from_redis(broker=None)) == 1
    assert "XAUUSD" in pm.unresolved_persistence()


def test_two_managers_sharing_a_marker_path_merge_per_symbol(tmp_path):
    marker = tmp_path / "u.json"
    store_a, store_b = _Store(), _Store()
    a, b = _pm(store_a, marker), _pm(store_b, marker)

    async def go():
        await a.open_position("XAUUSD", "BUY", 2.0, 2000.0)
        await b.open_position("EURUSD", "BUY", 1000.0, 1.1)
        store_a.fail = store_b.fail = True
        with pytest.raises(PositionStateUnresolved):
            await a.close_position("XAUUSD", 2001.0)
        with pytest.raises(PositionStateUnresolved):
            await b.close_position("EURUSD", 1.2)

    asyncio.run(go())
    assert set(json.loads(marker.read_text())) == {"XAUUSD", "EURUSD"}
    store_a.fail = False
    asyncio.run(a.retry_all_unresolved_persistence())
    assert set(json.loads(marker.read_text())) == {"EURUSD"}


def test_the_marker_write_is_atomic_with_a_unique_temp_and_fsync():
    import inspect

    import execution.position_manager as mod

    src = inspect.getsource(mod)
    assert "mkstemp" in src
    assert src.count("os.fsync") >= 2
