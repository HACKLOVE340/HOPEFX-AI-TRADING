# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A detected drift must change what the risk manager DOES, not what it displays.

`ml/drift_detector` measured drift, `/superadmin` displayed it, and no execution
path read it. A model whose live output had measurably stopped matching the
distribution it was validated on kept producing signals at full size. The
measurement was real and the trading did not change — the exact "disconnected AI
system" failure this audit exists to rule out.

These tests drive `RiskManager.validate_trade`, the single choke point every
order passes through, with a real `DriftDetectorService` in the detected state,
and assert on the refusal.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def risk_manager():
    from risk.manager import RiskManager

    manager = RiskManager()
    manager._config.max_open_positions = 5
    manager._state.account_equity = 100_000.0
    manager._state.open_positions = 0
    return manager


def _detector_with_status(status: str, model: str = "XAU_USD_xgb"):
    """A detector whose single tracker reports *status*."""
    from unittest.mock import MagicMock

    detector = MagicMock()
    detector.get_all_drift.return_value = {
        "drift_reports": [{"model": model, "status": status}],
        "total": 1,
    }
    detector.get_drift_report.return_value = {"model": model, "status": status}
    return detector


def _patch_detector(monkeypatch, detector):
    import ml.drift_detector as dd

    monkeypatch.setattr(dd, "get_drift_detector", lambda: detector)


def test_a_drifted_model_refuses_the_trade(risk_manager, monkeypatch):
    _patch_detector(monkeypatch, _detector_with_status("drift_detected"))

    allowed, reason = risk_manager.validate_trade("XAU_USD", quantity=1.0)

    assert allowed is False, "a drifted model still produced an approved trade"
    assert reason.startswith("model_drift:"), reason
    assert "XAU_USD_xgb" in reason


def test_a_stable_model_does_not_refuse(risk_manager, monkeypatch):
    """The gate must not become a permanent halt; a working model still trades."""
    _patch_detector(monkeypatch, _detector_with_status("stable"))

    allowed, reason = risk_manager.validate_trade("XAU_USD", quantity=1.0)

    assert allowed is True, reason
    assert reason == "approved"


@pytest.mark.parametrize("status", ["warming_up", "reference_insufficient", "not_monitored", "unmeasured"])
def test_an_unmeasured_state_is_not_a_refusal(risk_manager, monkeypatch, status):
    """Unknown is not wrong.

    Refusing on `warming_up` would halt every strategy on every fresh process —
    a control that gets switched off in a week, taking the useful refusals with
    it.
    """
    _patch_detector(monkeypatch, _detector_with_status(status))

    allowed, _reason = risk_manager.validate_trade("XAU_USD", quantity=1.0)

    assert allowed is True


def test_an_unreadable_detector_does_not_halt_trading(risk_manager, monkeypatch):
    """Drift is a degradation signal, not a safety interlock.

    The safety interlocks (kill switch, halt, position and loss limits) are
    separate and enforced above this check. Making a missing MEASUREMENT halt
    trading would conflate "we lost a report" with "we lost control".
    """
    import ml.drift_detector as dd

    def explode():
        raise RuntimeError("drift subsystem unavailable")

    monkeypatch.setattr(dd, "get_drift_detector", explode)

    allowed, reason = risk_manager.validate_trade("XAU_USD", quantity=1.0)

    assert allowed is True, reason


def test_drift_is_read_after_the_safety_interlocks(risk_manager, monkeypatch):
    """Order matters: the kill switch must speak first.

    If drift were checked first, a halted system would report a drift refusal and
    an operator would go looking for a model problem instead of the halt.
    """
    _patch_detector(monkeypatch, _detector_with_status("drift_detected"))
    risk_manager._halt = True
    risk_manager._halt_reason = "operator"

    allowed, reason = risk_manager.validate_trade("XAU_USD", quantity=1.0)

    assert allowed is False
    assert reason.startswith("halted:"), reason


def test_the_refusal_names_every_drifted_model(risk_manager, monkeypatch):
    from unittest.mock import MagicMock

    detector = MagicMock()
    detector.get_all_drift.return_value = {
        "drift_reports": [
            {"model": "XAU_USD_xgb", "status": "drift_detected"},
            {"model": "XAU_USD_rf", "status": "drift_detected"},
            {"model": "XAU_USD_lstm", "status": "stable"},
        ],
        "total": 3,
    }
    detector.get_drift_report.side_effect = lambda m: {
        "model": m,
        "status": "drift_detected" if m != "XAU_USD_lstm" else "stable",
    }
    _patch_detector(monkeypatch, detector)

    allowed, reason = risk_manager.validate_trade("XAU_USD", quantity=1.0)

    assert allowed is False
    assert "XAU_USD_xgb" in reason and "XAU_USD_rf" in reason
    assert "lstm" not in reason, "a stable model was named in the refusal"
