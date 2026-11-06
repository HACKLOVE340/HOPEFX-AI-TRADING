# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/unit/test_event_bus_subscription_lifecycle.py
===================================================
The subscription-lifecycle controls from the 2026-10-13 walk (F-57, F-71, F-72).

Four properties, each written down with the failure it prevents. Every control
here fails when its fix is removed — the injected-defect runs are recorded in
``audit-2026-10/FINDINGS.md`` with the exact line that was reverted.

1. **A cancellation always finishes.** ``EventBus.subscribe`` released its
   pubsub with a bare ``await pubsub.unsubscribe()`` *inside* the
   ``CancelledError`` handler and then ``return``ed. The cancellation was
   consumed, so a later ``cancel()`` could not stop the task, and on a
   connection whose peer is gone that await never completes. Observed:
   ``tests/integration/test_record_routes_resolve.py`` teardown blocked past a
   120 s budget with three tasks (``price_broadcaster``, ``signal_broadcaster``,
   ``_eventbus_tick_broadcaster``) all parked inside ``bus.subscribe``.

2. **A client's own timeout cannot end a subscription.** redis-py implements
   ``get_message(timeout=…)`` with a cancellation-based shim: it records
   ``asyncio.current_task()`` when the read starts and calls ``task.cancel()``
   when the window closes, relying on the shim to turn that CancelledError back
   into a timeout. When the conversion is skipped the *subscriber* sees a
   CancelledError nobody asked for, and the old handler treated it as shutdown
   and returned. Measured in a live app: one reconnect — and one
   ``EventBus subscribed to channels`` log — per second, i.e. a live feed with a
   one-second hole in it, once a second.

3. **An unanswering pubsub is a transport failure, an idle one is not.** A
   client that neither returns nor raises must go through the reconnect path
   instead of parking the subscription forever (``socket_timeout=None`` is
   deliberate here, so a silent peer is otherwise unbounded). An idle poll must
   keep the subscription it has: re-subscribing once per poll loses every
   message published in the gap.

4. **The bus ends a subscription only when its consumer does.** The circuit
   breaker used to ``return``, which ends every bare ``async for`` consumer in
   the repository — the kill-switch watcher, the breach router, the tick
   fan-out — with exactly the silence of a quiet channel. The docstring had
   already promised the opposite ("switches to local fallback when Redis is
   permanently unavailable"), so the fix is the promise: degrade to the
   in-process bus and keep yielding.
"""

from __future__ import annotations

import asyncio
import json

import core.event_bus as eb
from core.event_bus import CH_TICK


async def _drain(subscription) -> list[dict]:
    """Consume an async iterator to exhaustion, collecting what it yielded."""
    received: list[dict] = []
    async for msg in subscription:
        received.append(msg)
    return received


async def _cancel_and_await(task: asyncio.Task, budget_s: float = 5.0) -> float:
    """Cancel *task* and return how long it took to finish.

    Reports "the task did not stop" as a failed assertion rather than as an
    infrastructure timeout — that IS the finding in this file.
    """
    loop = asyncio.get_event_loop()
    started = loop.time()
    task.cancel()
    try:
        await asyncio.wait_for(task, timeout=budget_s)
    except asyncio.CancelledError:
        return loop.time() - started
    except TimeoutError as exc:
        raise AssertionError(
            f"task did not finish within {budget_s}s of being cancelled — "
            "a cancellation that cannot finish is a shutdown that cannot finish"
        ) from exc
    raise AssertionError(f"task completed instead of being cancelled: {task!r}")


async def _wait_until(predicate, *, timeout_s: float = 3.0, label: str = "condition") -> None:
    """Wait for *predicate* or fail loudly; never return silently on timeout."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout_s
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"{label} was not reached within {timeout_s}s")


class _Client:
    """The narrow slice of ``redis.asyncio.Redis`` that ``subscribe`` uses."""

    def __init__(self, pubsub, *, ping_ok: bool = True):
        self._pubsub = pubsub
        self._ping_ok = ping_ok
        self.pubsub_calls = 0

    def pubsub(self):
        self.pubsub_calls += 1
        return self._pubsub

    async def ping(self):
        if not self._ping_ok:
            raise ConnectionError("redis is not answering")
        return True


