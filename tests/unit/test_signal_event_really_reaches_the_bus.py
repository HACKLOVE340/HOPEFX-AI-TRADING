# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A published signal must arrive at a real subscriber, end to end.

The event path was tested by patching `publish_sync` and asserting it was
called. That proves the call site exists — it proves nothing about whether a
subscriber would ever receive the event. A publish whose payload cannot be
wrapped, or whose subscriber key does not match, passes such a test happily and
delivers nothing in production.

These tests use the REAL `events.typed_events` bus: no patching of `publish`,
`publish_sync`, or `subscribe`. A handler is registered on the real registry,
a real envelope is published, and the handler's receipt is the assertion. The
only thing faked is the signal input.
"""

from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_subscribers():
    """Detach handlers after each test: the registry is process-global."""
    from events import typed_events

    before = {k: list(v) for k, v in typed_events._subscribers.items()}
    yield
    typed_events._subscribers.clear()
    for key, handlers in before.items():
        typed_events._subscribers[key].extend(handlers)


def test_a_signal_event_reaches_a_real_subscriber():
    from events.typed_events import EventEnvelope, SignalEvent, publish, subscribe

    received: list = []

    async def handler(envelope):
        received.append(envelope)

    subscribe(SignalEvent, handler)

    envelope = EventEnvelope.wrap(
        source="signal_engine",
        payload=SignalEvent(
            symbol="XAU_USD",
            action="BUY",
            confidence=0.72,
            probability=0.61,
            entry_price=2650.0,
            stop_loss=2640.0,
            take_profit=2670.0,
            model_version="xgb_horizon5_v3",
        ),
        model_version="xgb_horizon5_v3",
    )
    asyncio.run(publish(envelope))

    assert len(received) == 1, "the envelope never reached the subscriber"
    payload = received[0].payload
    assert payload.symbol == "XAU_USD"
    assert payload.model_version == "xgb_horizon5_v3"
    assert received[0].model_version == "xgb_horizon5_v3"


def test_the_payload_survives_the_bus_unchanged():
    """Event buses that reshape payloads are how fields go silently missing."""
    from events.typed_events import EventEnvelope, SignalEvent, publish, subscribe

    captured: dict = {}

    def handler(envelope):
        captured["probability"] = envelope.payload.probability
        captured["action"] = envelope.payload.action
        captured["confidence"] = envelope.payload.confidence

    subscribe(SignalEvent, handler)
    asyncio.run(
        publish(
            EventEnvelope.wrap(
                source="signal_engine",
                payload=SignalEvent(
                    symbol="EUR_USD",
                    action="SELL",
                    confidence=0.55,
                    probability=0.42,
                    entry_price=1.09,
                    stop_loss=1.095,
                    take_profit=1.08,
                    model_version="eur_usd_xgb",
                ),
            )
        )
    )

    assert captured == {"probability": 0.42, "action": "SELL", "confidence": 0.55}


def test_a_sync_subscriber_is_also_called():
    """Most handlers in this codebase are sync; the bus claims to support both."""
    from events.typed_events import EventEnvelope, SignalEvent, publish, subscribe

    seen: list[str] = []

    def handler(envelope):
        seen.append(envelope.payload.symbol)

    subscribe(SignalEvent, handler)
    asyncio.run(
        publish(
            EventEnvelope.wrap(
                source="signal_engine",
                payload=SignalEvent(
                    symbol="GBP_USD",
                    action="BUY",
                    confidence=0.6,
                    probability=0.58,
                    entry_price=1.27,
                    stop_loss=1.265,
                    take_profit=1.28,
                    model_version="gbp_usd_xgb",
                ),
            )
        )
    )
    assert seen == ["GBP_USD"]


def test_a_failing_subscriber_does_not_break_the_publisher():
    """One bad handler must not take the trading path down with it."""
    from events.typed_events import EventEnvelope, SignalEvent, publish, subscribe

    delivered: list[str] = []

    def bad(envelope):
        raise RuntimeError("handler exploded")

    def good(envelope):
        delivered.append(envelope.payload.symbol)

    subscribe(SignalEvent, bad)
    subscribe(SignalEvent, good)

    asyncio.run(
        publish(
            EventEnvelope.wrap(
                source="signal_engine",
                payload=SignalEvent(
                    symbol="USD_JPY",
                    action="BUY",
                    confidence=0.6,
                    probability=0.55,
                    entry_price=150.0,
                    stop_loss=149.5,
                    take_profit=151.0,
                    model_version="usd_jpy_xgb",
                ),
            )
        )
    )
    assert delivered == ["USD_JPY"], "a raising subscriber suppressed a healthy one"


def test_an_unsubscribed_event_type_is_not_delivered():
    """The key is the event CLASS NAME; a mismatch would deliver to nobody."""
    from events.typed_events import EventEnvelope, SignalEvent, publish, subscribe

    other: list = []

    async def handler(envelope):
        other.append(envelope)

    subscribe(SignalEvent, handler)

    # `wrap` derives the routing key from the payload's CLASS NAME, which is what
    # `subscribe` keys on. An envelope built with `event_type=` directly is the
    # documented way to publish a type no subscriber registered for.
    asyncio.run(
        publish(
            EventEnvelope(
                source="risk",
                event_type="RiskEvent",
                payload={"risk_level": "high"},
            )
        )
    )
    assert other == [], "a subscriber received an event type it did not subscribe to"
