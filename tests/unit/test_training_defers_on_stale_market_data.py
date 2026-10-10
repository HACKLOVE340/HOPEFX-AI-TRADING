# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _bars(latest):
    start = latest - timedelta(hours=4)
    return pd.DataFrame(
        {
            "timestamp": [start + timedelta(hours=i) for i in range(5)],
            "open": [1, 2, 3, 4, 5],
            "high": [2, 3, 4, 5, 6],
            "low": [0, 1, 2, 3, 4],
            "close": [1, 2, 3, 4, 5],
            "volume": [10] * 5,
        }
    )


def test_hourly_training_refuses_stale_evidence(monkeypatch):
    import ml.hourly_trainer as module

    monkeypatch.setattr(module, "_MAX_BAR_AGE_SECONDS", 7200.0)
    stale = _bars(datetime.now(UTC) - timedelta(days=1))
    fresh, reason = module.HourlyTrainer._training_data_fresh(stale)
    assert fresh is False
    assert reason.startswith("training_data_stale:")


def test_hourly_training_accepts_recent_completed_bars(monkeypatch):
    import ml.hourly_trainer as module

    monkeypatch.setattr(module, "_MAX_BAR_AGE_SECONDS", 7200.0)
    recent = _bars(datetime.now(UTC) - timedelta(minutes=30))
    fresh, reason = module.HourlyTrainer._training_data_fresh(recent)
    assert fresh is True
    assert reason == "fresh"


def test_stale_cycle_is_recorded_and_never_runs_update_or_retrain(monkeypatch):
    import ml.hourly_trainer as module

    trainer = module.HourlyTrainer(enabled=True, symbols=["XAU_USD"])
    stale = _bars(datetime.now(UTC) - timedelta(days=1))

    async def fetch(*_args, **_kwargs):
        return stale

    async def update(*_args, **_kwargs):
        raise AssertionError("stale data reached online update")

    async def retrain(*_args, **_kwargs):
        raise AssertionError("stale data reached full retrain")

    monkeypatch.setattr(trainer, "_fetch_recent_bars", fetch)
    monkeypatch.setattr(trainer, "_online_update", update)
    monkeypatch.setattr(trainer, "_full_retrain", retrain)

    deferred = []
    # `data_layer.orchestrator` as an attribute is the MarketDataOrchestrator
    # instance (the package re-exports it under the module's name), so patch the
    # module object itself.
    import importlib

    orchestrator_module = importlib.import_module("data_layer.orchestrator")
    monkeypatch.setattr(
        orchestrator_module,
        "defer_feed_work",
        lambda **kwargs: deferred.append(kwargs) or kwargs,
    )

    asyncio.run(trainer._run_cycle())

    assert deferred and deferred[0]["kind"] == "ml_training_cycle"
