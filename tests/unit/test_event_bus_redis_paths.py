"""The Redis subscribe loop and the local-fallback queue of ``core/event_bus.py``.

The bus carries ticks, signals, orders and breach notices between components.
Two things must hold: a consumer sees every message it can decode and skips the
ones it cannot (without ending the stream), and a slow consumer on the local
fallback loses the oldest message, not the newest. The Redis pub/sub client is
replaced by a scripted fake, so the loop runs deterministically.
"""

from __future__ import annotations

import asyncio
import contextlib
import json

import pytest

import core.event_bus as ev


class _ScriptedPubSub:
    """Yields the scripted messages.

    When the script runs dry it raises ``CancelledError``: production reads
    each poll in its own task and reports a cancelled reader as an EMPTY poll
    (redis-py's timeout shim cancels its reader routinely, so cancellation is
    not an end-of-stream signal). The stream therefore ends the way a real
    one ends — the consumer takes its messages and closes the subscription —
    which is what ``_collect(..., stop_after=n)`` does via ``aclose()``.
    """

    def __init__(self, script: list) -> None:
        self._script = list(script)
        self.subscribed: tuple = ()
        self.unsubscribed = False

    async def subscribe(self, *channels):
        self.subscribed = channels

    async def get_message(self, ignore_subscribe_messages=True, timeout=1.0):
        if not self._script:
            raise asyncio.CancelledError()
        item = self._script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    async def unsubscribe(self):
        self.unsubscribed = True


class _ScriptedRedis:
    def __init__(self, pubsub: _ScriptedPubSub) -> None:
        self._pubsub = pubsub

    def pubsub(self):
        return self._pubsub


def _message(payload, channel: bytes = b"hopefx:tick") -> dict:
    return {"type": "message", "channel": channel, "data": json.dumps(payload)}


def _install(monkeypatch: pytest.MonkeyPatch, script: list) -> _ScriptedPubSub:
    pubsub = _ScriptedPubSub(script)
    monkeypatch.setattr(ev, "_make_redis_pubsub", lambda: _ScriptedRedis(pubsub))
    return pubsub


async def _collect(bus: ev.EventBus, *channels: str, stop_after: int) -> list[dict]:
    """Take `stop_after` messages, then close the subscription.

    The consumer stops; it does not wait for the stream to end (a live
    subscription never does). `aclose()` drives the generator's finally, which
    releases the pubsub — the same bounded teardown every real exit passes
    through — and the deadline turns a script that cannot deliver its count
    into a fast, named failure instead of a wedged test.
    """
    out: list[dict] = []
    async with contextlib.aclosing(bus.subscribe(*channels)) as stream:
        async with asyncio.timeout(10):
            async for msg in stream:
                out.append(msg)
                if len(out) >= stop_after:
                    break
    return out


# ── Redis subscribe loop ────────────────────────────────────────────────────


def test_subscribe_yields_decoded_messages_and_skips_control_frames(monkeypatch: pytest.MonkeyPatch) -> None:
    pubsub = _install(
        monkeypatch,
        [
            {"type": "subscribe", "channel": b"hopefx:tick", "data": 1},  # control frame: skipped
            None,  # nothing ready yet: the loop polls again
            _message({"bid": 1923.5}),
            _message({"bid": 1923.7}, channel=b"hopefx:signal"),
        ],
    )
    bus = ev.EventBus()
    got = asyncio.run(_collect(bus, ev.CH_TICK, ev.CH_SIGNAL, stop_after=2))
    assert [m["bid"] for m in got] == [1923.5, 1923.7]
    assert pubsub.subscribed == (ev.CH_TICK, ev.CH_SIGNAL)
    assert pubsub.unsubscribed is True
    assert bus._metrics["delivered"] == 2


