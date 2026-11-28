"""`RiskManager._send_telegram_alert` holds its alert until it is sent, and says when it fails.

On a running loop it did `loop.create_task(_send())` and dropped the task. The loop keeps
only a weak reference to a task, so an alert still in flight could be garbage-collected
before it was sent, and an alert whose send raised logged nothing here — the surrounding
`except` cannot see an exception raised inside a task. That is the drawdown-breach and
kill-switch notification path (`_trigger_kill_switch`, `_check_drawdown_thresholds`).

Nothing here changes what the risk manager decides; only whether its alert survives.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import weakref

import pytest

import notifications
from core import task_handles
from risk.manager import RiskManager


class _Engine:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.sent: list[tuple[str, str]] = []

    async def send_alert(self, level, message):
        await self.behaviour(self, level, message)


@pytest.fixture
def engine(monkeypatch):
    def install(behaviour):
        eng = _Engine(behaviour)
        monkeypatch.setattr(notifications, "get_alert_engine", lambda: eng)
        return eng

    return install


@pytest.fixture
def rm():
    return RiskManager(initial_balance=10000)


@pytest.mark.asyncio
async def test_an_in_flight_risk_alert_is_not_garbage_collected(engine, rm):
    loop = asyncio.get_running_loop()

    async def slow(eng, level, message):
        await loop.create_future()  # never resolved: the alert is "in flight"

    engine(slow)
    before = set(asyncio.all_tasks())
    rm._send_telegram_alert("KILL SWITCH", "drawdown limit breached")
    await asyncio.sleep(0)
    spawned = list(asyncio.all_tasks() - before)
    assert len(spawned) == 1, "the alert was not scheduled"
    ref = weakref.ref(spawned[0])
    del spawned
    gc.collect()
    task = ref()
    try:
        assert task is not None, "the risk alert was collected before it was sent"
    finally:
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_a_failed_risk_alert_is_logged_at_error(engine, rm, caplog):
    async def broken(eng, level, message):
        raise ConnectionError("telegram down")

    engine(broken)
    with caplog.at_level(logging.ERROR):
        rm._send_telegram_alert("KILL SWITCH", "drawdown limit breached")
        assert await task_handles.drain(2.0)
        for _ in range(3):
            await asyncio.sleep(0)
    # Not asyncio's own "Task exception was never retrieved": that is emitted only when
    # the abandoned task happens to be finalised, by a logger nobody routes for risk.
    errors = [
        r
        for r in caplog.records
        if r.levelno >= logging.ERROR and r.name != "asyncio" and "telegram down" in r.getMessage()
    ]
    assert errors, "a risk alert that failed to send was not reported at ERROR by the code that sent it"


@pytest.mark.asyncio
async def test_a_risk_alert_on_a_running_loop_is_sent(engine, rm):
    async def ok(eng, level, message):
        eng.sent.append((level, message))

    eng = engine(ok)
    rm._send_telegram_alert("KILL SWITCH", "drawdown limit breached")
    assert await task_handles.drain(2.0)
    for _ in range(3):
        await asyncio.sleep(0)
    assert eng.sent == [("warning", "KILL SWITCH: drawdown limit breached")]


def test_a_risk_alert_with_no_loop_is_sent_before_returning(engine, rm):
    async def ok(eng, level, message):
        eng.sent.append((level, message))

    eng = engine(ok)
    rm._send_telegram_alert("T", "b")
    assert eng.sent == [("warning", "T: b")]


def test_a_failing_risk_alert_with_no_loop_never_raises_into_risk(engine, rm):
    async def broken(eng, level, message):
        raise ConnectionError("telegram down")

    engine(broken)
    rm._send_telegram_alert("T", "b")  # must not raise
