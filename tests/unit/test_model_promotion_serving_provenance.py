from __future__ import annotations

import datetime as dt
from unittest.mock import patch

import pytest

from ml.model_registry import ModelRegistry
from tests.unit.model_trade_fixture import bind_trades

pytestmark = pytest.mark.unit

_GOOD = {
    "oos_accuracy": 0.70,
    "oos_auc": 0.72,
    "oos_p_value": 0.001,
    "sharpe_gate_passed": True,
    "n_trades": 700,
    "sharpe": 1.5,
    "oos_majority_baseline_accuracy": 0.55,
    "oos_auc_ci_low": 0.56,
    "data_end": dt.date.today().isoformat(),
}


def _candidate(tmp_path, **provenance):
    artifact = tmp_path / "candidate.pkl"
    artifact.write_bytes(b"candidate-serving-provenance")
    registry = ModelRegistry(tmp_path / "registry.json")
    registry.register("candidate", artifact, **_GOOD, **provenance)
    bind_trades(registry._path, artifact)
    return registry


@pytest.mark.parametrize(
    ("provenance", "message"),
    [
        ({"timeframe_s": 86400, "target_horizon_bars": 5}, "instrument contract missing"),
        ({"symbol": "XAU_USD", "target_horizon_bars": 5}, "timeframe contract"),
        ({"symbol": "XAU_USD", "timeframe_s": 86400}, "target horizon"),
    ],
)
def test_promotion_refuses_incomplete_serving_provenance(tmp_path, provenance, message):
    registry = _candidate(tmp_path, **provenance)

    with patch.object(registry, "_pnl_reconciliation_check", return_value=(True, "ok")):
        with pytest.raises(RuntimeError, match=message):
            registry.promote("candidate")

    assert registry.active_version() is None
    assert registry.get_version("candidate")["state"] == "staging"


def test_promotion_refuses_contradictory_target_horizons(tmp_path):
    registry = _candidate(
        tmp_path,
        symbol="XAU_USD",
        timeframe_s=86400,
        target_horizon_bars=5,
    )
    manifest = registry._load()
    manifest["versions"]["candidate"]["horizon"] = 1
    registry._save(manifest)

    with patch.object(registry, "_pnl_reconciliation_check", return_value=(True, "ok")):
        with pytest.raises(RuntimeError, match="target horizon"):
            registry.promote("candidate")

    assert registry.active_version() is None


def test_complete_serving_provenance_reaches_later_promotion_gates(tmp_path):
    registry = _candidate(
        tmp_path,
        symbol="XAU_USD",
        timeframe_s=86400,
        target_horizon_bars=5,
    )

    with patch.object(registry, "_pnl_reconciliation_check", return_value=(False, "sentinel P&L refusal")):
        with pytest.raises(RuntimeError, match="sentinel P&L refusal"):
            registry.promote("candidate")
