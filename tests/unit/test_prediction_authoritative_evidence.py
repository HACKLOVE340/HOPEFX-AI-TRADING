# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from brain.hopefx_brain import HOPEFXBrain
from ml.component_skill import active_model_weight

UTC = timezone.utc


class _ConeProvider:
    def __init__(self, result):
        self._result = result

    def get_last_result(self):
        return self._result


def _cone_result(*, symbol="XAU_USD", confidence=0.84, age_seconds=0, error=None):
    return SimpleNamespace(
        symbol=symbol,
        cone_merged={"confidence_merged": confidence},
        computed_at=datetime.now(UTC) - timedelta(seconds=age_seconds),
        error=error,
    )


def test_brain_reads_fresh_authoritative_cone_confidence():
    brain = HOPEFXBrain()
    brain.inject(cone_provider=_ConeProvider(_cone_result(confidence=0.84)))

    assert brain._cone_strength("XAUUSD") == pytest.approx(0.84)


@pytest.mark.parametrize(
    "result",
    [
        None,
        _cone_result(symbol="EUR_USD"),
        _cone_result(confidence=float("nan")),
        _cone_result(confidence=1.5),
        _cone_result(age_seconds=3600),
        _cone_result(error="pipeline failed"),
    ],
)
def test_brain_refuses_invalid_or_stale_cone_evidence(result):
    brain = HOPEFXBrain(config={"cone_max_age_seconds": 30})
    brain.inject(cone_provider=_ConeProvider(result))

    assert brain._cone_strength("XAUUSD") == 0.0


def test_active_model_weight_is_zero_when_registry_integrity_is_not_proven(monkeypatch):
    registry = MagicMock()
    registry.active_version.return_value = {
        "name": "active",
        "sha256": "abc",
        "oos_accuracy": 0.70,
        "oos_majority_baseline_accuracy": 0.55,
        "oos_auc_ci_low": 0.60,
    }
    registry.verify_active.return_value = (False, "checksum mismatch")
    registry.audit_manifest.return_value = {"ok": False, "metric_conflicts": [{"active_among_them": True}]}

    import ml.model_registry as model_registry

    monkeypatch.setattr(model_registry, "get_registry", lambda: registry)
    weight = active_model_weight()

    assert weight.weight == 0.0
    assert weight.passed is False
    assert "integrity" in weight.reason.lower()


def test_active_model_weight_requires_consistent_manifest(monkeypatch):
    registry = MagicMock()
    registry.active_version.return_value = {
        "name": "active",
        "sha256": "abc",
        "oos_accuracy": 0.70,
        "oos_majority_baseline_accuracy": 0.55,
        "oos_auc_ci_low": 0.60,
    }
    registry.verify_active.return_value = (True, "ok")
    registry.audit_manifest.return_value = {"ok": False, "metric_conflicts": [{"active_among_them": True}]}

    import ml.model_registry as model_registry

    monkeypatch.setattr(model_registry, "get_registry", lambda: registry)
    weight = active_model_weight()

    assert weight.weight == 0.0
    assert "manifest" in weight.reason.lower()
