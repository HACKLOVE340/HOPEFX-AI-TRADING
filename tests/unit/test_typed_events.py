"""Contract tests for events/typed_events.py: the typed event envelope and bus.

SignalEvent.probability is required and nullable: None means the model refused
(owner decision 2026-10-21, AGENTS.md rule 2). It is never coerced to 0.5.
"""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest
from pydantic import ValidationError

from events import typed_events as te


@pytest.fixture(autouse=True)
def _isolated_subscribers():
    saved = {key: list(value) for key, value in te._subscribers.items()}
    te._subscribers.clear()
    yield
    te._subscribers.clear()
    te._subscribers.update(saved)


def _signal(**overrides):
    data = {"symbol": "XAUUSD", "action": "BUY", "confidence": 0.7, "probability": 0.62}
    data.update(overrides)
    return te.SignalEvent(**data)


# ── SignalEvent: the refusal contract ────────────────────────────────────


def test_signal_event_accepts_a_measured_probability():
    assert _signal(probability=0.62).probability == 0.62


def test_signal_event_accepts_a_refused_probability_as_none():
    assert _signal(probability=None).probability is None


def test_signal_event_requires_the_probability_field():
    with pytest.raises(ValidationError):
        te.SignalEvent(symbol="XAUUSD", action="BUY", confidence=0.7)


def test_signal_event_does_not_coerce_none_to_neutral():
    assert _signal(probability=None).probability != 0.5


# ── PriceTickEvent ───────────────────────────────────────────────────────


def test_price_tick_mid_is_derived_when_absent():
    tick = te.PriceTickEvent(symbol="XAUUSD", bid=1985.5, ask=1985.7)
    assert tick.mid == pytest.approx(1985.6)


def test_price_tick_keeps_an_explicit_mid():
    tick = te.PriceTickEvent(symbol="XAUUSD", bid=1985.5, ask=1985.7, mid=1985.0)
    assert tick.mid == 1985.0


# ── EventEnvelope ────────────────────────────────────────────────────────


def test_wrap_derives_event_type_and_carries_model_version():
    env = te.EventEnvelope.wrap(source="signal_engine", payload=_signal(), model_version="v3")
    assert env.event_type == "SignalEvent"
    assert env.source == "signal_engine"
    assert env.model_version == "v3"
    assert isinstance(env.timestamp, datetime)
    assert env.event_id


def test_to_dict_serialises_a_refused_probability_as_null():
    env = te.EventEnvelope.wrap(source="signal_engine", payload=_signal(probability=None))
    data = env.to_dict()
    assert data["event_type"] == "SignalEvent"
    assert data["payload"]["probability"] is None
    assert data["timestamp"] == env.timestamp.isoformat()


# ── subscribe / unsubscribe / publish ───────────────────────────────────


def test_publish_with_no_subscribers_is_a_no_op():
    class IsolatedEvent(te.BaseModel):
        value: str

    env = te.EventEnvelope.wrap(source="t", payload=IsolatedEvent(value="unobserved"))
    assert "IsolatedEvent" not in te._subscribers
    asyncio.run(te.publish(env))
    assert "IsolatedEvent" not in te._subscribers


def test_publish_delivers_to_sync_and_async_subscribers():
    seen: list[str] = []

    def sync_cb(env):
        seen.append(("sync", env.payload.symbol))

    async def async_cb(env):
        seen.append(("async", env.payload.symbol))

    te.subscribe(te.SignalEvent, sync_cb)
    te.subscribe(te.SignalEvent, async_cb)
    asyncio.run(te.publish(te.EventEnvelope.wrap(source="t", payload=_signal())))
    assert sorted(seen) == [("async", "XAUUSD"), ("sync", "XAUUSD")]


def test_a_failing_subscriber_does_not_block_or_propagate():
    seen: list[str] = []

    def broken(_env):
        raise RuntimeError("boom")

    def healthy(env):
        seen.append(env.event_type)

    te.subscribe(te.SignalEvent, broken)
    te.subscribe(te.SignalEvent, healthy)
    asyncio.run(te.publish(te.EventEnvelope.wrap(source="t", payload=_signal())))
    assert seen == ["SignalEvent"]


def test_unsubscribe_removes_a_callback_and_tolerates_unknown_ones():
    class UnsubscribeEvent(te.BaseModel):
        value: str

    received = []

    def cb(env):
        received.append(env.payload.value)

    te.subscribe(UnsubscribeEvent, cb)
    te.unsubscribe(UnsubscribeEvent, cb)
    te.unsubscribe(UnsubscribeEvent, cb)
    asyncio.run(te.publish(te.EventEnvelope.wrap(source="t", payload=UnsubscribeEvent(value="x"))))
    assert received == []
    assert cb not in te._subscribers["UnsubscribeEvent"]


def test_publish_sync_runs_to_completion_without_a_running_loop():
    seen: list[str] = []
    te.subscribe(te.SignalEvent, lambda env: seen.append(env.payload.action))
    te.publish_sync(te.EventEnvelope.wrap(source="t", payload=_signal(action="SELL")))
    assert seen == ["SELL"]


def test_publish_sync_schedules_on_a_running_loop():
    seen: list[str] = []
    te.subscribe(te.SignalEvent, lambda env: seen.append(env.payload.action))

    async def run():
        te.publish_sync(te.EventEnvelope.wrap(source="t", payload=_signal(action="BUY")))
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    asyncio.run(run())
    assert seen == ["BUY"]
