"""WP-6: SHARED_RL_ADVISORY_ENABLED must actually reach a sink, and be inert when off."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
import pytest


class _Adapter:
    symbol = "XAUUSD"
    timeframe = "H1"

    def __init__(self):
        self.store = SimpleNamespace(tenant_id="tenant-a")
        self.calls = 0

    def predict(self, bars, **ctx):
        self.calls += 1
        now = datetime(2026, 11, 1, tzinfo=UTC)
        return SimpleNamespace(
            action_name="BUY",
            confidence=0.6,
            probability_up=0.55,
            uncertainty=0.9,
            candidate_manifest_id="a" * 64,
            source_manifest_id="b" * 64,
            activation_revision=1,
            source_timestamp=now,
            source_available_at=now,
            decision_timestamp=now,
            observation=np.zeros(38),
            decision_event_id="e1",
        )


def _state():
    return SimpleNamespace(
        engine=None,
        shared_rl_serving_adapters={("tenant-a", "XAUUSD"): _Adapter()},
        shared_rl_context_provider=None,
        shared_rl_advisory_sink=None,
    )


def _run(state):
    from core.signal_engine import _attach_shared_rl_advisory

    asyncio.run(_attach_shared_rl_advisory(state, "XAUUSD", {"bars": [{"timestamp": "2026-11-01T00:00:00Z"}]}))


@pytest.mark.unit
def test_startup_factory_wires_hooks_and_advisory_is_delivered(monkeypatch):
    from core.startup_factories import init_shared_rl_advisory

    monkeypatch.setenv("SHARED_RL_ADVISORY_ENABLED", "true")
    monkeypatch.setenv("SHARED_RL_ADVISORY_TENANT_ID", "tenant-a")
    state = _state()
    assert asyncio.run(init_shared_rl_advisory(state)) is True
    assert callable(state.shared_rl_context_provider) and callable(state.shared_rl_advisory_sink)
    _run(state)
    delivered = list(state.shared_rl_advisories["tenant-a"])
    assert len(delivered) == 1
    assert delivered[0]["recommendation_only"] is True and delivered[0]["action"] == "BUY"


@pytest.mark.unit
@pytest.mark.parametrize("env", [{}, {"SHARED_RL_ADVISORY_ENABLED": "true"}])
def test_disabled_or_tenantless_is_inert(monkeypatch, env):
    from core.startup_factories import init_shared_rl_advisory

    monkeypatch.delenv("SHARED_RL_ADVISORY_ENABLED", raising=False)
    monkeypatch.delenv("SHARED_RL_ADVISORY_TENANT_ID", raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    state = _state()
    assert asyncio.run(init_shared_rl_advisory(state)) is None
    assert state.shared_rl_context_provider is None and state.shared_rl_advisory_sink is None
    _run(state)
    assert state.shared_rl_serving_adapters[("tenant-a", "XAUUSD")].calls == 0
    assert not hasattr(state, "shared_rl_advisories")


@pytest.mark.unit
def test_unverifiable_engine_position_skips_the_advisory(monkeypatch):
    from core.startup_factories import init_shared_rl_advisory

    monkeypatch.setenv("SHARED_RL_ADVISORY_ENABLED", "true")
    monkeypatch.setenv("SHARED_RL_ADVISORY_TENANT_ID", "tenant-a")
    state = _state()
    state.engine = object()  # no get_position: state cannot be verified
    asyncio.run(init_shared_rl_advisory(state))
    _run(state)
    assert not state.shared_rl_advisories.get("tenant-a")


@pytest.mark.unit
def test_factory_is_registered_at_startup():
    """Fails if the registration line is removed: the hooks would be dead again."""
    from core.startup_factories import build_component_registry

    reg = build_component_registry(app=None, feature_flags=None)
    assert "shared_rl_advisory" in reg._components
