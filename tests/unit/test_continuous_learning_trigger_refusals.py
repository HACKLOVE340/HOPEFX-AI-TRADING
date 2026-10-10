# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Refusal paths of ``RetrainingOrchestrator.trigger_retraining``.

Every refusal must happen before any training starts, and a lease that was
acquired must be released on every path out.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import ml.continuous_learning as cl

pytestmark = pytest.mark.unit


class _FakeLease:
    instances: list[_FakeLease] = []
    acquire_result: bool | Exception = True

    def __init__(self, event_bus) -> None:
        self.event_bus = event_bus
        self.released = False
        _FakeLease.instances.append(self)

    async def acquire(self) -> bool:
        if isinstance(_FakeLease.acquire_result, Exception):
            raise _FakeLease.acquire_result
        return _FakeLease.acquire_result

    async def release(self) -> None:
        self.released = True


@pytest.fixture(autouse=True)
def _fake_lease(monkeypatch):
    _FakeLease.instances = []
    _FakeLease.acquire_result = True
    monkeypatch.setattr(cl, "_MLMutationLease", _FakeLease)
    monkeypatch.setattr(cl, "_shared_retrain_cooldown_active", AsyncMock(return_value=False))
    yield


def _registry() -> MagicMock:
    registry = MagicMock()
    registry.register = MagicMock()
    return registry


def _drift() -> SimpleNamespace:
    return SimpleNamespace(drift_detected=True, reasons=["test"])


def test_no_registry_refuses_before_any_lease_is_taken():
    return asyncio.run(_test_no_registry_refuses_before_any_lease_is_taken())


async def _test_no_registry_refuses_before_any_lease_is_taken():
    orch = cl.RetrainingOrchestrator()
    assert await orch.trigger_retraining(_drift()) is None
    assert _FakeLease.instances == []


def test_a_registry_without_register_is_refused():
    return asyncio.run(_test_a_registry_without_register_is_refused())


async def _test_a_registry_without_register_is_refused():
    orch = cl.RetrainingOrchestrator()
    assert await orch.trigger_retraining(_drift(), model_registry=SimpleNamespace()) is None
    assert _FakeLease.instances == []


def test_a_coordination_failure_while_acquiring_refuses_and_takes_no_lease():
    return asyncio.run(_test_a_coordination_failure_while_acquiring_refuses_and_takes_no_lease())


async def _test_a_coordination_failure_while_acquiring_refuses_and_takes_no_lease():
    _FakeLease.acquire_result = cl.ContinuousLearningCoordinationError("redis down")
    orch = cl.RetrainingOrchestrator()
    assert await orch.trigger_retraining(_drift(), model_registry=_registry()) is None
    # acquire() raised, so the try/finally that releases was never entered.
    assert all(not lease.released for lease in _FakeLease.instances)


def test_another_worker_owning_the_lease_skips_the_run():
    return asyncio.run(_test_another_worker_owning_the_lease_skips_the_run())


async def _test_another_worker_owning_the_lease_skips_the_run():
    _FakeLease.acquire_result = False
    orch = cl.RetrainingOrchestrator()
    assert await orch.trigger_retraining(_drift(), model_registry=_registry()) is None


def test_an_active_shared_cooldown_skips_and_releases_the_lease(monkeypatch):
    return asyncio.run(_test_an_active_shared_cooldown_skips_and_releases_the_lease(monkeypatch))


async def _test_an_active_shared_cooldown_skips_and_releases_the_lease(monkeypatch):
    monkeypatch.setattr(cl, "_shared_retrain_cooldown_active", AsyncMock(return_value=True))
    orch = cl.RetrainingOrchestrator()
    assert await orch.trigger_retraining(_drift(), model_registry=_registry()) is None
    assert len(_FakeLease.instances) == 1
    assert _FakeLease.instances[0].released is True


def test_a_local_cooldown_skips_without_training_and_releases_the_lease():
    return asyncio.run(_test_a_local_cooldown_skips_without_training_and_releases_the_lease())


async def _test_a_local_cooldown_skips_without_training_and_releases_the_lease():
    orch = cl.RetrainingOrchestrator()
    orch._failure_cooldown_until = datetime.now(UTC) + timedelta(minutes=5)

    assert await orch.trigger_retraining(_drift(), model_registry=_registry()) is None
    # The real locked path refused on cooldown: state never left IDLE.
    assert orch._state == cl.RetrainingState.IDLE
    assert _FakeLease.instances[0].released is True


def test_a_run_already_in_progress_is_not_started_twice():
    return asyncio.run(_test_a_run_already_in_progress_is_not_started_twice())


async def _test_a_run_already_in_progress_is_not_started_twice():
    orch = cl.RetrainingOrchestrator()
    orch._state = cl.RetrainingState.TRAINING  # the real locked path checks state

    assert await orch.trigger_retraining(_drift(), model_registry=_registry()) is None
    assert _FakeLease.instances[0].released is True


def test_a_successful_locked_run_result_is_returned_and_the_lease_released():
    return asyncio.run(_test_a_successful_locked_run_result_is_returned_and_the_lease_released())


async def _test_a_successful_locked_run_result_is_returned_and_the_lease_released():
    orch = cl.RetrainingOrchestrator()
    orch._trigger_retraining_locked = AsyncMock(return_value="challenger-v7")

    assert await orch.trigger_retraining(_drift(), model_registry=_registry()) == "challenger-v7"
    assert _FakeLease.instances[0].released is True
