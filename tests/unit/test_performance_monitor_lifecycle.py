"""Cancellation and duplicate startup must not leave phantom monitor loops."""

import asyncio
import contextlib

import pytest

from ml.performance_monitor import ModelPerformanceMonitor


@pytest.mark.asyncio
@pytest.mark.parametrize("during_evaluation", [False, True])
async def test_cancelled_monitor_reports_stopped_and_can_restart(monkeypatch, during_evaluation):
    monitor = ModelPerformanceMonitor()
    entered = asyncio.Event()
    blocked = asyncio.Event()

    async def evaluate():
        entered.set()
        if during_evaluation:
            await blocked.wait()

    monkeypatch.setattr(monitor, "_evaluate", evaluate)
    task = asyncio.create_task(monitor.run())
    try:
        await asyncio.wait_for(entered.wait(), 1)
        await asyncio.sleep(0)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        assert monitor.status()["running"] is False
        entered.clear()
        task = asyncio.create_task(monitor.run())
        await asyncio.wait_for(entered.wait(), 1)
        assert monitor.status()["running"] is True
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@pytest.mark.asyncio
@pytest.mark.parametrize("stop_before_duplicate", [False, True])
async def test_pending_monitor_loop_retains_exclusive_ownership(monkeypatch, stop_before_duplicate):
    monitor = ModelPerformanceMonitor()
    entered = asyncio.Event()
    release = asyncio.Event()
    evaluations = 0

    async def evaluate():
        nonlocal evaluations
        evaluations += 1
        entered.set()
        await release.wait()

    monkeypatch.setattr(monitor, "_evaluate", evaluate)
    first = asyncio.create_task(monitor.run())
    second = None
    try:
        await asyncio.wait_for(entered.wait(), 1)
        if stop_before_duplicate:
            monitor.stop()
        second = asyncio.create_task(monitor.run())
        await asyncio.sleep(0)
        assert second.done(), "a pending owner must refuse a second evaluation loop"
        assert evaluations == 1
    finally:
        for task in (first, second):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
