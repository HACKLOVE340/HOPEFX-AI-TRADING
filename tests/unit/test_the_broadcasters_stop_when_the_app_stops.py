"""The live WS broadcasters must stop when the application stops.

Found while repairing F-33: a `TestClient` teardown could sit for two minutes
instead of returning. The reason was not the test. `api/ws_live.start_broadcasters()`
had **no counterpart** — nothing ever stopped those five tasks, so the only thing
that ended them was the interpreter destroying the event loop — and
`_broadcaster_done_callback` restarted any task that ended without being
*cancelled*, including one that ended because shutdown was underway. A task
created after the loop has taken its cancellation snapshot is a task nobody
cancels, which is how a process that should exit in a second waits out `SIGTERM`.

The controls below are the three claims that repair makes:

* `stop_broadcasters()` cancels what is running and reports what would not stop,
  by name, inside a deadline — it never waits indefinitely;
* nothing is restarted once shutdown has begun;
* the application's own shutdown path calls it, proven by running the assembled
  app rather than by reading its source.

Every claim here can fail: the first round of this file was written against a
`stop_broadcasters()` that returned before its tasks finished, and the assembled
app test fails as soon as the call is removed from `app.py`.
"""

from __future__ import annotations

import asyncio
import os

import pytest

pytestmark = pytest.mark.unit

# Same reason as the review-surface suite: the default limit's counter is
# Redis-backed and shared across processes, and these controls assert on status
# codes for a handful of requests — they would otherwise fail on a machine where a
# browser pass had just run, for a reason that has nothing to do with the code.
os.environ["RATE_LIMIT_DEFAULT_ENABLED"] = "false"


def _stop_and_collect(loop, coro):
    """Run one coroutine on a loop we own, so nothing leaks between tests."""
    return loop.run_until_complete(coro)


@pytest.fixture(autouse=True)
def _restore_broadcaster_module_state():
    """Leave the module's globals as they were found.

    The broadcaster registry is process-global by design (the app starts it from
    its lifespan), so a test that leaves a fake spec behind would change what the
    assembled app starts.
    """
    from api import ws_live

    specs, tasks, stopping = ws_live._BROADCASTER_SPECS, ws_live._broadcaster_tasks, ws_live._broadcasters_stopping
    try:
        yield
    finally:
        for task in list(ws_live._broadcaster_tasks):
            if not task.done():
                task.cancel()
        ws_live._BROADCASTER_SPECS = specs
        ws_live._broadcaster_tasks = tasks
        ws_live._broadcasters_stopping = stopping


def _install_broadcaster(ws_live_module, name: str, coro_fn):
    """Put ONE broadcaster under test, registered exactly as `start_broadcasters` does.

    `start_broadcasters()` assigns the five production specs itself, so a test
    cannot simply replace the spec list and then start: it would get the real five
    back. This installs the same pair of globals and the same done-callback the
    production path installs, under a **real spec name** — which is what makes the
    restart controls meaningful, because the callback looks its restart coroutine
    up by name and would otherwise find nothing to restart whether the shutdown
    guard existed or not.
    """
    loop = asyncio.get_running_loop()
    # A running broadcaster implies an application that has started, and
    # `start_broadcasters()` clears the shutdown flag when it runs. Setting it here
    # is what makes these tests independent of the order modules run in: the
    # assembled-app control in this same file leaves the flag set after its
    # lifespan exits, and without this line a later restart control would fail for
    # a reason that has nothing to do with the code it tests.
    ws_live_module._broadcasters_stopping = False
    ws_live_module._BROADCASTER_SPECS = [(name, coro_fn)]
    task = loop.create_task(coro_fn(), name=name)
    task.add_done_callback(ws_live_module._broadcaster_done_callback)
    ws_live_module._broadcaster_tasks = [task]
    return task


# ── Stopping ─────────────────────────────────────────────────────────────────


def test_a_started_broadcaster_stops_and_is_reported_as_stopped():
    from api import ws_live

    async def scenario():
        async def _forever() -> None:
            while True:
                await asyncio.sleep(3600)

        task = _install_broadcaster(ws_live, "price_broadcaster", _forever)
        await asyncio.sleep(0)
        started = [t for t in ws_live._broadcaster_tasks if not t.done()]
        assert started == [task], "the fixture broadcaster did not start"

        stragglers = await ws_live.stop_broadcasters(timeout=5)

        assert stragglers == [], f"a task that sleeps on a cancellation boundary should stop: {stragglers}"
        assert all(t.done() for t in started), "stop_broadcasters returned before its tasks finished"

    asyncio.new_event_loop().run_until_complete(scenario())


