# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Refusals inside the locked stages of ``RetrainingOrchestrator.trigger_retraining``.

``test_continuous_learning_trigger_refusals.py`` covers the refusals that happen
before the locked run starts. These cover the ones after it: an unproven target
horizon, too little data, a failed training or validation step, and a shared
cooldown that another worker claimed first. Each must refuse without registering
a model, leave the state where the code sets it, and release the lease.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pandas as pd
import pytest

import ml.continuous_learning as cl

pytestmark = pytest.mark.unit


class _FakeLease:
    instances: list[_FakeLease] = []

    def __init__(self, event_bus) -> None:
        self.event_bus = event_bus
        self.token = "lease-token"
        self.released = False
        _FakeLease.instances.append(self)

    async def acquire(self) -> bool:
        return True

    async def ensure_owned(self) -> None:
        return None

    async def release(self) -> None:
        self.released = True


@pytest.fixture(autouse=True)
def _stages(monkeypatch):
    _FakeLease.instances = []
    monkeypatch.setattr(cl, "_MLMutationLease", _FakeLease)
    monkeypatch.setattr(cl, "_shared_retrain_cooldown_active", AsyncMock(return_value=False))
    monkeypatch.setattr(cl, "_claim_shared_retrain_cooldown", AsyncMock(return_value=True))
    monkeypatch.setattr(cl, "_release_shared_retrain_cooldown", AsyncMock(return_value=None))
    yield


def _registry() -> MagicMock:
    registry = MagicMock()
    registry.register = MagicMock(return_value="v-new")
    return registry


def _drift() -> SimpleNamespace:
    return SimpleNamespace(drift_detected=True, reasons=["test"])


def _orch_with(monkeypatch, *, horizon=5, data=None, train=("/tmp/model.pkl", {}), valid=True):
    """An orchestrator whose every stage is a stub, so only the refusal is under test."""
    orch = cl.RetrainingOrchestrator()
    monkeypatch.setattr(orch, "_resolve_retraining_target_horizon", lambda: horizon)
    frame = pd.DataFrame({"x": range(1500)}) if data is None else data
    collect = AsyncMock(return_value=frame)
    training = AsyncMock(return_value=train)
    validate = AsyncMock(return_value=valid)
    register = AsyncMock(return_value="v-new")
    monkeypatch.setattr(orch, "_collect_training_data", collect)
    monkeypatch.setattr(orch, "_train_model", training)
    monkeypatch.setattr(orch, "_validate_model", validate)
    monkeypatch.setattr(orch, "_register_model", register)
    return SimpleNamespace(
        orch=orch,
        collect=collect,
        train=training,
        validate=validate,
        register=register,
    )


def _assert_failed_and_idled(orch) -> None:
    """A refused run is recorded as FAILED, then the ``finally`` in
    ``trigger_retraining`` returns the machine to IDLE and starts the retry
    cooldown. A refusal must not leave the orchestrator stuck or retry at once."""
    assert orch._state == cl.RetrainingState.IDLE
    assert orch._failure_cooldown_until is not None


def _run(orch, registry=None):
    return asyncio.run(orch.trigger_retraining(_drift(), model_registry=registry or _registry()))


def test_an_unproven_target_horizon_refuses_before_any_data_is_collected(monkeypatch):
    stub = _orch_with(monkeypatch, horizon=None)

    assert _run(stub.orch) is None
    _assert_failed_and_idled(stub.orch)
    stub.collect.assert_not_called()
    stub.register.assert_not_called()
    assert _FakeLease.instances[0].released is True


def test_too_few_training_rows_refuse_before_training(monkeypatch):
    stub = _orch_with(monkeypatch, data=pd.DataFrame({"x": range(999)}))

    assert _run(stub.orch) is None
    _assert_failed_and_idled(stub.orch)
    stub.train.assert_not_called()
    stub.register.assert_not_called()
    assert _FakeLease.instances[0].released is True


def test_no_training_data_at_all_refuses_before_training(monkeypatch):
    stub = _orch_with(monkeypatch)
    stub.collect.return_value = None

    assert _run(stub.orch) is None
    _assert_failed_and_idled(stub.orch)
    stub.train.assert_not_called()
    assert _FakeLease.instances[0].released is True


def test_a_failed_training_step_registers_nothing(monkeypatch):
    stub = _orch_with(monkeypatch, train=(None, {}))

    assert _run(stub.orch) is None
    _assert_failed_and_idled(stub.orch)
    stub.validate.assert_not_called()
    stub.register.assert_not_called()
    assert _FakeLease.instances[0].released is True


def test_a_candidate_that_fails_validation_is_never_registered(monkeypatch):
    stub = _orch_with(monkeypatch, valid=False)

    assert _run(stub.orch) is None
    _assert_failed_and_idled(stub.orch)
    stub.register.assert_not_called()
    assert _FakeLease.instances[0].released is True


def test_a_cooldown_another_worker_claimed_first_stops_registration(monkeypatch):
    monkeypatch.setattr(cl, "_claim_shared_retrain_cooldown", AsyncMock(return_value=False))
    stub = _orch_with(monkeypatch)
    registry = _registry()

    assert _run(stub.orch, registry) is None
    # Not a failure: the other worker is the one that registers, so the state
    # returns to IDLE rather than FAILED.
    assert stub.orch._state == cl.RetrainingState.IDLE
    stub.register.assert_not_called()
    registry.register.assert_not_called()
    assert _FakeLease.instances[0].released is True
