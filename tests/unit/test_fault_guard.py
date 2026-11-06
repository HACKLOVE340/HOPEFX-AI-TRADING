"""tests/unit/test_fault_guard.py

Behaviour of utils/fault_guard.py: the per-module circuit breaker (CLOSED /
OPEN / HALF_OPEN), heartbeat staleness, the background monitor, and the breach
publisher. The event bus is replaced by a recorder so no test touches Redis.

Each test pins one observable behaviour. Thresholds are monkeypatched on the
module, because the module reads them at call time.
"""

from __future__ import annotations

import asyncio
import logging
import time

import pytest

import utils.fault_guard as fg


class _RecordingBus:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.fail = False

    async def publish_breach(self, payload: dict) -> None:
        if self.fail:
            raise RuntimeError("bus unavailable")
        self.events.append(payload)


@pytest.fixture
def bus(monkeypatch: pytest.MonkeyPatch) -> _RecordingBus:
    recorder = _RecordingBus()
    monkeypatch.setattr(fg, "bus", recorder)
    return recorder


@pytest.fixture
def guard(bus: _RecordingBus) -> fg.FaultGuard:
    g = fg.FaultGuard()
    g.register("m")
    return g


async def _let_background_tasks_run() -> None:
    # Breach publishing runs as a task; a few yields let it complete.
    for _ in range(5):
        await asyncio.sleep(0)


async def _failing_call(g: fg.FaultGuard, message: str = "boom") -> None:
    with pytest.raises(ValueError):
        async with g.protect("m"):
            raise ValueError(message)


async def _succeeding_call(g: fg.FaultGuard) -> None:
    async with g.protect("m"):
        pass


async def _trip(g: fg.FaultGuard) -> None:
    for _ in range(fg.FAILURE_THRESHOLD):
        await _failing_call(g)


# ── registration and pass-through ─────────────────────────────────────────────


def test_register_is_idempotent_and_keeps_existing_state(guard: fg.FaultGuard) -> None:
    guard._modules["m"].failures = 2
    guard.register("m")
    assert guard._modules["m"].failures == 2


def test_an_unregistered_module_is_healthy_and_reports_unknown(guard: fg.FaultGuard) -> None:
    assert guard.is_healthy("nope") is True
    assert guard.state_of("nope") == "UNKNOWN"


async def test_an_unregistered_module_passes_calls_through(guard: fg.FaultGuard) -> None:
    async with guard.protect("nope"):
        ran = True
    assert ran


async def test_an_unregistered_module_failure_is_not_suppressed(guard: fg.FaultGuard) -> None:
    with pytest.raises(ValueError):
        async with guard.protect("nope"):
            raise ValueError("boom")


# ── circuit breaker ───────────────────────────────────────────────────────────


async def test_a_success_resets_the_failure_count(guard: fg.FaultGuard) -> None:
    await _failing_call(guard)
    await _failing_call(guard)
    await _succeeding_call(guard)
    assert guard._modules["m"].failures == 0
    assert guard.state_of("m") == "CLOSED"


async def test_the_circuit_trips_after_the_threshold_and_publishes(guard: fg.FaultGuard, bus: _RecordingBus) -> None:
    await _trip(guard)
    assert guard.state_of("m") == "OPEN"
    assert guard.is_healthy("m") is False
    assert guard._modules["m"].total_trips == 1
    await _let_background_tasks_run()
    assert [e["reason"] for e in bus.events] == ["circuit_tripped"]
    assert bus.events[0]["module"] == "m"
    assert bus.events[0]["state"] == "OPEN"


async def test_failures_below_the_threshold_do_not_trip(guard: fg.FaultGuard) -> None:
    for _ in range(fg.FAILURE_THRESHOLD - 1):
        await _failing_call(guard)
    assert guard.state_of("m") == "CLOSED"
    assert guard.is_healthy("m") is True


async def test_an_open_circuit_rejects_calls_until_recovery(
    guard: fg.FaultGuard, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fg, "RECOVER_S", 3600.0)
    await _trip(guard)
    with pytest.raises(RuntimeError, match="circuit OPEN"):
        async with guard.protect("m"):
            pass


async def test_a_successful_probe_after_recovery_closes_the_circuit(
    guard: fg.FaultGuard, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fg, "RECOVER_S", 0.0)
    await _trip(guard)
    await _succeeding_call(guard)
    assert guard.state_of("m") == "CLOSED"
    assert guard._modules["m"].total_recoveries == 1
    assert guard._modules["m"].probe_in_flight is False


