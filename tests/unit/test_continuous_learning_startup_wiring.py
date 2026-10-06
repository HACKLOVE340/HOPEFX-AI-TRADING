from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def test_continuous_learning_start_receives_real_registry_store_and_bus(monkeypatch):
    import core.startup_factories as sf

    received = {}

    class Pipeline:
        async def start(self, **kwargs):
            received.update(kwargs)

    pipeline = Pipeline()
    tick_store = object()
    bus = object()
    registry = object()

    monkeypatch.setattr("ml.continuous_learning.get_continuous_learning_pipeline", lambda: pipeline)
    monkeypatch.setattr("data_layer.tick_store.get_async_tick_store", lambda: tick_store)

    state = SimpleNamespace(
        inference_engine=None,
        model_registry=registry,
        event_bus=bus,
    )

    result = asyncio.run(sf.init_continuous_learning(state))
    assert result is pipeline
    assert received == {
        "model_registry": registry,
        "data_store": tick_store,
        "event_bus": bus,
    }



def test_continuous_learning_refuses_to_claim_started_without_registry(monkeypatch):
    import core.startup_factories as sf

    monkeypatch.setattr("data_layer.tick_store.get_async_tick_store", lambda: object())
    state = SimpleNamespace(
        inference_engine=None,
        model_registry=None,
        event_bus=object(),
    )

    assert asyncio.run(sf.init_continuous_learning(state)) is None


def test_continuous_learning_refuses_to_claim_started_without_event_bus(monkeypatch):
    import core.startup_factories as sf

    monkeypatch.setattr("data_layer.tick_store.get_async_tick_store", lambda: object())
    state = SimpleNamespace(
        inference_engine=None,
        model_registry=object(),
        event_bus=None,
    )

    assert asyncio.run(sf.init_continuous_learning(state)) is None


def test_component_registry_declares_event_bus_as_continuous_learning_dependency():
    import core.startup_factories as sf

    registry = sf.build_component_registry(object(), object())
    component = registry._components["continuous_learning"]

    assert "model_registry" in component.deps
    assert "event_bus" in component.deps
