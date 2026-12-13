# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A cancelled SharpeCircuitBreaker loop can be started again.

``run()`` refuses a second start while ``_running`` is set. Cancelling the loop
raised out of ``asyncio.sleep`` (or returned from the ``except CancelledError``
arm) without clearing the flag, so on the process-wide singleton every later
``run()`` returned at once: after one cancel (a lifespan restart, a test) the
breaker never evaluated again and could not trip a model.
"""

from __future__ import annotations

import asyncio
import contextlib

import pytest

pytestmark = pytest.mark.unit


async def _start_and_cancel(cb) -> None:
    task = asyncio.create_task(cb.run())
    await asyncio.sleep(0.05)
    assert not task.done(), "the loop should still be running before the cancel"
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


@pytest.mark.parametrize("where", ["sleep", "evaluate"])
def test_the_loop_runs_again_after_it_was_cancelled(monkeypatch, where):
    import ml.sharpe_circuit_breaker as scb

    cb = scb.SharpeCircuitBreaker.__new__(scb.SharpeCircuitBreaker)
    cb._running = False

    async def evaluate():
        if where == "evaluate":
            await asyncio.sleep(3600)  # cancelled inside the try

    cb._evaluate_all = evaluate
    monkeypatch.setattr(scb, "EVAL_INTERVAL_S", 3600)

    async def scenario():
        await _start_and_cancel(cb)
        assert cb._running is False, "a cancelled loop left _running set"
        await _start_and_cancel(cb)

    asyncio.run(scenario())