async def test_a_failed_probe_reopens_the_circuit_and_publishes_probe_failed(
    guard: fg.FaultGuard, bus: _RecordingBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fg, "RECOVER_S", 0.0)
    await _trip(guard)
    await _failing_call(guard, "still broken")
    assert guard.state_of("m") == "OPEN"
    assert guard._modules["m"].total_trips == 2
    await _let_background_tasks_run()
    reasons = [e["reason"] for e in bus.events]
    assert reasons == ["circuit_tripped", "probe_failed"]
    assert bus.events[-1]["detail"] == "still broken"


# ── heartbeats ────────────────────────────────────────────────────────────────


def test_a_heartbeat_refreshes_the_timestamp(guard: fg.FaultGuard) -> None:
    guard._modules["m"].last_heartbeat = time.monotonic() - 1000
    guard.heartbeat("m")
    assert time.monotonic() - guard._modules["m"].last_heartbeat < 5


def test_a_heartbeat_for_an_unknown_module_is_ignored(guard: fg.FaultGuard) -> None:
    guard.heartbeat("nope")
    assert "nope" not in guard._modules


async def test_a_stale_heartbeat_publishes_a_timeout(
    guard: fg.FaultGuard, bus: _RecordingBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fg, "HEARTBEAT_TIMEOUT_S", 60.0)
    guard._modules["m"].last_heartbeat = time.monotonic() - 500
    await guard._check_heartbeats()
    await _let_background_tasks_run()
    assert [e["reason"] for e in bus.events] == ["heartbeat_timeout"]


async def test_a_fresh_heartbeat_publishes_nothing(guard: fg.FaultGuard, bus: _RecordingBus) -> None:
    guard.heartbeat("m")
    await guard._check_heartbeats()
    assert bus.events == []


async def test_the_monitor_loop_checks_heartbeats_until_stopped(
    guard: fg.FaultGuard, bus: _RecordingBus, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fg, "MONITOR_INTERVAL_S", 0.001)
    monkeypatch.setattr(fg, "HEARTBEAT_TIMEOUT_S", 0.0)
    guard._modules["m"].last_heartbeat = time.monotonic() - 10
    task = asyncio.create_task(guard.run())
    await asyncio.sleep(0.05)
    await guard.stop()
    await asyncio.wait_for(task, timeout=2)
    assert guard._running is False
    assert any(e["reason"] == "heartbeat_timeout" for e in bus.events)


# ── breach publisher ──────────────────────────────────────────────────────────


async def test_a_publish_failure_is_logged_and_not_raised(
    guard: fg.FaultGuard, bus: _RecordingBus, caplog: pytest.LogCaptureFixture
) -> None:
    bus.fail = True
    with caplog.at_level(logging.WARNING, logger=fg.logger.name):
        await guard._publish_breach("m", "circuit_tripped", "x")
    assert "breach publish failed" in caplog.text


# ── metrics ───────────────────────────────────────────────────────────────────


async def test_metrics_reports_each_module(guard: fg.FaultGuard) -> None:
    await _trip(guard)
    snapshot = guard.metrics()
    assert snapshot["m"]["state"] == "OPEN"
    assert snapshot["m"]["failures"] == fg.FAILURE_THRESHOLD
    assert snapshot["m"]["total_trips"] == 1
    assert snapshot["m"]["total_recoveries"] == 0
    assert isinstance(snapshot["m"]["heartbeat_age_s"], float)


async def test_stop_clears_the_running_flag(guard: fg.FaultGuard) -> None:
    guard._running = True
    await guard.stop()
    assert guard._running is False


async def test_a_breach_publish_is_held_until_it_completes(guard: fg.FaultGuard, bus: _RecordingBus) -> None:
    """asyncio keeps only weak references to tasks. The publish must be held in
    the module set while it runs, and released once it has finished."""
    held_during: list[int] = []

    original = bus.publish_breach

    async def slow_publish(payload: dict) -> None:
        held_during.append(len(fg._HELD_TASKS))
        await original(payload)

    bus.publish_breach = slow_publish  # type: ignore[method-assign]
    await _trip(guard)
    await _let_background_tasks_run()
    assert held_during and held_during[0] >= 1
    assert set() == fg._HELD_TASKS
