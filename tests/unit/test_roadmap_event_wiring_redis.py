from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _HealthyBus:
    def __init__(self):
        self._redis = object()
        self._degraded = False
        self.started = []
        self.local = []

    def subscribe_local(self, channel, handler):
        self.local.append((channel, handler))

    async def run_subscriber(self, channel, handler):
        self.started.append((channel, handler))
        await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_roadmap_wiring_uses_redis_subscriber_when_bus_is_healthy(monkeypatch):
    import core.event_bus as event_bus
    from core.roadmap_event_wiring import wire_roadmap_events

    healthy = _HealthyBus()
    monkeypatch.setattr(event_bus, "bus", healthy)

    class Orders:
        async def evaluate_triggers(self, **kwargs):
            return None

    state = SimpleNamespace(
        advanced_order_manager=Orders(),
        background_tasks=[],
    )
    wired = await wire_roadmap_events(state)
    await asyncio.sleep(0)

    assert "advanced_order_manager" in wired
    assert healthy.local == []
    assert any(channel == event_bus.CH_TICK for channel, _ in healthy.started)

    for task in state.background_tasks:
        task.cancel()
    await asyncio.gather(*state.background_tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_roadmap_wiring_does_not_duplicate_redis_consumers(monkeypatch):
    import core.event_bus as event_bus
    from core.roadmap_event_wiring import wire_roadmap_events

    healthy = _HealthyBus()
    monkeypatch.setattr(event_bus, "bus", healthy)

    class Orders:
        async def evaluate_triggers(self, **kwargs):
            return None

    state = SimpleNamespace(
        advanced_order_manager=Orders(),
        background_tasks=[],
    )
    await wire_roadmap_events(state)
    await wire_roadmap_events(state)
    await asyncio.sleep(0)

    tick_consumers = [entry for entry in healthy.started if entry[0] == event_bus.CH_TICK]
    assert len(tick_consumers) == 1

    for task in state.background_tasks:
        task.cancel()
    await asyncio.gather(*state.background_tasks, return_exceptions=True)
