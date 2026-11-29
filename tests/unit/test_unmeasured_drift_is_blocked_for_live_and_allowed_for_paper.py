# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""OD-04 — an unmeasured drift state is not the same answer as a verified one.

The drift gate distinguished "detected" from everything else, and everything
else meant allow. That was defensible while there was no live path: the only
cost of trading an unmeasured model was paper P&L. It stops being defensible the
moment an order can reach a real-money venue, because "we have not checked" and
"we checked, it is fine" then produce the same decision at the point of order.

Owner decision 2026-11-14: paper may continue with an explicit warning, live is
refused until the model has a valid reference and a measurable status.

These tests pin BOTH halves. A policy that only ever refuses is as useless as one
that only ever allows — the first gets switched off, and the second is what this
replaces — so the paper cases are tested as hard as the live ones.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def manager():
    from risk.manager import RiskManager

    m = RiskManager()
    m._config.max_open_positions = 5
    m._state.account_equity = 100_000.0
    m._state.open_positions = 0
    return m


@pytest.fixture(autouse=True)
def _paper_by_default(monkeypatch):
    """A clean paper configuration, so a live test must say so explicitly."""
    for var in (
        "FEATURE_LIVE_TRADING",
        "OANDA_ENVIRONMENT",
        "OANDA_PRACTICE",
        "TRADING_MODE",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("BROKER_TYPE", "paper")


def _live(monkeypatch):
    monkeypatch.setenv("FEATURE_LIVE_TRADING", "true")


def _detector(monkeypatch, status: str, model: str = "XAU_USD_xgb"):
    detector = MagicMock()
    detector.get_all_drift.return_value = {
        "drift_reports": [{"model": model, "status": status}],
        "total": 1,
    }
    detector.get_drift_report.return_value = {"model": model, "status": status}
    import risk.manager as rm

    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": lambda: detector})
    return detector


# --------------------------------------------------------------------------
# Paper: an unmeasured model is exactly what paper trading is for.
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status",
    ["warming_up", "reference_insufficient", "not_monitored", "unmeasured", "", "some_new_state"],
)
def test_paper_trading_continues_on_an_unmeasured_state(manager, monkeypatch, status):
    _detector(monkeypatch, status)
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is True, f"paper was blocked on {status!r}: {reason}"


def test_paper_trading_continues_when_no_source_is_registered(manager, monkeypatch):
    import risk.manager as rm

    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {})
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is True, reason


def test_paper_trading_continues_when_the_detector_raises(manager, monkeypatch):
    import risk.manager as rm

    def _boom():
        raise RuntimeError("detector unavailable")

    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": _boom})
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is True, reason


def test_paper_trading_continues_when_no_report_covers_the_symbol(manager, monkeypatch):
    detector = MagicMock()
    detector.get_all_drift.return_value = {"drift_reports": []}
    import risk.manager as rm

    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": lambda: detector})
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is True, reason


# --------------------------------------------------------------------------
# Live: every one of those states must refuse.
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status",
    ["warming_up", "reference_insufficient", "not_monitored", "unmeasured", "", "some_new_state"],
)
def test_live_refuses_on_an_unmeasured_state(manager, monkeypatch, status):
    _live(monkeypatch)
    _detector(monkeypatch, status)
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False, f"live traded on {status!r}"
    assert reason.startswith("model_drift_unmeasured:"), reason


def test_live_refuses_when_no_source_is_registered(manager, monkeypatch):
    import risk.manager as rm

    _live(monkeypatch)
    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {})
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False
    assert reason.startswith("model_drift_unmeasured:"), reason


def test_live_refuses_when_the_detector_raises(manager, monkeypatch):
    import risk.manager as rm

    _live(monkeypatch)

    def _boom():
        raise RuntimeError("detector unavailable")

    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": _boom})
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False
    assert "model_drift_unmeasured:" in reason


def test_live_refuses_when_the_detector_is_none(manager, monkeypatch):
    import risk.manager as rm

    _live(monkeypatch)
    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": lambda: None})
    allowed, _reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False


def test_live_refuses_when_the_report_cannot_be_read(manager, monkeypatch):
    detector = MagicMock()
    detector.get_all_drift.side_effect = RuntimeError("corrupt state")
    import risk.manager as rm

    _live(monkeypatch)
    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": lambda: detector})
    allowed, _reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False


# --------------------------------------------------------------------------
# Detected drift blocks both, and wins over a concurrent unmeasured state.
# --------------------------------------------------------------------------


def test_detected_drift_blocks_paper_too(manager, monkeypatch):
    _detector(monkeypatch, "drift_detected")
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False
    assert reason.startswith("model_drift:"), reason


def test_detected_drift_blocks_live(manager, monkeypatch):
    _live(monkeypatch)
    _detector(monkeypatch, "drift_detected")
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False
    assert reason.startswith("model_drift:"), reason


