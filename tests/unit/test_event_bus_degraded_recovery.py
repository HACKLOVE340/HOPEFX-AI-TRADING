"""core/event_bus.py: a degraded bus recovers to Redis without a process restart.

Regression: one failed startup ping set ``_degraded`` and nothing cleared it, so
publish() and subscribe() stayed on the in-process fallback for the life of the
process even after Redis answered. The bus now re-attempts the connection at most
every RECOVER_INTERVAL_S, from publish() and from the degraded subscribe loop.
"""

from __future__ import annotations

import asyncio
import json
import types

import pytest

import core.event_bus as eb


class _Redis:
    """A scripted async Redis client: ``ping`` fails while ``down`` is set."""

    def __init__(self, state):
        self.state = state

    async def ping(self):
        self.state["pings"] += 1
        if self.state["down"]:
            raise ConnectionError("Timeout connecting to server")
        return True

    async def publish(self, channel, payload):
        self.state["published"].append((channel, payload))
        return 1

    async def aclose(self):
        return None

    def pubsub(self):
        return _PubSub(self.state)


class _PubSub:
    def __init__(self, state):
        self.state = state
        self.delivered = False

    async def subscribe(self, *channels):
        self.state["subscribed"].append(channels)

    async def get_message(self, ignore_subscribe_messages=True, timeout=1.0):
        if self.state["messages"] and not self.delivered:
            self.delivered = True
            return {"type": "message", "channel": "hopefx:tick", "data": json.dumps(self.state["messages"][0])}
        await asyncio.sleep(0.005)
        return None

    async def unsubscribe(self, *channels):
        return None


@pytest.fixture
def state():
    return {"down": True, "pings": 0, "published": [], "subscribed": [], "messages": []}


@pytest.fixture
def redis_client(monkeypatch, state):
    monkeypatch.setattr(eb, "_make_redis", lambda: _Redis(state))
    monkeypatch.setattr(eb, "_make_redis_pubsub", lambda: _Redis(state))
    return state


@pytest.fixture
def clock(monkeypatch):
    """A controllable monotonic clock for the publish-side retry interval."""
    now = [1000.0]
    monkeypatch.setattr(eb, "time", types.SimpleNamespace(monotonic=lambda: now[0]))
    return now


@pytest.mark.asyncio
async def test_a_failed_startup_ping_leaves_the_bus_degraded(redis_client, clock) -> None:
    bus = eb.EventBus()
    await bus.connect()
    assert bus._degraded is True
    assert redis_client["pings"] == 1


@pytest.mark.asyncio
async def test_publish_stays_local_inside_the_retry_interval(redis_client, clock) -> None:
    bus = eb.EventBus()
    await bus.connect()
    redis_client["down"] = False
    clock[0] += eb.RECOVER_INTERVAL_S - 1
    await bus.publish("hopefx:tick", {"price": 1})
    assert redis_client["pings"] == 1, "no reconnect attempt before the interval"
    assert redis_client["published"] == []


@pytest.mark.asyncio
async def test_publish_reconnects_once_the_interval_has_passed(redis_client, clock) -> None:
    bus = eb.EventBus()
    await bus.connect()
    redis_client["down"] = False
    clock[0] += eb.RECOVER_INTERVAL_S
    await bus.publish("hopefx:tick", {"price": 2})
    assert bus._degraded is False
    assert [c for c, _ in redis_client["published"]] == ["hopefx:tick"]


@pytest.mark.asyncio
async def test_a_failed_retry_rearms_the_interval(redis_client, clock) -> None:
    bus = eb.EventBus()
    await bus.connect()
    clock[0] += eb.RECOVER_INTERVAL_S
    await bus.publish("hopefx:tick", {"price": 3})  # still down: retry fails
    pings_after_failure = redis_client["pings"]
    assert bus._degraded is True
    await bus.publish("hopefx:tick", {"price": 4})  # inside the new interval
    assert redis_client["pings"] == pings_after_failure


@pytest.mark.asyncio
async def test_maybe_recover_reports_the_state_it_leaves(redis_client, clock) -> None:
    bus = eb.EventBus()
    assert await bus._maybe_recover() is True, "a connected bus has nothing to recover"
    await bus.connect()
    assert await bus._maybe_recover() is False
    redis_client["down"] = False
    clock[0] += eb.RECOVER_INTERVAL_S
    assert await bus._maybe_recover() is True


@pytest.mark.asyncio
async def test_a_subscriber_started_while_degraded_moves_to_redis_when_it_recovers(redis_client, monkeypatch) -> None:
    """Real clock here: the subscriber's quiet-period check uses a short interval."""
    monkeypatch.setattr(eb, "RECOVER_INTERVAL_S", 0.02)
    bus = eb.EventBus()
    await bus.connect()
    assert bus._degraded is True
    redis_client["down"] = False
    redis_client["messages"] = [{"price": 9}]

    gen = bus.subscribe("hopefx:tick")
    first = await asyncio.wait_for(gen.__anext__(), timeout=5)
    assert first == {"price": 9}
    assert redis_client["subscribed"] == [("hopefx:tick",)], "the Redis subscription was opened"
    assert bus._degraded is False
    await gen.aclose()


@pytest.mark.asyncio
async def test_a_subscriber_stays_local_while_redis_is_still_down(redis_client, monkeypatch) -> None:
    monkeypatch.setattr(eb, "RECOVER_INTERVAL_S", 0.02)
    bus = eb.EventBus()
    await bus.connect()
    gen = bus.subscribe("hopefx:tick")
    task = asyncio.ensure_future(gen.__anext__())
    await asyncio.sleep(0.1)  # several quiet periods with Redis still down
    assert redis_client["subscribed"] == [], "no Redis subscription while Redis is down"
    assert bus._degraded is True
    task.cancel()
    with pytest.raises((asyncio.CancelledError, StopAsyncIteration)):
        await task
    await gen.aclose()


@pytest.mark.asyncio
async def test_a_quiet_degraded_bus_recovers_without_any_traffic(redis_client, monkeypatch) -> None:
    """Regression: recovery must not depend on publish() or a subscriber waking up.

    The bus degraded at startup in a live process with no feed traffic, and the
    on-demand recovery paths never ran, so it stayed on the local fallback. The
    background recovery task must reconnect with no publish or subscribe at all.
    """
    monkeypatch.setattr(eb, "RECOVER_INTERVAL_S", 0.02)
    bus = eb.EventBus()
    await bus.connect()
    assert bus._degraded is True
    redis_client["down"] = False

    for _ in range(100):
        if not bus._degraded:
            break
        await asyncio.sleep(0.01)

    assert bus._degraded is False
    assert redis_client["published"] == []
    assert redis_client["subscribed"] == []
    await asyncio.wait_for(bus._recovery_task, timeout=1)


@pytest.mark.asyncio
async def test_background_recovery_stops_while_redis_stays_down(redis_client, monkeypatch) -> None:
    monkeypatch.setattr(eb, "RECOVER_INTERVAL_S", 0.02)
    bus = eb.EventBus()
    await bus.connect()
    await asyncio.sleep(0.1)
    assert bus._degraded is True
    assert redis_client["pings"] >= 2  # retried in the background, not once
    task = bus._recovery_task
    assert not task.done()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
