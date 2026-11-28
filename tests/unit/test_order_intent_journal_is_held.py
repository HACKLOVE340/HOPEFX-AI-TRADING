"""The write-ahead journal of an order intent is held until it is written, and a failed
write is heard from.

`api/trading.py::_journal_write_order_intent` is the record that makes a crash between the
broker's acknowledgement and position tracking recoverable: if the process dies, the intent
is the only evidence the order existed. With an async store it scheduled the write with
`asyncio.ensure_future(save(intent))` and dropped the task. The event loop keeps only a
weak reference to a task, so an in-flight write could be collected before it finished,
and a write that raised said nothing at the call site — the only trace was asyncio's
"Task exception was never retrieved" whenever the task happened to be finalised.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import weakref

import pytest

from api import trading
from core import task_handles


class _AsyncStore:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.saved: list[dict] = []

    async def save_order(self, intent):
        await self.behaviour(self, intent)


@pytest.fixture
def journal(monkeypatch):
    from execution.position_manager import position_manager

    def install(behaviour):
        store = _AsyncStore(behaviour)
        monkeypatch.setattr(position_manager, "_redis_store", store, raising=False)
        return store

    return install


def _intent(coid="coid-1"):
    return {"client_order_id": coid, "symbol": "XAUUSD", "side": "buy", "quantity": 0.1}


@pytest.mark.asyncio
async def test_an_in_flight_journal_write_is_not_garbage_collected(journal):
    """The write awaits a future nothing else references; only a strong reference
    held on the task keeps it alive through a GC pass."""
    loop = asyncio.get_running_loop()

    async def slow(store, intent):
        await loop.create_future()  # never resolved: the write is "in flight"

    journal(slow)
    before = set(asyncio.all_tasks())
    trading._journal_write_order_intent("alice", _intent())
    await asyncio.sleep(0)
    spawned = [t for t in asyncio.all_tasks() - before]
    assert len(spawned) == 1, "the journal write was not scheduled"
    ref = weakref.ref(spawned[0])
    del spawned
    gc.collect()
    task = ref()
    try:
        assert task is not None, "the journal write was collected mid-flight; the intent would never be stored"
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_a_failed_journal_write_is_logged_at_error_naming_the_order(journal, caplog):
    async def broken(store, intent):
        raise ConnectionError("redis down")

    journal(broken)
    with caplog.at_level(logging.ERROR):
        trading._journal_write_order_intent("alice", _intent("coid-fail"))
        assert await task_handles.drain(2.0)
        await asyncio.sleep(0)
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR and "coid-fail" in r.getMessage()]
    assert errors, "a lost order-intent journal write was not reported at ERROR"


@pytest.mark.asyncio
async def test_a_successful_journal_write_still_happens(journal):
    async def ok(store, intent):
        store.saved.append(intent)

    store = journal(ok)
    trading._journal_write_order_intent("alice", _intent("coid-ok"))
    assert await task_handles.drain(2.0)
    await asyncio.sleep(0)
    assert [i["client_order_id"] for i in store.saved] == ["coid-ok"]


def test_a_sync_store_is_written_inline(journal, monkeypatch):
    from execution.position_manager import position_manager

    saved: list[dict] = []

    class SyncStore:
        def save_order(self, intent):
            saved.append(intent)

    monkeypatch.setattr(position_manager, "_redis_store", SyncStore(), raising=False)
    trading._journal_write_order_intent("alice", _intent("coid-sync"))
    assert [i["client_order_id"] for i in saved] == ["coid-sync"]
