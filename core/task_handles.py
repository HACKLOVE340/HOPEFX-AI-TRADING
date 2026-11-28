# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One place that keeps a reference to a task it does not intend to await.

## Why this file is not called `background_tasks.py`

It was written into `core/background_tasks.py` first, which is where a name like this
would naturally go — and that module already exists: it is the trading server's long-running
price loops (`nuclear_price_bridge`, `price_stream_loop`), imported by `app.py:537` and
scheduled by `ai/schedules.py:239`. Writing here silently replaced the file, and
`scripts/ci/gate_broken_imports.py` reported the two dangling symbols before any test ran.
So: the name belongs to the loops, the helper lives beside them, and a new module in this
repository gets checked for a collision with `ls` before it gets written — the gate caught
this one, and nothing guarantees it catches the next.

## Why this exists

`loop.create_task(coro())` returns a Task, and the event loop keeps only a **weak**
reference to it. CPython says so in `asyncio`'s own docs: a task with no other
reference "may be garbage collected mid-execution, even if awaiting," because the loop
holds weak references to Tasks, which "will vanish while the task is still running."
The recommended remedy is the one line this module exists to stop every call site
from having to remember: *keep a strong reference to it.*

The repository already knew this, three times over and not everywhere.
`api/server.py:191` and `api/signals.py:423` both maintain a private `_HELD_TASKS` set
with `_t.add_done_callback(_HELD_TASKS.discard)`, and
`api/superadmin/nuclear_controls.py:48` maintains a second copy called
`_BACKGROUND_TASKS`. Meanwhile the sites whose loss actually costs money or
protection did not hold one at all — among them the write-ahead journal of a trader's
order intent (`api/trading.py`) and the coroutine that closes a position when a stop
loss breaches (`execution/sl_tp_monitor.py`), where the comment above the call spends
six lines explaining why a *duplicate* close must not happen and never mentions that
the close itself can disappear.

Two properties, then, not one:

* **Retained.** The task lives in a module-level set until it finishes. Nothing can
  collect a scheduled stop-loss close because a GC pass happened to land in between.
* **Heard from.** A completion callback reads `task.exception()` and logs it at ERROR.
  A discarded task whose coroutine raised prints nothing at all — asyncio only
  reports "Task exception was never retrieved" when the corpse is finalised, which is
  a traceback in a log line nobody was told to read, about a control that did not run.
  For the alert paths (`risk/circuit_breakers.py`, `risk/manager.py`) that failure mode
  was the whole story: the send fails, the task is never awaited, nothing is logged at
  the call site, and the operator's phone stays silent during the incident the
  breaker fired for.

`spawn()` runs the coroutine to completion synchronously when there is **no running
loop**, which is what those risk call sites already did by hand with `asyncio.run`.
"Fire and forget" is not an option in a thread that has no loop to forget into: the
work either happens before the function returns, or it does not happen, and the
difference is visible in the log.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

# TypeVar, not PEP 695 `def spawn[T]`: `tests.yml` runs this on 3.11 as well as 3.12,
# and the bracket syntax is a SyntaxError on the older interpreter.
_T = TypeVar("_T")

logger = logging.getLogger("hopefx.core.task_handles")

#: Strong references to every task handed out and not yet finished. Discarded by the
#: completion callback, so this cannot grow without bound: its size is the number of
#: tasks currently in flight, not the number ever created.
_HELD: set[asyncio.Task[Any]] = set()

#: Tests use this to wait for the in-flight work they scheduled rather than sleeping.
_completion_events: list[asyncio.Event] = []


def _note_completion(task: asyncio.Task[Any]) -> None:
    """Release the reference, and surface anything the task is carrying."""
    _HELD.discard(task)
    if task.cancelled():
        logger.debug("background task %s was cancelled", task.get_name())
        return
    exc = task.exception()
    if exc is not None:
        # ERROR, not warning: a control that failed is the failure mode this
        # repository's own rule 1 is about, and a warning scrolls past it.
        logger.error(
            "background task %s raised %s: %s",
            task.get_name(),
            type(exc).__name__,
            exc,
            exc_info=exc,
        )
    for event in list(_completion_events):
        event.set()


def spawn(
    coro: Coroutine[Any, Any, _T],
    *,
    name: str | None = None,
    on_error: Callable[[BaseException], None] | None = None,
    require_loop: bool = False,
) -> Any:
    """Run *coro* without abandoning it.

    With a running loop: schedule it, keep a strong reference until it finishes, and
    return the Task (callers that want to await it may; nobody has to).

    Without one: run it now and return its result, because a task scheduled on no loop
    is not delayed, it is lost. A caller that must not block should have been called
    from the event loop in the first place; `asyncio.run` is what the risk paths did
    inline before this helper existed, so the behaviour is unchanged, only shared.

    `require_loop=True` refuses instead of falling back, for coroutines that never end
    — a poll loop or a monitor. Running one of those synchronously would not be a
    degraded version of the same thing, it would be a hang: `asyncio.run(_start(rec))`
    inside a request handler returns only when the reconciler stops. `core/position_reconciler.py` and the brain loop in `core/startup_factories.py` pass it,
    so "no loop here" is an error raised at the call site where someone can see it
    rather than a frozen worker discovered later.

    `on_error` is offered for call sites that need to *do* something when a fire-and-
    forget unit of work fails — journal the failure, degrade a flag, page a human.
    Logging alone is not enough for money paths, and a caller that passes a handler
    still gets the log: the handler is additive, never a replacement, so a bug in the
    handler cannot silence the record.
    """
    task_name = name or getattr(coro, "__qualname__", "background-task")
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        if require_loop:
            coro.close()  # never schedule what cannot be awaited: silence is the bug
            raise RuntimeError(
                f"{task_name} needs a running event loop and none exists — refusing to "
                "run it synchronously, because this coroutine does not end"
            ) from None
        loop = None

    if loop is None:
        try:
            return asyncio.run(coro)
        except BaseException as exc:
            logger.error(
                "background work %s failed with no event loop to run on: %s",
                task_name,
                exc,
                exc_info=True,
            )
            if on_error is not None:
                try:
                    on_error(exc)
                except Exception:
                    logger.exception("on_error handler for %s itself raised", task_name)
            raise

    task: asyncio.Task[Any] = loop.create_task(coro, name=task_name)
    _HELD.add(task)
    task.add_done_callback(_note_completion)
    if on_error is not None:
        task.add_done_callback(lambda done, _handler=on_error: _call_on_error(done, _handler, task_name))
    return task


def _call_on_error(task: asyncio.Task[Any], handler: Callable[[BaseException], None], name: str) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is None:
        return
    try:
        handler(exc)
    except Exception:
        logger.exception("on_error handler for %s itself raised", name)


def pending() -> int:
    """How many spawned tasks are still in flight. For tests and for `/health`."""
    return len(_HELD)


async def drain(timeout: float = 5.0) -> bool:
    """Wait until nothing is in flight. Returns False if *timeout* elapsed first.

    Exists so a test that schedules a close, an alert or a journal write can assert on
    the *result* instead of on a `sleep(0.1)` that passes on an idle machine and flakes
    on a loaded one.
    """
    if not _HELD:
        return True
    event = asyncio.Event()
    _completion_events.append(event)
    try:
        while _HELD:
            try:
                await asyncio.wait_for(event.wait(), timeout=max(0.01, timeout))
            except TimeoutError:
                return False
            event.clear()
        return True
    finally:
        if event in _completion_events:
            _completion_events.remove(event)
