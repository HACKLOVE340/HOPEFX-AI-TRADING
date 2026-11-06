from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import numpy as np
import pytest


class _Adapter:
    symbol = "XAU_USD"
    timeframe = "H1"

    def __init__(self):
        self.store = SimpleNamespace(tenant_id="tenant-alpha")
        self.calls = []

    def predict(self, bars, **context):
        self.calls.append((bars, context))
        return SimpleNamespace(
            action_name="SELL",
            confidence=0.8,
            probability_up=0.3,
            uncertainty=0.881,
            candidate_manifest_id="a" * 64,
            source_manifest_id="b" * 64,
            activation_revision=4,
            source_timestamp=datetime(2026, 10, 21, 11, tzinfo=UTC),
            source_available_at=datetime(2026, 10, 21, 12, tzinfo=UTC),
            decision_timestamp=datetime(2026, 10, 21, 12, tzinfo=UTC),
            observation=np.zeros(38),
            decision_event_id="event-rl-1",
        )


@pytest.mark.unit
def test_signal_engine_dispatches_candidate_advisory_only_to_tenant_private_sink(monkeypatch):
    from core.signal_engine import _attach_shared_rl_advisory

    monkeypatch.setenv("SHARED_RL_ADVISORY_ENABLED", "true")
    adapter = _Adapter()
    context = {
        "tenant_id": "tenant-alpha",
        "decision_at": "2026-10-21T12:00:00Z",
        "position": 0,
        "unrealized_return": 0.0,
        "steps_held": 0,
    }
    delivered = []
    app_state = SimpleNamespace(
        shared_rl_serving_adapters={("tenant-alpha", "XAU_USD"): adapter},
        shared_rl_context_provider=lambda _symbol, _data: context,
        shared_rl_advisory_sink=lambda tenant, symbol, advisory: delivered.append((tenant, symbol, advisory)),
    )
    baseline_signal = {"direction": "BUY", "confidence": 0.7}
    data = {"bars": [{"timestamp": "2026-10-21T11:00:00Z", "close": 1.0}]}

    asyncio.run(_attach_shared_rl_advisory(app_state, "XAUUSD", data))

    assert len(adapter.calls) == 1
    assert adapter.calls[0][1]["unrealized_return"] == 0.0
    assert baseline_signal == {"direction": "BUY", "confidence": 0.7}
    assert len(delivered) == 1
    tenant, symbol, advisory = delivered[0]
    assert (tenant, symbol) == ("tenant-alpha", "XAUUSD")
    assert advisory["action"] == "SELL"
    assert advisory["recommendation_only"] is True
    assert advisory["observation_dimensions"] == 38


@pytest.mark.unit
def test_signal_engine_is_disabled_by_default_and_fails_closed_without_private_tenant_context(monkeypatch):
    from core.signal_engine import _attach_shared_rl_advisory

    adapter = _Adapter()
    data = {"bars": [{"timestamp": "2026-10-21T11:00:00Z"}]}
    app_state = SimpleNamespace(
        shared_rl_serving_adapters={("tenant-alpha", "XAU_USD"): adapter},
        shared_rl_context_provider=lambda _symbol, _data: {"position": 0},
        shared_rl_advisory_sink=lambda *_args: pytest.fail("private sink must not be reached"),
    )
    monkeypatch.delenv("SHARED_RL_ADVISORY_ENABLED", raising=False)
    asyncio.run(_attach_shared_rl_advisory(app_state, "XAUUSD", data))
    assert adapter.calls == []

    monkeypatch.setenv("SHARED_RL_ADVISORY_ENABLED", "true")
    asyncio.run(_attach_shared_rl_advisory(app_state, "XAUUSD", data))
    assert adapter.calls == []

    app_state.shared_rl_context_provider = lambda _symbol, _data: {
        "tenant_id": "tenant-beta",
        "decision_at": "2026-10-21T12:00:00Z",
        "position": 0,
        "unrealized_return": 0.0,
        "steps_held": 0,
    }
    asyncio.run(_attach_shared_rl_advisory(app_state, "XAUUSD", data))
    assert adapter.calls == []