def _install(
    monkeypatch,
    client: _Client,
    *,
    release_s: float = 0.2,
    poll_s: float = 0.05,
    max_attempts: int | None = None,
    base_backoff_s: float | None = None,
) -> None:
    """Point the module's factories at *client* and shrink every deadline.

    Shrinking is what keeps these controls fast; the production values stay in
    ``core/event_bus.py`` and are asserted by the module's own defaults.
    """
    monkeypatch.setattr(eb, "_make_redis_pubsub", lambda: client)
    monkeypatch.setattr(eb, "_make_redis", lambda: client)
    monkeypatch.setattr(eb, "_PUBSUB_RELEASE_TIMEOUT_S", release_s)
    monkeypatch.setattr(eb, "_POLL_TIMEOUT_S", poll_s)
    monkeypatch.setattr(eb, "_POLL_HARD_CAP_SLACK_S", poll_s)
    if max_attempts is not None:
        monkeypatch.setattr(eb, "_RECONNECT_MAX_ATTEMPTS", max_attempts)
    if base_backoff_s is not None:
        monkeypatch.setattr(eb, "_RECONNECT_BASE_S", base_backoff_s)
        monkeypatch.setattr(eb, "_RECONNECT_MAX_S", base_backoff_s)


# ── 1. cancellation always finishes ──────────────────────────────────────────


class _HangingReleasePubsub:
    """A pubsub whose reads hang and whose release hangs — the observed shape."""

    def __init__(self):
        self.subscribe_calls = 0
        self.unsubscribe_calls = 0
        self.get_message_calls = 0

    async def subscribe(self, *channels):
        self.subscribe_calls += 1

    async def get_message(self, ignore_subscribe_messages=False, timeout=0.0):
        self.get_message_calls += 1
        await asyncio.Event().wait()

    async def unsubscribe(self, *channels):
        self.unsubscribe_calls += 1
        await asyncio.Event().wait()

    async def aclose(self):
        await asyncio.Event().wait()


async def test_a_hung_release_cannot_park_a_cancelled_subscription(monkeypatch):
    """Cancelling a subscriber must finish, even when the peer never answers."""
    pubsub = _HangingReleasePubsub()
    _install(monkeypatch, _Client(pubsub))
    bus = eb.EventBus()

    task = asyncio.create_task(_drain(bus.subscribe(CH_TICK)))
    await _wait_until(lambda: pubsub.subscribe_calls == 1, label="the subscription")
    await asyncio.sleep(0.05)  # its poll is now hung

    elapsed = await _cancel_and_await(task, budget_s=5.0)

    assert pubsub.unsubscribe_calls >= 1, "the release must still be attempted"
    assert elapsed < eb._PUBSUB_RELEASE_TIMEOUT_S + 2.0, (
        f"cancellation took {elapsed:.2f}s; the release budget is "
        f"{eb._PUBSUB_RELEASE_TIMEOUT_S}s and must bound the whole exit"
    )


# ── 2. a client's own timeout cannot end a subscription ──────────────────────


class _SelfCancellingReaderPubsub:
    """``get_message`` cancels the task it runs in, as redis-py's shim can.

    The first poll reproduces the leak exactly: the reader cancels
    ``asyncio.current_task()`` and then suspends, so the cancellation lands on
    the reader rather than on the subscriber. Every later poll returns one real
    message.
    """

    def __init__(self, message: dict):
        self._message = message
        self.get_message_calls = 0
        self.subscribe_calls = 0

    async def subscribe(self, *channels):
        self.subscribe_calls += 1

    async def get_message(self, ignore_subscribe_messages=False, timeout=0.0):
        self.get_message_calls += 1
        if self.get_message_calls == 1:
            asyncio.current_task().cancel()
            await asyncio.sleep(3600)
        return {
            "type": "message",
            "channel": CH_TICK,
            "data": json.dumps(self._message),
        }

    async def unsubscribe(self, *channels):
        return None


async def test_a_client_cancelling_its_own_reader_does_not_end_the_subscription(monkeypatch):
    """A leaked CancelledError is an empty poll, not the end of the channel."""
    pubsub = _SelfCancellingReaderPubsub({"type": "tick", "symbol": "XAU/USD", "price": 3300.0})
    client = _Client(pubsub)
    _install(monkeypatch, client)
    bus = eb.EventBus()

    received: list[dict] = []

    async def _consume() -> None:
        async for msg in bus.subscribe(CH_TICK):
            received.append(msg)

    task = asyncio.create_task(_consume())
    await _wait_until(lambda: received, label="the message after the leaked cancellation")
    await _cancel_and_await(task)

    assert received[0]["type"] == "tick"
    assert client.pubsub_calls == 1, (
        "the leaked cancellation must not rebuild the subscription — rebuilding "
        "leaves a gap in which published messages are lost"
    )
    assert pubsub.get_message_calls >= 2