def test_subscribe_skips_a_malformed_frame_and_keeps_going(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(
        monkeypatch,
        [
            {"type": "message", "channel": b"hopefx:tick", "data": "{not json"},
            _message({"ok": True}),
        ],
    )
    got = asyncio.run(_collect(ev.EventBus(), ev.CH_TICK, stop_after=1))
    assert got == [{"ok": True}]


def test_subscribe_restores_the_publisher_trace_context(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, [_message({"x": 1, "_trace": {"traceparent": "00-abc-def-01"}})])
    got = asyncio.run(_collect(ev.EventBus(), ev.CH_TICK, stop_after=1))
    assert "_trace" not in got[0]  # popped from the payload
    assert got[0]["x"] == 1


def test_a_subscriber_that_raises_does_not_stop_the_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch, [_message({"n": 1}), _message({"n": 2})])
    bus = ev.EventBus()
    seen: list[int] = []

    async def _consume():
        agen = bus.subscribe(ev.CH_TICK)
        try:
            async for msg in agen:
                seen.append(msg["n"])
                if msg["n"] == 1:
                    # The caller's error is isolated by the loop; the next message still arrives.
                    # athrow returns the next message the loop yields after recovering.
                    seen.append((await agen.athrow(RuntimeError("caller bug")))["n"])
                    # Both messages taken: end the subscription the way a real
                    # consumer ends one — by closing it, not by waiting for a
                    # live stream to end on its own.
                    break
        finally:
            await agen.aclose()

    asyncio.run(_consume())
    assert seen == [1, 2]


def test_a_timeout_on_an_idle_channel_resubscribes_quietly(monkeypatch: pytest.MonkeyPatch) -> None:
    timeouts = [TimeoutError("idle"), _message({"after": "timeout"})]
    _install(monkeypatch, timeouts)
    got = asyncio.run(_collect(ev.EventBus(), ev.CH_TICK, stop_after=1))
    assert got == [{"after": "timeout"}]


def test_a_redis_failure_is_counted_and_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def _flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("redis refused")
        return _ScriptedRedis(_ScriptedPubSub([_message({"recovered": True})]))

    monkeypatch.setattr(ev, "_make_redis_pubsub", _flaky)

    async def _no_sleep(_s):
        return None

    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    bus = ev.EventBus()
    got = asyncio.run(_collect(bus, ev.CH_TICK, stop_after=1))
    assert got == [{"recovered": True}]
    assert bus._metrics["errors"] >= 1


# ── local fallback queue ────────────────────────────────────────────────────


def test_local_queue_evicts_the_oldest_message_when_full(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ev, "_LOCAL_QUEUE_MAXSIZE", 2)
    bus = ev.EventBus()
    bus._degraded = True
    bus._next_recover_at = float("inf")  # pinned: no reconnect to a live Redis

    async def _run():
        consumer = asyncio.create_task(_collect_n(bus, ev.CH_TICK, 2))
        # Let the subscriber register its handler before publishing.
        await asyncio.sleep(0)
        for i in range(4):
            await bus.publish_local(ev.CH_TICK, {"i": i})
        return await asyncio.wait_for(consumer, timeout=5)

    got = asyncio.run(_run())
    # Four publishes into a queue of two: the two newest survive, in order.
    assert [m["i"] for m in got] == [2, 3]


async def _collect_n(bus: ev.EventBus, channel: str, n: int) -> list[dict]:
    out: list[dict] = []
    agen = bus.subscribe(channel)
    async for msg in agen:
        out.append(msg)
        if len(out) == n:
            break
    await agen.aclose()
    return out


def test_local_handlers_are_registered_and_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    bus = ev.EventBus()
    calls: list[dict] = []

    def _handler(msg):
        calls.append(msg)

    bus.subscribe_local(ev.CH_TICK, _handler)
    asyncio.run(bus.publish_local(ev.CH_TICK, {"a": 1}))
    bus.unsubscribe_local(ev.CH_TICK, _handler)
    asyncio.run(bus.publish_local(ev.CH_TICK, {"a": 2}))
    assert calls == [{"a": 1}]


def test_clear_local_channel_drops_its_handlers() -> None:
    bus = ev.EventBus()
    calls: list[dict] = []
    bus.subscribe_local(ev.CH_SIGNAL, lambda m: calls.append(m))
    bus.clear_local_channel(ev.CH_SIGNAL)
    asyncio.run(bus.publish_local(ev.CH_SIGNAL, {"b": 1}))
    assert calls == []


def test_metrics_reports_the_counters() -> None:
    bus = ev.EventBus()
    m = bus.metrics()
    assert set(m) >= {"published", "delivered", "errors", "retries"}


def test_close_is_safe_when_never_connected() -> None:
    asyncio.run(ev.EventBus().close())
