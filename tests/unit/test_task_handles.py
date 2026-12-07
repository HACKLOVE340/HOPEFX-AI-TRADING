"""Behaviour of `core.task_handles.spawn`: retained, heard from, never silently lost.

Each test names the property it protects. The module exists because a task the loop
holds only weakly can be collected mid-flight, and a discarded task that raised prints
nothing at the call site; these tests pin both halves and the no-loop fallback.
"""

from __future__ import annotations

import asyncio
import logging

import pytest

from core import task_handles
from core.task_handles import drain, pending, spawn


@pytest.fixture(autouse=True)
def _clean_registry():
    task_handles._HELD.clear()
    task_handles._completion_events.clear()
    yield
    task_handles._HELD.clear()
    task_handles._completion_events.clear()


async def _value(v):
    return v


async def _boom(msg="exploded"):
    raise ValueError(msg)


def test_without_a_loop_the_work_runs_now_and_returns_its_result():
    assert spawn(_value(42), name="sync-value") == 42
    assert pending() == 0


def test_without_a_loop_a_failure_is_logged_handled_and_reraised(caplog):
    seen: list[BaseException] = []
    with caplog.at_level(logging.ERROR, logger="hopefx.core.task_handles"):
        with pytest.raises(ValueError, match="exploded"):
            spawn(_boom(), name="sync-fail", on_error=seen.append)
    assert len(seen) == 1 and isinstance(seen[0], ValueError)
    assert any("sync-fail" in r.getMessage() for r in caplog.records)


def test_without_a_loop_a_raising_handler_cannot_hide_the_original_failure(caplog):
    def bad_handler(_exc):
        raise RuntimeError("handler broke")

    with caplog.at_level(logging.ERROR, logger="hopefx.core.task_handles"):
        with pytest.raises(ValueError):
            spawn(_boom(), name="sync-bad-handler", on_error=bad_handler)
    messages = [r.getMessage() for r in caplog.records]
    assert any("on_error handler for sync-bad-handler itself raised" in m for m in messages)


def test_require_loop_refuses_and_closes_the_coroutine():
    coro = _value(1)
    with pytest.raises(RuntimeError, match="needs a running event loop"):
        spawn(coro, name="monitor", require_loop=True)
    # A closed coroutine cannot be resumed; an un-closed one would warn "never awaited".
    with pytest.raises(RuntimeError):
        coro.send(None)


def test_with_a_loop_the_task_is_held_until_it_finishes():
    async def scenario():
        gate = asyncio.Event()

        async def waits():
            await gate.wait()
            return "done"

        task = spawn(waits(), name="held")
        assert isinstance(task, asyncio.Task)
        assert task in task_handles._HELD
        assert pending() == 1
        gate.set()
        assert await drain(timeout=2.0) is True
        assert pending() == 0
        return task.result()

    assert asyncio.run(scenario()) == "done"


def test_with_a_loop_a_failure_is_logged_at_error_and_handed_to_on_error(caplog):
    seen: list[BaseException] = []

    async def scenario():
        spawn(_boom("async-fail"), name="alert-send", on_error=seen.append)
        assert await drain(timeout=2.0) is True

    with caplog.at_level(logging.ERROR, logger="hopefx.core.task_handles"):
        asyncio.run(scenario())
    assert [str(e) for e in seen] == ["async-fail"]
    assert any("alert-send raised ValueError" in r.getMessage() for r in caplog.records)


def test_with_a_loop_a_raising_handler_is_itself_logged(caplog):
    def bad_handler(_exc):
        raise RuntimeError("nope")

    async def scenario():
        spawn(_boom(), name="async-bad-handler", on_error=bad_handler)
        await drain(timeout=2.0)
        await asyncio.sleep(0)

    with caplog.at_level(logging.ERROR, logger="hopefx.core.task_handles"):
        asyncio.run(scenario())
    assert any("on_error handler for async-bad-handler itself raised" in r.getMessage() for r in caplog.records)


def test_a_successful_task_does_not_call_on_error():
    seen: list[BaseException] = []

    async def scenario():
        spawn(_value(1), name="fine", on_error=seen.append)
        await drain(timeout=2.0)
        await asyncio.sleep(0)

    asyncio.run(scenario())
    assert seen == []


def test_a_cancelled_task_is_released_and_not_reported_as_a_failure(caplog):
    seen: list[BaseException] = []

    async def scenario():
        task = spawn(asyncio.sleep(10), name="cancel-me", on_error=seen.append)
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0)
        return pending()

    with caplog.at_level(logging.ERROR, logger="hopefx.core.task_handles"):
        assert asyncio.run(scenario()) == 0
    assert seen == []
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_drain_reports_a_timeout_instead_of_pretending_the_work_finished():
    async def scenario():
        gate = asyncio.Event()
        task = spawn(gate.wait(), name="slow")
        finished = await drain(timeout=0.05)
        gate.set()
        await task
        return finished

    assert asyncio.run(scenario()) is False


def test_drain_with_nothing_in_flight_returns_immediately():
    assert asyncio.run(drain(timeout=0.01)) is True


def test_the_default_name_comes_from_the_coroutine():
    async def scenario():
        task = spawn(_value(3))
        await drain(timeout=2.0)
        return task.get_name()

    assert "_value" in asyncio.run(scenario())
