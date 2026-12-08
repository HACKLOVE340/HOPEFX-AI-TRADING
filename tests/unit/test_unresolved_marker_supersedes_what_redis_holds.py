"""Independent review of a3c3b502c: ``supersedes`` must be what Redis holds.

The marker entry's ``supersedes`` was taken from the in-memory record, not from
Redis. When the two already differed (a broker reconcile adopted another
quantity, a legacy ``"long"`` side, a successful write whose marker clear then
failed) a closed position's entry never matched Redis, so a restart with
``broker=None`` kept Redis's stale open record: the closed position came back
(on 03e0729e1 a closed entry always removed it). The manager now keeps the last
record KNOWN to be in Redis -- set from the restored records and on every
successful save/remove -- and compares records normalised (canonical side,
float tolerance).

Also: a transient OSError reading the marker is not corruption (only a JSON or
shape error sets the file aside, under a name that never overwrites); Redis down
at restart marks every marker symbol unresolved; an old-format entry is unknown
(unresolved, Redis kept, never silently resolved).

The property test drives random interleavings. Its invariant is the strongest
that holds: when the latest state of the symbol reached disk through at least one
of its two writes (Redis or the marker), a restart with ``broker=None`` restores
exactly that state -- a position the broker closed is never restored as open --
and an unresolved symbol never admits new risk. When BOTH writes of the latest
change failed, nothing durable records it and no restore without the broker can
know; the test then resynchronises with a broker restart.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
from typing import Any

import pytest

import execution.position_manager as mod
from execution.position_manager import PositionManager, PositionStateUnresolved

pytestmark = pytest.mark.unit


class _Store:
    def __init__(self):
        self.positions: dict[str, dict[str, Any]] = {}
        self.fail = False
        self.down = False

    async def save_position(self, p):
        if self.fail:
            raise RuntimeError("redis down")
        self.positions[p["symbol"]] = dict(p)

    async def remove_position(self, s):
        if self.fail:
            raise RuntimeError("redis down")
        self.positions.pop(s, None)

    async def load_state_on_boot(self):
        if self.down:
            raise RuntimeError("redis down")
        return {"positions": [dict(p) for p in self.positions.values()]}

    async def load_orders(self):
        return []


class _Broker:
    def __init__(self, pos):
        self.pos = pos

    async def get_positions(self):
        return list(self.pos)


def _pm(store, path):
    pm = PositionManager(unresolved_marker_path=str(path))
    pm._redis_store = store
    return pm


class _MarkerFault:
    """Make the marker file's rename fail while armed."""

    def __init__(self, monkeypatch):
        self.armed = False
        real = os.replace

        def replace(src, dst):
            if self.armed and str(dst).endswith(".json"):
                raise OSError("disk full")
            return real(src, dst)

        monkeypatch.setattr(mod.os, "replace", replace)


REC = {
    "position_id": "p1", "symbol": "XAUUSD", "side": "BUY", "quantity": 3.0, "entry_price": 2000.0,
    "opened_at": "2026-12-01T00:00:00+00:00",
}  # fmt: skip


def _single_fault(tmp_path, redis_rec, broker_pos):
    path = tmp_path / "m.json"
    store = _Store()
    store.positions["XAUUSD"] = redis_rec
    pm = _pm(store, path)
    asyncio.run(pm.restore_from_redis(broker=_Broker(broker_pos)))

    async def go():
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2001.0)
        store.fail = False

    asyncio.run(go())
    pm2 = _pm(store, path)
    asyncio.run(pm2.restore_from_redis(broker=None))
    return pm2


def test_single_fault_after_a_broker_reconciled_quantity(tmp_path):
    pm2 = _single_fault(
        tmp_path, dict(REC), [{"symbol": "XAUUSD", "side": "BUY", "quantity": 2.0, "entry_price": 2000.0}]
    )
    assert pm2.get_position("XAUUSD") is None


def test_single_fault_with_a_legacy_side_spelling(tmp_path):
    pm2 = _single_fault(
        tmp_path, {**REC, "side": "long"}, [{"symbol": "XAUUSD", "side": "BUY", "quantity": 3.0, "entry_price": 2000.0}]
    )
    assert pm2.get_position("XAUUSD") is None


@pytest.mark.parametrize("via", ["retry", "reduce"])
def test_a_successful_write_whose_clear_fails_then_a_failed_close(tmp_path, monkeypatch, via):
    path = tmp_path / "m.json"
    store = _Store()
    pm = _pm(store, path)
    fault = _MarkerFault(monkeypatch)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.reduce_position("XAUUSD", 1.0, position_id="p1")
        store.fail = False
        fault.armed = True
        if via == "retry":
            assert await pm.retry_unresolved_persistence("XAUUSD") is False
        else:
            await pm.reduce_position("XAUUSD", 0.5, position_id="p1")
        fault.armed = False
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2001.0)
        store.fail = False

    asyncio.run(go())
    pm2 = _pm(store, path)
    asyncio.run(pm2.restore_from_redis(broker=None))
    assert pm2.get_position("XAUUSD") is None


