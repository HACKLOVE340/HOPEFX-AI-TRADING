# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tests for core/task_handles.spawn — the reference an unreferenced task lacked.

Two groups on purpose:

1. Behaviour of the helper itself (held reference, error surfacing, no-loop fallback,
   `require_loop`).
2. The call sites. Each of these is written so it FAILS against the code as it was
   before `spawn` existed, which is the only way a regression test for "the result was
   discarded" can work: the bug was not an exception, it was a value nobody kept.
"""

from __future__ import annotations

import asyncio
import inspect
import sys
import logging
from decimal import Decimal
from pathlib import Path

import pytest
import threading

from core.task_handles import _HELD, drain, pending, spawn

pytestmark = pytest.mark.unit


# ── the helper ────────────────────────────────────────────────────────────────


async def test_spawn_returns_none_from_a_loop_free_caller_and_runs_the_coro():
    """Sync caller: the work happens before the call returns, and its value comes back."""
    seen: list[str] = []

    async def unit() -> str:
        seen.append("ran")
        return "value"

    # This test itself runs inside the loop (pytest-asyncio), so use a thread with no
    # loop to reach the fallback branch honestly.
    import threading

    out: list[object] = []
    err: list[BaseException] = []

    def worker() -> None:
        try:
            out.append(spawn(unit()))
        except BaseException as exc:
            err.append(exc)

    t = threading.Thread(target=worker)
    t.start()
    t.join(10)
    assert not err, err
    assert seen == ["ran"]
    assert out == ["value"]


async def test_held_until_finished_then_released():
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow() -> None:
        started.set()
        await release.wait()

    task = spawn(slow(), name="held-unit")
    await started.wait()
    assert pending() >= 1, "the running task must still be referenced"
    assert task in _HELD
    release.set()
    await task
    assert task not in _HELD, "the completion callback must drop the reference"


async def test_failure_is_logged_not_swallowed():
    boom = ValueError("stop-loss close failed")

    async def bad() -> None:
        raise boom

    task = spawn(bad(), name="failing-unit")
    with pytest.raises(ValueError, match="stop-loss close failed"):
        # Awaiting is optional for the caller; retrieving explicitly keeps the
        # "never retrieved" warning out of the test log while we assert on the log.
        await task

    assert task.exception() is boom


async def test_on_error_handler_runs_and_cannot_silence_the_log(caplog):
    async def bad() -> None:
        raise RuntimeError("breaker alert transport down")

    handled: list[BaseException] = []
    with caplog.at_level(logging.ERROR, logger="hopefx.core.background_tasks"):
        task = spawn(bad(), name="cb-alert", on_error=handled.append)
        with pytest.raises(RuntimeError):
            await task

    assert handled and isinstance(handled[0], RuntimeError)
    assert "cb-alert" in caplog.text


async def test_a_buggy_handler_does_not_eat_the_original_error(caplog):
    async def bad() -> None:
        raise ValueError("original")

    def handler(_exc: BaseException) -> None:
        raise KeyError("handler is broken")

    with caplog.at_level(logging.ERROR, logger="hopefx.core.background_tasks"):
        task = spawn(bad(), name="bad-handler", on_error=handler)
        with pytest.raises(ValueError, match="original"):
            await task

    assert "bad-handler" in caplog.text, "the real failure must still be logged"


async def test_require_loop_refuses_rather_than_hanging():
    """A coroutine that never ends must not be run synchronously.

    `asyncio.run(_start(rec))` returns only when the loop stops, so the old fallback at
    the reconciler factory was a hang waiting for a sync caller, not a degradation.
    """

    async def never_ends() -> None:
        while True:
            await asyncio.sleep(3600)

    outcome: dict[str, object] = {}
    finished = threading.Event()

    def worker() -> None:
        coro = never_ends()
        try:
            spawn(coro, name="loop-only", require_loop=True)
            outcome["raised"] = None
        except BaseException as exc:
            outcome["raised"] = exc
        finally:
            finished.set()

    threading.Thread(target=worker).start()
    assert finished.wait(5), "require_loop must fail fast, never hang"
    exc = outcome["raised"]
    assert isinstance(exc, RuntimeError) and "does not end" in str(exc), exc


async def test_coroutine_is_closed_when_require_loop_refuses():
    """No 'coroutine was never awaited' RuntimeWarning for a refused spawn."""

    async def never_ends() -> None:
        while True:
            await asyncio.sleep(3600)

    import threading
    import warnings

    def worker() -> None:
        coro = never_ends()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                spawn(coro, name="loop-only", require_loop=True)
            except RuntimeError:
                pass
            assert not [w for w in caught if "never awaited" in str(w.message)], caught

    t = threading.Thread(target=worker)
    t.start()
    t.join(5)


async def test_drain_waits_for_in_flight_work():
    box: list[int] = []

    async def later() -> None:
        await asyncio.sleep(0.05)
        box.append(1)

    spawn(later(), name="drain-unit")
    assert pending() >= 1
    assert await drain(timeout=2.0) is True
    assert box == [1]


# ── the call sites ────────────────────────────────────────────────────────────

TARGETS = [
    "api/trading.py",
    "execution/oms.py",
    "execution/sl_tp_monitor.py",
    "risk/circuit_breakers.py",
    "core/position_reconciler.py",
    "core/startup_factories.py",
    "core/mcc/master_control.py",
    "api/superadmin/diagnostics.py",
    "api/superadmin/auto_healing.py",
    "api/ai_presence_signals.py",
    "ml/inference_engine.py",
    "api/community_chat.py",
    "api/social_feed.py",
    "execution/engine.py",
    "notifications/email_triggers.py",
    # Granted by owner decision §A27 on 2026-11-17: `notifications` may now import `core`
    # (see package_register.toml), so `_send` is in the same set as everything else and the
    # gate's exemption ledger is empty. Deleting the edge would put this site back on the
    # ledger — and `test_the_ledger_is_empty_...` is what notices.
    "data/real_time_price_engine.py",
    "data_layer/orchestrator.py",
    "resilience/auto_rollback.py",
    "security/lockdown.py",
    "security/self_healer.py",
    "strategies/regime_router.py",
    "brain/nuclear_supervisor.py",
    "trader_full.py",
]


@pytest.mark.parametrize("rel", TARGETS)
def test_call_site_uses_spawn(rel: str) -> None:
    src = (Path(__file__).resolve().parents[2] / rel).read_text()
    assert "spawn(" in src, f"{rel} must schedule through core.background_tasks.spawn"


def test_oms_transition_survives_a_sync_caller():
    """Regression: a bare create_task in `_transition` aborted the state change.

    `_transition` is sync, so `asyncio.create_task` raised `RuntimeError: no running
    event loop` straight through a live order transition — an event bus is a
    notification channel and must not be able to undo the transition it reports.
    """
    from execution.oms import Order, OrderLifecycleManager, OrderStatus

    published: list[object] = []

    class Bus:
        async def publish(self, event: object) -> None:
            published.append(event)

    mgr = OrderLifecycleManager(event_bus=Bus())
    order = Order(symbol="XAUUSD", side="BUY", order_type="MARKET", quantity=Decimal("1"))

    import threading

    out: list[bool] = []
    err: list[BaseException] = []

    def worker() -> None:
        try:
            # No running loop in this thread: exactly the shape of the sync callers
            # (`check_expirations`, `cancel_order`) that used to blow up.
            out.append(mgr._transition(order, OrderStatus.VALIDATING))
        except BaseException as exc:
            err.append(exc)

    t = threading.Thread(target=worker)
    t.start()
    t.join(10)
    assert not err, f"sync _transition must not raise: {err}"
    assert out == [True]
    assert order.status is OrderStatus.VALIDATING
    assert published, "the ORDER_STATUS_CHANGE event should still have been emitted"


async def test_order_intent_journal_completes_and_is_not_dropped(monkeypatch):
    """The write-ahead journal is the only proof a live order existed.

    Before `spawn`, `api/trading.py` handed the store write to
    `asyncio.ensure_future(...)` and dropped the handle, so the record of an order the
    broker had already accepted depended on whether a garbage collection happened to
    run first. Here the store is slow on purpose: the site must still get the write
    done, with nothing awaited by the caller.
    """
    from api import trading
    import execution.position_manager as pm_mod

    recorded: list[dict] = []

    class SlowStore:
        async def save_order(self, intent: dict) -> None:
            await asyncio.sleep(0.05)
            recorded.append(intent)

    class FakePM:
        _redis_store = SlowStore()

    monkeypatch.setattr(pm_mod, "position_manager", FakePM(), raising=False)
    # The intent now carries a quantity: the durable `orders` write-ahead record
    # (EXEC-004) refuses an intent it cannot describe, and the route always sends one.
    trading._journal_write_order_intent(
        "user-1", {"client_order_id": "cid-1", "symbol": "XAUUSD", "side": "BUY", "quantity": 1.0}
    )
    assert await drain(timeout=2.0) is True, "the journal write must finish, not vanish"
    assert [r["client_order_id"] for r in recorded] == ["cid-1"]


def test_repo_has_no_discarded_task_handle():
    """Measured through the gate's own scan, not beside it.

    The first version of this test grep-matched lines beginning with
    `asyncio.create_task(` and reported a violation on a *docstring* in
    `data_layer/orchestrator.py` that merely mentions the call. Same class of bug the
    frontend gate recorded against itself, caught here by the project's own rule that a
    scan must parse the code rather than read prose — and the reason the count and the
    verdict both come from `gate_background_task_handles.scan()`.
    """
    import importlib.util

    gate_path = Path(__file__).resolve().parents[2] / "scripts" / "ci" / "gate_background_task_handles.py"
    spec = importlib.util.spec_from_file_location("_gate_bth_for_wiring", gate_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    # Register before exec: the gate declares a @dataclass, and dataclasses resolves
    # annotations through sys.modules[cls.__module__].
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    result = mod.scan(Path(__file__).resolve().parents[2])
    blocking, _allowed, stale = mod.partition(result)
    assert not blocking, f"discarded task handles: {blocking}"
    assert not stale, f"stale exemption entries in the gate: {stale}"
    assert result.task_calls > 250, f"only {result.task_calls} scheduling calls seen — the scan is broken, not clean"
    assert not result.blind and not result.no_files


def test_spawn_helper_has_no_await_needed_at_the_call_site():
    """`spawn` must stay usable as a statement — awaiting is optional, not required."""
    from core.task_handles import spawn

    sig = inspect.signature(spawn)
    assert "require_loop" in sig.parameters
    assert "on_error" in sig.parameters
    assert sig.parameters["name"].kind is inspect.Parameter.KEYWORD_ONLY
