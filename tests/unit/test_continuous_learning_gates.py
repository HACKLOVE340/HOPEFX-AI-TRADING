# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Continuous-learning admission gates: retrain cooldowns and target-horizon resolution.

A retrain is refused while a failure or success cooldown holds, and a challenger
is never trained on a horizon the serving champion does not declare.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import ml.continuous_learning as cl


def _orch() -> cl.RetrainingOrchestrator:
    return cl.RetrainingOrchestrator()


def test_a_fresh_orchestrator_may_retrain():
    assert _orch().can_retrain is True
    assert _orch().failure_cooldown_remaining_s == 0.0


def test_an_active_failure_cooldown_blocks_and_reports_the_remaining_time():
    orch = _orch()
    orch._failure_cooldown_until = datetime.now(UTC) + timedelta(minutes=10)
    assert orch.can_retrain is False
    assert 500 < orch.failure_cooldown_remaining_s <= 600


def test_an_expired_failure_cooldown_no_longer_blocks():
    orch = _orch()
    orch._failure_cooldown_until = datetime.now(UTC) - timedelta(seconds=1)
    assert orch.can_retrain is True
    assert orch.failure_cooldown_remaining_s == 0.0


def test_a_recent_success_blocks_until_the_cooldown_passes():
    orch = _orch()
    orch._last_retrain = datetime.now(UTC) - timedelta(minutes=1)
    assert orch.can_retrain is False
    orch._last_retrain = datetime.now(UTC) - timedelta(days=30)
    assert orch.can_retrain is True


def test_the_horizon_is_refused_without_a_usable_registry(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    orch = _orch()
    assert orch._resolve_retraining_target_horizon() is None
    orch._model_registry = SimpleNamespace()  # no active_version: not a registry
    assert orch._resolve_retraining_target_horizon() is None


def test_local_development_without_a_registry_uses_a_one_bar_horizon(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    assert _orch()._resolve_retraining_target_horizon() == 1


def test_the_champions_declared_horizon_is_used(monkeypatch):
    import ml.model_registry as mr

    orch = _orch()
    registry = MagicMock()
    registry.active_version.return_value = {"name": "champ"}
    orch._model_registry = registry
    monkeypatch.setattr(mr, "resolve_target_horizon_bars", lambda active: 5)
    assert orch._resolve_retraining_target_horizon() == 5


def test_a_missing_or_contradictory_horizon_refuses(monkeypatch):
    import ml.model_registry as mr

    orch = _orch()
    registry = MagicMock()
    registry.active_version.return_value = {"name": "champ"}
    orch._model_registry = registry
    monkeypatch.setattr(mr, "resolve_target_horizon_bars", lambda active: None)
    assert orch._resolve_retraining_target_horizon() is None


def test_a_resolver_error_refuses_rather_than_guessing(monkeypatch):
    import ml.model_registry as mr

    orch = _orch()
    registry = MagicMock()
    registry.active_version.side_effect = RuntimeError("manifest unreadable")
    orch._model_registry = registry
    monkeypatch.setattr(mr, "resolve_target_horizon_bars", lambda active: 5)
    assert orch._resolve_retraining_target_horizon() is None


# ── shared retrain cooldown (multi-worker) ──────────────────────────────────


@pytest.mark.asyncio
async def test_the_shared_cooldown_is_a_no_op_outside_distributed_mode(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    assert await cl._shared_retrain_cooldown_active(None) is False
    assert await cl._claim_shared_retrain_cooldown(None, "t") is True
    await cl._release_shared_retrain_cooldown(None, "t")


@pytest.mark.asyncio
async def test_the_shared_cooldown_claims_once_and_releases_only_its_own_token(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(cl, "_RETRAIN_COOLDOWN_HOURS", 6)
    store: dict[str, str] = {}

    class _Redis:
        async def exists(self, key):
            return int(key in store)

        async def set(self, key, value, nx=False, ex=None):
            if nx and key in store:
                return False
            store[key] = value
            return True

        async def eval(self, script, numkeys, key, token):
            if store.get(key) == token:
                del store[key]
                return 1
            return 0

    bus = SimpleNamespace(_degraded=False, _redis=_Redis())
    assert await cl._shared_retrain_cooldown_active(bus) is False
    assert await cl._claim_shared_retrain_cooldown(bus, "worker-a") is True
    assert await cl._shared_retrain_cooldown_active(bus) is True
    assert await cl._claim_shared_retrain_cooldown(bus, "worker-b") is False

    await cl._release_shared_retrain_cooldown(bus, "worker-b")  # not the holder
    assert await cl._shared_retrain_cooldown_active(bus) is True
    await cl._release_shared_retrain_cooldown(bus, "worker-a")
    assert await cl._shared_retrain_cooldown_active(bus) is False


@pytest.mark.asyncio
async def test_background_shadow_check_never_promotes_a_model(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("WEB_CONCURRENCY", "1")

    class _Registry:
        def __init__(self):
            self.promoted: list[str] = []

        def promote(self, version_id: str) -> None:
            self.promoted.append(version_id)

    registry = _Registry()
    challenger = cl.ChampionChallenger(model_registry=registry)
    challenger._test_significance = lambda result: True
    shadow = cl.ShadowDeployment()
    shadow._shadows["candidate-v2"] = cl.ShadowResult(
        model_version="candidate-v2",
        predictions=10_000,
        correct_predictions=7_000,
        champion_correct_predictions=6_000,
        total_pnl=120.0,
        champion_pnl=100.0,
    )

    pipeline = cl.ContinuousLearningPipeline()
    pipeline._champion_challenger = challenger
    pipeline._shadow = shadow

    await pipeline._check_promotions()

    assert registry.promoted == []
    assert "candidate-v2" in shadow.get_shadow_results()


@pytest.mark.asyncio
async def test_a_failing_cooldown_check_fails_closed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(cl, "_RETRAIN_COOLDOWN_HOURS", 6)
    redis = MagicMock()
    redis.exists = AsyncMock(side_effect=OSError("redis down"))
    bus = SimpleNamespace(_degraded=False, _redis=redis)
    with pytest.raises(cl.ContinuousLearningCoordinationError, match="cooldown check failed"):
        await cl._shared_retrain_cooldown_active(bus)