def test_redis_changed_by_another_writer_wins(tmp_path):
    path = tmp_path / "m.json"
    store = _Store()
    pm = _pm(store, path)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2001.0)
        store.fail = False

    asyncio.run(go())
    store.positions["XAUUSD"] = {**REC, "position_id": "p9", "quantity": 1.0}  # another worker's new position
    pm2 = _pm(store, path)
    asyncio.run(pm2.restore_from_redis(broker=None))
    assert pm2.get_position("XAUUSD").position_id == "p9"
    assert "XAUUSD" in pm2.unresolved_persistence()


def test_a_missing_redis_record_restores_nothing_and_stays_unresolved(tmp_path):
    path = tmp_path / "m.json"
    store = _Store()
    pm = _pm(store, path)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2001.0)
        store.fail = False

    asyncio.run(go())
    store.positions.clear()
    pm2 = _pm(store, path)
    asyncio.run(pm2.restore_from_redis(broker=None))
    assert pm2.get_position("XAUUSD") is None
    assert "XAUUSD" in pm2.unresolved_persistence()


def test_a_transient_read_error_is_not_corruption(tmp_path, monkeypatch):
    import builtins

    path = tmp_path / "m.json"
    store = _Store()
    pm = _pm(store, path)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        await pm.open_position("EURUSD", "BUY", 3.0, 1.1, position_id="p2")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2001.0)
        real_open = builtins.open
        calls = {"n": 0}

        def flaky(f, *a, **k):
            if str(f) == str(path) and (not a or a[0] == "r") and calls["n"] == 0:
                calls["n"] += 1
                raise OSError(24, "Too many open files")
            return real_open(f, *a, **k)

        monkeypatch.setattr(builtins, "open", flaky)
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("EURUSD", 1.2)
        monkeypatch.setattr(builtins, "open", real_open)
        store.fail = False

    asyncio.run(go())
    assert not [p for p in os.listdir(tmp_path) if "unreadable" in p]
    assert "XAUUSD" in json.loads(path.read_text())
    assert {"XAUUSD", "EURUSD"} <= set(pm.unresolved_persistence())
    pm2 = _pm(store, path)
    asyncio.run(pm2.restore_from_redis(broker=None))
    assert pm2.get_position("XAUUSD") is None


def test_two_unreadable_files_set_aside_in_one_second_keep_both(tmp_path, monkeypatch):
    path = tmp_path / "m.json"
    pm = _pm(_Store(), path)
    monkeypatch.setattr(mod.time, "time", lambda: 1000.0)
    monkeypatch.setattr(mod.time, "time_ns", lambda: 1000 * 10**9)
    path.write_text("first-corrupt")
    pm._write_unresolved_marker({"A": {"reason": "x", "position": None, "supersedes": {"record": None}}})
    path.write_text("second-corrupt")
    pm._write_unresolved_marker({"B": {"reason": "x", "position": None, "supersedes": {"record": None}}})
    contents = sorted((tmp_path / p).read_text() for p in os.listdir(tmp_path) if "unreadable" in p)
    assert contents == ["first-corrupt", "second-corrupt"]


def test_redis_down_at_restart_marks_the_marker_symbols_unresolved(tmp_path):
    path = tmp_path / "m.json"
    store = _Store()
    pm = _pm(store, path)

    async def go():
        await pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id="p1")
        store.fail = True
        with pytest.raises(PositionStateUnresolved):
            await pm.close_position("XAUUSD", 2001.0)
        store.fail = False

    asyncio.run(go())
    store.down = True
    pm2 = _pm(store, path)
    asyncio.run(pm2.restore_from_redis(broker=None))
    assert "XAUUSD" in pm2.unresolved_persistence()
    with pytest.raises(RuntimeError, match="unresolved"):
        asyncio.run(pm2.open_position("XAUUSD", "BUY", 1.0, 2000.0))
    # The retry tick may not resolve it by writing an empty memory to Redis.
    store.down = False
    asyncio.run(pm2.retry_all_unresolved_persistence())
    assert pm2.get_position("XAUUSD") is None
    assert "XAUUSD" not in store.positions or "XAUUSD" in pm2.unresolved_persistence()


