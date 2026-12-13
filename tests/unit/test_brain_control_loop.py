# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The brain's control loop and its fire-and-forget tasks (brain/brain.py).

`resume()` and `emergency_stop()` are synchronous methods that schedule a
coroutine. Their tasks are held in the module-level ``_HELD_TASKS`` set until
they finish. `dominate()` is the main loop: circuit-open, paused, cycle error,
cancellation and fatal-error branches are each driven here with the cycle
helpers mocked, so the loop's own control flow is what gets measured.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

import brain.brain as brain_mod
from brain.brain import HOPEFXBrain, SystemState

pytestmark = pytest.mark.unit


@pytest.fixture
def brain():
    b = HOPEFXBrain(config={"max_decision_history": 100})
    b._cleanup = AsyncMock()
    b._safe_notify = AsyncMock()
    b._handle_cycle_error = AsyncMock()
    b._handle_circuit_open = AsyncMock()
    b._maintain_cycle_timing = AsyncMock()
    b._execute_emergency_stop = AsyncMock()
    b._execute_cycle = AsyncMock()
    return b


async def _settle():
    """Let scheduled tasks run and their done-callbacks fire."""
    for _ in range(5):
        await asyncio.sleep(0)


# ── resume(): the task that moves the system back to RUNNING ─────────────────


@pytest.mark.asyncio
async def test_resume_clears_pause_and_returns_to_running(brain):
    brain._paused = True
    brain.state.system_state = SystemState.PAUSED
    brain.resume()
    assert brain._paused is False
    await _settle()
    assert brain.state.system_state == SystemState.RUNNING


@pytest.mark.asyncio
async def test_resume_holds_its_task_until_it_finishes_then_releases_it(brain):
    brain.resume()
    held = [t for t in brain_mod._HELD_TASKS]
    assert len(held) == 1
    assert not held[0].done()
    await _settle()
    assert held[0].done()
    assert held[0] not in brain_mod._HELD_TASKS


@pytest.mark.asyncio
async def test_resume_announces_the_change(brain):
    brain.resume()
    await _settle()
    assert brain._safe_notify.await_count == 1
    assert brain._safe_notify.await_args.args == ("info", "Trading resumed", {})


# ── emergency_stop(): the flag is set now, cleanup runs as a held task ───────


@pytest.mark.asyncio
async def test_emergency_stop_sets_the_flag_and_schedules_the_stop(brain):
    brain.emergency_stop()
    assert brain._emergency_stop is True
    await _settle()
    brain._execute_emergency_stop.assert_awaited_once()


@pytest.mark.asyncio
async def test_emergency_stop_task_is_held_until_done(brain):
    brain.emergency_stop()
    held = list(brain_mod._HELD_TASKS)
    assert len(held) == 1
    await _settle()
    assert held[0].done()
    assert not brain_mod._HELD_TASKS


def test_emergency_stop_without_a_running_loop_sets_the_flag_and_does_not_raise(brain):
    # No loop to schedule on: the flag must still be set and the caller not raised at.
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # the unawaited coroutine
        brain.emergency_stop()
    assert brain._emergency_stop is True


# ── dominate(): the main loop ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_dominate_runs_one_cycle_then_cleans_up_when_stopped(brain):
    def stop_after_one(*_a, **_k):
        brain._running = False

    brain._execute_cycle.side_effect = stop_after_one
    brain._circuit_breaker = MagicMock(is_open=False, record_success=AsyncMock())

    await brain.dominate()

    brain._execute_cycle.assert_awaited_once()
    brain._circuit_breaker.record_success.assert_awaited_once()
    brain._maintain_cycle_timing.assert_awaited_once()
    brain._cleanup.assert_awaited_once()
    assert brain.state.system_state == SystemState.RUNNING


@pytest.mark.asyncio
async def test_dominate_handles_an_open_circuit_instead_of_cycling(brain):
    def stop(*_a, **_k):
        brain._running = False

    brain._circuit_breaker = MagicMock(is_open=True, record_success=AsyncMock())
    brain._handle_circuit_open.side_effect = stop

    await brain.dominate()

    assert brain._handle_circuit_open.await_count == 1
    assert brain._execute_cycle.await_count == 0


@pytest.mark.asyncio
async def test_dominate_sleeps_while_paused_and_skips_the_cycle(brain, monkeypatch):
    sleeps = []

    async def fake_sleep(delay, *_a, **_k):
        sleeps.append(delay)
        brain._running = False

    monkeypatch.setattr(brain_mod.asyncio, "sleep", fake_sleep)
    brain._circuit_breaker = MagicMock(is_open=False, record_success=AsyncMock())
    brain._paused = True

    await brain.dominate()

    assert sleeps == [0.1]
    assert brain._execute_cycle.await_count == 0


@pytest.mark.asyncio
async def test_dominate_routes_a_cycle_error_to_the_error_handler(brain):
    error = RuntimeError("feed dropped")

    def fail_then_stop(*_a, **_k):
        brain._running = False
        raise error

    brain._execute_cycle.side_effect = fail_then_stop
    brain._circuit_breaker = MagicMock(is_open=False, record_success=AsyncMock())

    await brain.dominate()

    assert brain._handle_cycle_error.await_count == 1
    assert brain._handle_cycle_error.await_args.args == (error,)
    assert brain._circuit_breaker.record_success.await_count == 0
    brain._cleanup.assert_awaited_once()


@pytest.mark.asyncio
async def test_dominate_stops_quietly_on_cancellation_inside_a_cycle(brain):
    brain._execute_cycle.side_effect = asyncio.CancelledError()
    brain._circuit_breaker = MagicMock(is_open=False, record_success=AsyncMock())

    await brain.dominate()  # the inner handler breaks out; nothing propagates

    assert brain._handle_cycle_error.await_count == 0
    brain._cleanup.assert_awaited_once()


@pytest.mark.asyncio
async def test_dominate_fatal_error_triggers_the_emergency_stop(brain):
    brain._circuit_breaker = MagicMock(is_open=False, record_success=AsyncMock())
    brain._running = True

    def stop_and_break(*_a, **_k):
        brain._running = False

    brain._execute_cycle.side_effect = stop_and_break
    brain._maintain_cycle_timing.side_effect = ValueError("timing corrupt")

    await brain.dominate()

    brain._execute_emergency_stop.assert_awaited_once()
    brain._cleanup.assert_awaited_once()