# ── 3. an unanswering pubsub is a transport failure ──────────────────────────


async def test_a_pubsub_that_stops_answering_goes_through_reconnect(monkeypatch):
    """A client that neither returns nor raises must not park the subscription."""
    pubsub = _HangingReleasePubsub()
    client = _Client(pubsub)
    _install(monkeypatch, client, base_backoff_s=0.05)
    bus = eb.EventBus()

    task = asyncio.create_task(_drain(bus.subscribe(CH_TICK)))
    await _wait_until(
        lambda: client.pubsub_calls >= 2,
        label="the reconnect that follows a hung poll",
    )
    await _cancel_and_await(task)

    assert bus.metrics()["errors"] >= 1, (
        "a poll that never answers must be counted as a transport failure"
    )


class _IdleTimeoutPubsub:
    """``get_message`` raises TimeoutError on every poll — an idle channel."""

    def __init__(self):
        self.get_message_calls = 0
        self.subscribe_calls = 0

    async def subscribe(self, *channels):
        self.subscribe_calls += 1

    async def get_message(self, ignore_subscribe_messages=False, timeout=0.0):
        self.get_message_calls += 1
        raise TimeoutError("no message within the poll window")

    async def unsubscribe(self, *channels):
        return None


async def test_an_idle_timeout_is_an_empty_poll_not_a_resubscribe(monkeypatch):
    """Idle must not cost the subscription: re-subscribing loses the gap."""
    pubsub = _IdleTimeoutPubsub()
    client = _Client(pubsub)
    _install(monkeypatch, client)
    bus = eb.EventBus()

    task = asyncio.create_task(_drain(bus.subscribe(CH_TICK)))
    await _wait_until(lambda: pubsub.get_message_calls >= 3, label="three idle polls")
    await _cancel_and_await(task)

    assert client.pubsub_calls == 1, (
        "an idle poll must keep the same subscription; rebuilding it once per "
        "poll drops every message published in the gap and re-logs the channel"
    )
    assert pubsub.subscribe_calls == 1


# ── 4. the bus ends a subscription only when its consumer does ───────────────


class _AlwaysFailingPubsub:
    """The handshake and every read fail: a transport that is permanently down."""

    def __init__(self):
        self.subscribe_calls = 0
        self.get_message_calls = 0

    async def subscribe(self, *channels):
        self.subscribe_calls += 1
        raise ConnectionError("connection refused")

    async def get_message(self, ignore_subscribe_messages=False, timeout=0.0):
        self.get_message_calls += 1
        raise ConnectionError("connection refused")

    async def unsubscribe(self, *channels):
        return None

    async def aclose(self):
        return None


async def test_the_breaker_degrades_to_the_local_bus_instead_of_ending(monkeypatch):
    """A dead transport must not end a subscription — it must degrade it.

    ``subscribe``'s docstring promises "switches to local fallback when Redis is
    permanently unavailable". The implementation returned instead, and every
    consumer in the repository reads the bus with a bare ``async for``: the
    ended generator ended the kill-switch watcher, the breach router and the
    tick fan-out, silently, which is indistinguishable from a quiet channel.
    """
    pubsub = _AlwaysFailingPubsub()
    client = _Client(pubsub, ping_ok=False)  # the reconnect probe fails too
    _install(monkeypatch, client, max_attempts=2, base_backoff_s=0.05)
    bus = eb.EventBus()

    received: list[dict] = []

    async def _consume() -> None:
        async for msg in bus.subscribe(CH_TICK):
            received.append(msg)

    task = asyncio.create_task(_consume())
    await _wait_until(lambda: bus.metrics()["degraded"] is True, label="the breaker to trip")
    assert not task.done(), "the subscription must still be running when the breaker trips"

    # The degraded bus routes publishes to the in-process handlers, which is
    # what the delegated subscription is now reading.
    await bus.publish(CH_TICK, {"type": "tick", "seq": 7})
    await _wait_until(lambda: received, label="the locally published tick")
    assert received == [{"type": "tick", "seq": 7}]

    await _cancel_and_await(task)
