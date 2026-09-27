"""Trade evidence must be measured before a model can be promoted or allocated."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest


def test_live_gate_rejects_report_flag_without_measured_trade_count_or_se(tmp_path):
    from core.live_trading_gate import LiveTradingGate

    path = tmp_path / "backtest" / "results" / "multi_symbol_report.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"pooled": {"sharpe_gate_passed": True}}))
    with patch("core.live_trading_gate.ROOT", tmp_path):
        passed, reason = LiveTradingGate()._check_sharpe_gate()
    assert passed is False
    assert "unmeasured" in reason.lower()


def test_live_gate_rejects_authoritative_flag_with_insufficient_trades(tmp_path):
    from core.live_trading_gate import LiveTradingGate

    path = tmp_path / "ml" / "saved_models" / "advanced_oos_meta.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "sharpe_gate_authoritative": {
                    "gate_passed": True,
                    "pooled_n_trades": 5,
                    "pooled_sharpe_se": 0.01,
                }
            }
        )
    )
    with patch("core.live_trading_gate.ROOT", tmp_path):
        passed, reason = LiveTradingGate()._check_sharpe_gate()
    assert passed is False
    assert "5" in reason


def test_live_gate_does_not_use_oos_bars_as_trades(tmp_path):
    from core.live_trading_gate import LiveTradingGate

    path = tmp_path / "ml" / "saved_models" / "advanced_oos_meta.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "oos_n": 2016,
                "sharpe_gate": {
                    "status": "unmeasured",
                    "gate_passed": False,
                    "target_n": 600,
                },
            }
        )
    )
    with patch("core.live_trading_gate.ROOT", tmp_path):
        passed, reason = LiveTradingGate()._check_sharpe_gate()
    assert passed is False
    assert "unmeasured" in reason.lower()
    assert "2016" not in reason


def test_model_registry_bootstrap_does_not_count_classification_bars(tmp_path):
    from ml.model_registry import ModelRegistry

    model = tmp_path / "model.pkl"
    model.write_bytes(b"test artifact")
    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"oos_n": 2016, "sharpe_gate": {"status": "unmeasured"}}))
    entry = ModelRegistry(registry_path=tmp_path / "registry.json").bootstrap_from_meta(
        meta_path=meta, model_path=model, name="test"
    )
    assert entry is not None
    assert entry["n_trades"] is None
    assert entry["sharpe_gate_passed"] is False


def test_allocator_does_not_seed_pod_with_unmeasured_trade_metrics(tmp_path, monkeypatch):
    import portfolio.strategy_allocator as allocator

    meta = tmp_path / "ml" / "saved_models" / "advanced_oos_meta.json"
    meta.parent.mkdir(parents=True)
    meta.write_text(json.dumps({"oos_n": 2016, "sharpe_gate": {"status": "unmeasured"}}))
    monkeypatch.setattr(allocator, "REGISTRY_PATH", tmp_path / "data" / "edge_registry.json")
    with patch.object(allocator, "__file__", str(tmp_path / "portfolio" / "strategy_allocator.py")):
        instance = allocator.StrategyAllocator()
    assert instance.registry.get("xgb_horizon5") is None
    assert instance.compute_weights() == {}


def test_live_api_reports_unmeasured_instead_of_zero_trades(monkeypatch):
    from fastapi import HTTPException
    from api import trading

    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(
        trading,
        "_read_oos_meta",
        lambda: {"oos_n": 2016, "sharpe_gate": {"status": "unmeasured", "gate_passed": False}},
    )
    with pytest.raises(HTTPException) as exc:
        trading._check_live_deployment_gates()
    assert exc.value.status_code == 503
    assert "unmeasured" in exc.value.detail.lower()
    assert "have 0" not in exc.value.detail.lower()


def test_live_api_rejects_passed_flag_with_no_measured_trade_evidence(monkeypatch):
    from fastapi import HTTPException
    from api import trading

    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setattr(trading, "_read_oos_meta", lambda: {"oos_n": 2016, "sharpe_gate": {"gate_passed": True}})
    with pytest.raises(HTTPException) as exc:
        trading._check_live_deployment_gates()
    assert exc.value.status_code == 503
    assert "unmeasured" in exc.value.detail.lower()
