from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.unit


def _entry(**overrides):
    data = {
        "name": "candidate",
        "file": "ml/saved_models/advanced_oos.pkl",
        "sha256": "abc",
        "symbol": "XAUUSD",
        # Serving timeframe is part of the contract; without it eligibility refuses
        # before the skill check these tests are about.
        "timeframe_s": 86400,
        # Target horizon provenance: the registry records it as `horizon`.
        "horizon": 5,
        "oos_auc_ci_low": 0.55,
        "oos_balanced_accuracy": 0.55,
        "oos_majority_baseline_accuracy": 0.50,
        "oos_n": 1000,
        "oos_leakage_contaminated": False,
    }
    data.update(overrides)
    return data


def _registry(entry):
    reg = MagicMock(spec=["active_version", "verify_active"])
    reg.active_version.return_value = entry
    reg.verify_active.return_value = (True, "ok")
    return reg


def test_leakage_contaminated_active_model_is_never_live_eligible():
    from ml.model_eligibility import active_model_eligibility

    with patch("ml.model_registry.get_registry", return_value=_registry(_entry(oos_leakage_contaminated=True))):
        result = active_model_eligibility("XAUUSD")

    assert result.allowed is False
    assert result.code == "LEAKAGE_CONTAMINATED"


def test_model_validated_on_gc_f_is_not_relabelled_as_xauusd():
    from ml.model_eligibility import active_model_eligibility

    with patch("ml.model_registry.get_registry", return_value=_registry(_entry(symbol="GC=F"))):
        result = active_model_eligibility("XAU_USD")

    assert result.allowed is False
    assert result.code == "INSTRUMENT_MISMATCH"


def test_unproven_oos_skill_is_refused_even_when_integrity_matches():
    from ml.model_eligibility import active_model_eligibility

    entry = _entry()
    entry.pop("oos_auc_ci_low")
    with patch("ml.model_registry.get_registry", return_value=_registry(entry)):
        result = active_model_eligibility("XAUUSD")

    assert result.allowed is False
    assert result.code == "SKILL_UNPROVEN"


def test_committed_registry_has_no_contaminated_active_model():
    """Known-contaminated bytes remain explicitly quarantined in the registry."""
    registry_path = Path(__file__).parents[2] / "ml" / "saved_models" / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    active = registry.get("active_version")
    assert active == "xgb_horizon5_v3"
    assert registry["versions"]["xgb_horizon5_v3"]["state"] == "quarantined"
    assert registry["versions"][active].get("oos_leakage_contaminated") is True