@pytest.mark.parametrize("supersedes", ["missing", None])
def test_an_old_format_entry_is_unknown_not_resolved(tmp_path, supersedes):
    path = tmp_path / "m.json"
    entry: dict[str, Any] = {"reason": "broker closed XAUUSD", "position": None}
    if supersedes != "missing":
        entry["supersedes"] = supersedes
    path.write_text(json.dumps({"XAUUSD": entry}))
    store = _Store()
    store.positions["XAUUSD"] = dict(REC)
    pm = _pm(store, path)
    asyncio.run(pm.restore_from_redis(broker=None))
    assert "XAUUSD" in pm.unresolved_persistence()
    # A later failure records what Redis actually holds, not a null that never matches.
    store.fail = True
    with pytest.raises(PositionStateUnresolved):
        asyncio.run(pm.close_position("XAUUSD", 2001.0))
    store.fail = False
    assert json.loads(path.read_text())["XAUUSD"]["supersedes"]["record"]["quantity"] == 3.0
    pm2 = _pm(store, path)
    asyncio.run(pm2.restore_from_redis(broker=None))
    assert pm2.get_position("XAUUSD") is None


# --- property: random interleavings ----------------------------------------------------


def _truth_positions(qty: float) -> list[dict[str, Any]]:
    if qty <= 0:
        return []
    return [{"symbol": "XAUUSD", "side": "BUY", "quantity": qty, "entry_price": 2000.0}]


@pytest.mark.parametrize("seed", range(200))
def test_random_interleavings_never_resurrect_and_never_admit_risk(tmp_path, monkeypatch, seed):
    rng = random.Random(seed)
    path = tmp_path / "m.json"
    store = _Store()
    fault = _MarkerFault(monkeypatch)
    pm = _pm(store, path)
    truth = 0.0  # what the broker holds
    durable = True  # the latest state reached Redis or the marker

    def run(coro):
        return asyncio.run(coro)

    for _ in range(25):
        op = rng.choice(["open", "reduce", "close", "retry", "restart", "restart_broker"])
        redis_ok, marker_ok = rng.random() < 0.6, rng.random() < 0.6
        store.fail, fault.armed = not redis_ok, not marker_ok
        held = pm.get_position("XAUUSD")
        try:
            if op == "open":
                if held is None and truth == 0 and "XAUUSD" not in pm.unresolved_persistence():
                    try:
                        run(pm.open_position("XAUUSD", "BUY", 3.0, 2000.0, position_id=f"p{rng.random()}"))
                        truth = 3.0  # the open persisted; a failed open rolls back and the test treats it as unsent
                        durable = True
                    except RuntimeError:
                        pass
                elif "XAUUSD" in pm.unresolved_persistence():
                    with pytest.raises(RuntimeError, match="unresolved"):
                        run(pm.open_position("XAUUSD", "BUY", 1.0, 2000.0))
            elif op == "reduce" and held is not None and held.quantity > 1.0 and truth == held.quantity:
                try:
                    run(pm.reduce_position("XAUUSD", 0.5, position_id=held.position_id))
                    durable = True
                except PositionStateUnresolved:
                    durable = marker_ok
                truth -= 0.5
            elif op == "close" and held is not None and truth == held.quantity:
                try:
                    run(pm.close_position("XAUUSD", 2001.0))
                    durable = True
                except PositionStateUnresolved:
                    durable = marker_ok
                truth = 0.0
            elif op == "retry":
                had = "XAUUSD" in pm.unresolved_persistence()
                run(pm.retry_all_unresolved_persistence())
                if had and redis_ok:
                    durable = True  # Redis now holds the in-memory state, which is the truth
            elif op == "restart":
                store.fail = fault.armed = False
                pm = _pm(store, path)
                run(pm.restore_from_redis(broker=None))
                if durable:
                    got = pm.get_position("XAUUSD")
                    if truth == 0:
                        assert got is None, f"seed {seed}: closed position restored as open: {got}"
                    else:
                        assert got is not None and got.quantity == pytest.approx(truth), f"seed {seed}: {got}"
                # Resynchronise with the broker before carrying on.
                pm = _pm(store, path)
                run(pm.restore_from_redis(broker=_Broker(_truth_positions(truth))))
            elif op == "restart_broker":
                store.fail = fault.armed = False
                pm = _pm(store, path)
                run(pm.restore_from_redis(broker=_Broker(_truth_positions(truth))))
                got = pm.get_position("XAUUSD")
                assert (got is None) == (truth == 0), f"seed {seed}: broker restart disagrees: {got}"
        finally:
            store.fail = fault.armed = False
        for sym in pm.unresolved_persistence():
            with pytest.raises(RuntimeError, match="unresolved"):
                run(pm.open_position(sym, "BUY", 1.0, 2000.0))
