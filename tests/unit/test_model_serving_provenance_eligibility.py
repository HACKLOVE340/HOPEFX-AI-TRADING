from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


class _Registry:
    def __init__(self, entry: dict):
        self.entry = entry

    def active_version(self):
        return self.entry

    def verify_active(self):
        return True, "ok"


def _entry(**overrides):
    base = {
        "name": "candidate_v1",
        "file": "/tmp/candidate.pkl",
        "sha256": "a" * 64,
        "state": "active",
        "symbol": "XAU_USD",
        "timeframe_s": 86400,
        "target_horizon_bars": 5,
        "oos_accuracy": 0.66,
        "oos_majority_baseline_accuracy": 0.55,
        "oos_auc_ci_low": 0.56,
        "oos_leakage_contaminated": False,
    }
    base.update(overrides)
    return base


def _skill_ok(*args, **kwargs):
    return SimpleNamespace(passed=True, weight=1.0, reason="measured skill")


def test_active_model_requires_timeframe_provenance(monkeypatch):
    import ml.component_skill as cs
    import ml.model_eligibility as me
    import ml.model_registry as mr

    entry = _entry()
    entry.pop("timeframe_s")
    monkeypatch.setattr(mr, "get_registry", lambda: _Registry(entry))
    monkeypatch.setattr(cs, "registry_model_weight", _skill_ok)

    result = me.active_model_eligibility("XAU_USD")

    assert result.allowed is False
    assert result.code == "TIMEFRAME_CONTRACT_MISSING"


def test_active_model_requires_target_horizon_provenance(monkeypatch):
    import ml.component_skill as cs
    import ml.model_eligibility as me
    import ml.model_registry as mr

    entry = _entry()
    entry.pop("target_horizon_bars")
    monkeypatch.setattr(mr, "get_registry", lambda: _Registry(entry))
    monkeypatch.setattr(cs, "registry_model_weight", _skill_ok)

    result = me.active_model_eligibility("XAU_USD")

    assert result.allowed is False
    assert result.code == "TARGET_HORIZON_CONTRACT_MISSING"


def test_serving_timeframe_must_match_registry_contract(monkeypatch):
    import ml.component_skill as cs
    import ml.model_eligibility as me
    import ml.model_registry as mr

    entry = _entry(timeframe_s=86400)
    monkeypatch.setattr(mr, "get_registry", lambda: _Registry(entry))
    monkeypatch.setattr(cs, "registry_model_weight", _skill_ok)

    result = me.active_model_eligibility("XAU_USD", expected_timeframe_s=3600)

    assert result.allowed is False
    assert result.code == "TIMEFRAME_MISMATCH"


def test_complete_serving_provenance_can_reach_skill_gate(monkeypatch):
    import ml.component_skill as cs
    import ml.model_eligibility as me
    import ml.model_registry as mr

    entry = _entry()
    monkeypatch.setattr(mr, "get_registry", lambda: _Registry(entry))
    monkeypatch.setattr(cs, "registry_model_weight", _skill_ok)

    result = me.active_model_eligibility("XAU_USD", expected_timeframe_s=86400)

    assert result.allowed is True
    assert result.code == "ELIGIBLE"


def test_contradictory_horizon_provenance_is_refused(monkeypatch):
    import ml.component_skill as cs
    import ml.model_eligibility as me
    import ml.model_registry as mr

    entry = _entry(target_horizon_bars=5, horizon=1)
    monkeypatch.setattr(mr, "get_registry", lambda: _Registry(entry))
    monkeypatch.setattr(cs, "registry_model_weight", _skill_ok)

    result = me.active_model_eligibility("XAU_USD", expected_timeframe_s=86400)

    assert result.allowed is False
    assert result.code == "TARGET_HORIZON_CONTRACT_MISSING"
