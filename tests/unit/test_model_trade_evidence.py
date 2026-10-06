"""The trade gate refuses claimed, stale, corrupted, and incomplete receipts."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from ml.model_registry import ModelRegistry
from ml.verify_model import validate_trade_evidence
from tests.unit.model_trade_fixture import bind_trades


@pytest.fixture
def receipt(tmp_path: Path):
    artifact = tmp_path / "model.pkl"
    artifact.write_bytes(b"fitted model")
    registry = ModelRegistry(tmp_path / "registry.json")
    entry = registry.register(
        "candidate",
        artifact,
        oos_accuracy=0.7,
        oos_p_value=0.001,
        oos_majority_baseline_accuracy=0.55,
        oos_auc_ci_low=0.56,
        sharpe_gate_passed=True,
        n_trades=700,
        sharpe=1.5,
        data_end=__import__("datetime").date.today().isoformat(),
        symbol="XAU_USD",
        timeframe_s=86400,
        target_horizon_bars=5,
    )
    bind_trades(registry._path, artifact)
    path = tmp_path / "trade_evidence.json"
    return registry, entry, path


def test_a_reconciled_ledger_can_be_verified(receipt):
    _reg, entry, path = receipt
    ok, _reason, metrics = validate_trade_evidence(path, entry["sha256"])
    assert ok is True
    assert metrics["n_trades"] == 700
    assert metrics["sharpe_se"] <= 0.10


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong_digest",
        "missing_cost",
        "forged_net",
        "duplicate",
        "nan",
        "negative_cost",
        "too_few",
        "claimed_summary",
        "missing_annualization",
        "inflated_annualization",
        "zero_dispersion",
    ],
)
def test_promotion_refuses_untrusted_trade_evidence(receipt, mutation):
    reg, entry, path = receipt
    data = json.loads(path.read_text())
    rows = data["symbols"][0]["trades"]
    if mutation == "wrong_digest":
        data["model_sha256"] = "0" * 64
    elif mutation == "missing_cost":
        rows[0].pop("cost_return")
    elif mutation == "forged_net":
        rows[0]["net_return"] = 5
    elif mutation == "duplicate":
        rows[1]["id"] = rows[0]["id"]
    elif mutation == "nan":
        rows[0]["net_return"] = float("nan")
    elif mutation == "negative_cost":
        rows[0]["cost_return"] = -0.01
    elif mutation == "too_few":
        del rows[599:]
    elif mutation == "claimed_summary":
        manifest = reg._load()
        manifest["versions"]["candidate"]["sharpe"] = 6.0
        reg._save(manifest)
    elif mutation == "missing_annualization":
        data.pop("annualization_factor")
    elif mutation == "inflated_annualization":
        data["annualization_factor"] = 100
    elif mutation == "zero_dispersion":
        for row in rows:
            row["raw_return"] = row["cost_return"] + 0.001
            row["net_return"] = 0.001
    path.write_text(json.dumps(data))
    with patch.object(reg, "_pnl_reconciliation_check", return_value=(True, "ok")):
        with pytest.raises(RuntimeError, match="Promotion gate BLOCKED"):
            reg.promote("candidate")
    assert reg.active_version() is None
    assert reg.get_version("candidate")["state"] == "staging"


def test_model_digest_changes_after_receipt_was_written(receipt):
    reg, entry, path = receipt
    artifact = path.parent / "model.pkl"
    artifact.write_bytes(b"new fitted model")
    with patch.object(reg, "_pnl_reconciliation_check", return_value=(True, "ok")):
        with pytest.raises(RuntimeError, match="BLOCKED"):
            reg.promote("candidate")