def test_a_broadcaster_that_refuses_to_stop_is_named_and_does_not_hold_shutdown():
    """A straggler is reported, never waited on indefinitely."""
    from api import ws_live

    async def scenario():
        async def _stubborn() -> None:
            while True:
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    # Genuinely refuses: `uncancel()` is the documented way for a
                    # task to decline a cancellation, and it is what a client that
                    # catches `CancelledError` and carries on looks like from the
                    # outside. (A coroutine that merely swallows the exception once
                    # is still stopped by the next await — measured while writing
                    # this, which is why the control uses `uncancel`.)
                    task = asyncio.current_task()
                    if task is not None:
                        task.uncancel()
                    continue

        task = _install_broadcaster(ws_live, "signal_broadcaster", _stubborn)
        # Let it reach its first suspension point first: a task cancelled before it
        # has ever run is a different case (CPython throws the cancellation into
        # the coroutine's first step and the task still ends cancelled), and a
        # broadcaster that is running when the app stops is the case that hangs.
        await asyncio.sleep(0)
        loop = asyncio.get_running_loop()

        started = loop.time()
        stragglers = await ws_live.stop_broadcasters(timeout=0.4)
        waited = loop.time() - started

        assert stragglers == ["signal_broadcaster"], f"the straggler must be named: {stragglers}"
        assert waited < 3, f"the deadline must bound the wait, waited {waited:.1f}s"
        task.cancel()  # leave nothing running for the next test

    asyncio.new_event_loop().run_until_complete(scenario())


def test_stopping_before_starting_is_not_an_error():
    from api import ws_live

    async def scenario():
        ws_live._broadcaster_tasks = []
        assert await ws_live.stop_broadcasters(timeout=0.1) == []

    asyncio.new_event_loop().run_until_complete(scenario())


# ── Not restarting during shutdown ───────────────────────────────────────────


def test_a_broadcaster_that_dies_during_shutdown_is_not_restarted():
    from api import ws_live

    async def scenario():
        async def _dies() -> None:
            raise RuntimeError("the transport died")

        task = _install_broadcaster(ws_live, "account_update_broadcaster", _dies)
        await asyncio.sleep(0)
        await asyncio.sleep(0)

        await ws_live.stop_broadcasters(timeout=2)
        assert task.done()

        # Fire the callback the way a real unexpected exit does, then give the
        # loop two turns: a restart would create a task in that window.
        ws_live._broadcaster_done_callback(task)
        await asyncio.sleep(0)
        await asyncio.sleep(0)

        assert [t for t in ws_live._broadcaster_tasks if not t.done()] == [], (
            "a broadcaster was restarted while the application was shutting down"
        )

    asyncio.new_event_loop().run_until_complete(scenario())


def test_the_restart_policy_still_works_before_shutdown():
    """The repair must not turn the restart policy off for production.

    A broadcaster that dies at 09:00 should come back on its own; only the
    shutdown window suppresses it. Without this control, deleting the restart
    branch entirely would pass every other test in this file.
    """
    from api import ws_live

    async def scenario():
        started: list[int] = []

        async def _dies_once() -> None:
            started.append(1)
            raise RuntimeError("first death")

        task = _install_broadcaster(ws_live, "chartbot_broadcaster", _dies_once)

        # The callback is installed by the helper and fires on its own when the
        # task dies outside shutdown: the restart must happen without the test
        # calling the callback, or the control would only prove the test's own line.
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert task.done(), "the injected broadcaster was expected to die"

        await asyncio.sleep(0)
        replacement = [t for t in ws_live._broadcaster_tasks if not t.done()]
        assert replacement, "a broadcaster that died outside shutdown must be restarted"
        for t in replacement:
            t.cancel()

    asyncio.new_event_loop().run_until_complete(scenario())


def test_starting_again_clears_the_shutdown_flag():
    from api import ws_live

    async def scenario():
        async def _forever() -> None:
            while True:
                await asyncio.sleep(3600)

        _install_broadcaster(ws_live, "price_broadcaster", _forever)
        await ws_live.stop_broadcasters(timeout=2)
        assert ws_live._broadcasters_stopping is True

        # A second lifespan in the same process (TestClient reuse, a reload)
        # must be able to start them again — and they must restart. This calls the
        # real `start_broadcasters()`, which installs the five production specs.
        ws_live.start_broadcasters()
        try:
            assert ws_live._broadcasters_stopping is False
            assert len([t for t in ws_live._broadcaster_tasks if not t.done()]) >= 5, (
                "starting again must start them again"
            )
        finally:
            await ws_live.stop_broadcasters(timeout=5)

    asyncio.new_event_loop().run_until_complete(scenario())


# ── The application's own shutdown path ──────────────────────────────────────


def test_the_assembled_application_stops_its_broadcasters_on_the_way_out():
    """Run the app, then look at what is left running.

    Not a source-text check: this boots the assembled application through the
    same lifespan a deployment uses, and asserts the broadcasters are live inside
    it and finished after it. Removing the `stop_broadcasters()` call from
    `shutdown_event()` fails here.
    """
    import os

    os.environ.setdefault("STARTUP_GATE", "false")

    from fastapi.testclient import TestClient

    from api import ws_live
    from app import app

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/api/v1/health/live").status_code == 200
        running = [t for t in ws_live._broadcaster_tasks if not t.done()]
        assert len(running) >= 5, f"expected the app to start its broadcasters, found {len(running)}"

    left_running = [t.get_name() for t in ws_live._broadcaster_tasks if not t.done()]
    assert left_running == [], f"the app left broadcasters running after shutdown: {left_running}"