def test_a_detected_model_is_reported_ahead_of_an_unmeasured_one(manager, monkeypatch):
    """Both are present; the report must name the fact, not the absence."""
    detector = MagicMock()
    detector.get_all_drift.return_value = {
        "drift_reports": [
            {"model": "XAU_USD_good", "status": "stable"},
            {"model": "XAU_USD_broken", "status": "drift_detected"},
            {"model": "XAU_USD_warming", "status": "warming_up"},
        ],
        "total": 3,
    }
    statuses = {
        "XAU_USD_good": "stable",
        "XAU_USD_broken": "drift_detected",
        "XAU_USD_warming": "warming_up",
    }
    detector.get_drift_report.side_effect = lambda n: {"model": n, "status": statuses[n]}
    import risk.manager as rm

    _live(monkeypatch)
    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": lambda: detector})
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False
    assert reason.startswith("model_drift:"), f"reported the absence, not the fact: {reason}"
    assert "XAU_USD_broken" in reason


def test_a_stable_model_still_trades_live(manager, monkeypatch):
    """The policy must not refuse a model that is measured and healthy."""
    _live(monkeypatch)
    _detector(monkeypatch, "stable")
    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is True, reason


# --------------------------------------------------------------------------
# Live detection fails closed.
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "env",
    [
        {"FEATURE_LIVE_TRADING": "true"},
        {"BROKER_TYPE": "oanda"},
        {"OANDA_ENVIRONMENT": "live"},
        {"OANDA_PRACTICE": "false"},
        {"TRADING_MODE": "live"},
    ],
)
def test_each_live_marker_is_enough_on_its_own(manager, monkeypatch, env):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    _detector(monkeypatch, "warming_up")
    allowed, _reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False, f"{env} did not mark the process as live-routing"


def test_an_unreadable_environment_is_treated_as_live(manager, monkeypatch):
    """Fails closed: if the destination cannot be established, assume live."""
    monkeypatch.setattr(
        "risk.manager.RiskManager._is_live_routing",
        staticmethod(lambda: (_ for _ in ()).throw(RuntimeError("boom"))),
    )

    _detector(monkeypatch, "warming_up")
    allowed, _reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False


# ── where an order would go, read from the environment ──────────────────────

_ROUTING_ENV = ("FEATURE_LIVE_TRADING", "BROKER_TYPE", "OANDA_ENVIRONMENT", "OANDA_PRACTICE", "TRADING_MODE")


@pytest.mark.parametrize(
    ("env", "live"),
    [
        ({}, False),
        ({"BROKER_TYPE": "paper", "OANDA_PRACTICE": "true", "TRADING_MODE": "paper"}, False),
        ({"TRADING_MODE": "live"}, True),
        ({"TRADING_MODE": " LIVE "}, True),
        ({"FEATURE_LIVE_TRADING": "true"}, True),
        ({"BROKER_TYPE": "oanda"}, True),
        ({"OANDA_ENVIRONMENT": "live"}, True),
        ({"OANDA_PRACTICE": "false"}, True),
    ],
)
def test_live_routing_is_read_from_every_signal_that_names_a_real_venue(monkeypatch, env, live):
    from risk.manager import RiskManager

    for name in _ROUTING_ENV:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert RiskManager._is_live_routing() is live


def test_live_routing_fails_closed_when_the_environment_cannot_be_read(monkeypatch):
    import os

    from risk.manager import RiskManager

    def _broken(*_a, **_k):
        raise OSError("environment unreadable")

    monkeypatch.setattr(os, "getenv", _broken)
    assert RiskManager._is_live_routing() is True


def test_a_drifted_model_for_another_instrument_does_not_speak_for_this_one(manager, monkeypatch):
    """Only a tracker that serves the symbol counts; a nameless row counts for nothing.

    Live, the only reports are a nameless row and a DRIFTED EURUSD model that the
    registry says does not serve XAUUSD. Neither describes gold, so gold is
    unmeasured and live refuses it as unmeasured, not as drifted.
    """
    import risk.manager as rm

    _live(monkeypatch)
    detector = MagicMock()
    detector.get_all_drift.return_value = {
        "drift_reports": [
            {"model": "", "status": "drift_detected"},
            {"model": "EUR_USD_xgb", "status": "drift_detected"},
        ]
    }
    detector.get_drift_report.return_value = {"status": "drift_detected"}
    monkeypatch.setattr(rm, "_DRIFT_HOOKS", {"detector": lambda: detector})
    monkeypatch.setattr(rm.RiskManager, "_model_serves_symbol", lambda self, name, symbol: False)

    allowed, reason = manager.validate_trade("XAUUSD", 1.0, "buy")
    assert allowed is False
    assert "model_drift_unmeasured:XAUUSD" in reason, reason
    detector.get_drift_report.assert_not_called()
