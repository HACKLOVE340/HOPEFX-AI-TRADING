"""The execution boundary refuses malformed or contradictory AI scores."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core import signal_engine as se


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "grade,score",
    [
        ("STRONG", 0.1),
        ("WEAK", 0.9),
        ("UNKNOWN", float("nan")),
        ("STRONG", float("inf")),
        ("STRONG", None),
        ("GOOD", "invalid"),
        ("GOOD", -1),
        ("STRONG", 2),
    ],
)
async def test_invalid_score_never_reaches_risk_or_execution(monkeypatch, grade, score):
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setenv("AUTOTRADE_MIN_SIGNAL_SCORE", "0.60")
    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    risk = AsyncMock(return_value=1)
    execute = AsyncMock()
    monkeypatch.setattr(se, "_assess_risk_and_size", risk)
    monkeypatch.setattr(se, "_place_order_and_notify", execute)
    state = SimpleNamespace(broker=object(), risk_manager=object())
    result = await se._execute_if_approved(
        state,
        "XAUUSD",
        {
            "direction": "BUY",
            "signal_grade": grade,
            "signal_strength_score": score,
            "prediction_measured": True,
        },
    )
    assert result in {"refused:invalid_score", "refused:signal_grade_gate"}
    risk.assert_not_awaited()
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_valid_score_reaches_execution(monkeypatch):
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setenv("AUTOTRADE_MIN_SIGNAL_SCORE", "0.60")
    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    execute = AsyncMock()
    monkeypatch.setattr(se, "_assess_risk_and_size", AsyncMock(return_value=1))
    monkeypatch.setattr(se, "_place_order_and_notify", execute)
    await se._execute_if_approved(
        SimpleNamespace(broker=object(), risk_manager=object()),
        "XAUUSD",
        {
            "direction": "BUY",
            "signal_grade": "GOOD",
            "signal_strength_score": 0.8,
            # Auto-trade requires a measured, quality-gated model result.
            "prediction_measured": True,
        },
    )
    execute.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("threshold", ["nan", "inf", "invalid", "-1", "2"])
async def test_invalid_threshold_blocks_execution(monkeypatch, threshold):
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setenv("AUTOTRADE_MIN_SIGNAL_SCORE", threshold)
    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    risk = AsyncMock(return_value=1)
    execute = AsyncMock()
    monkeypatch.setattr(se, "_assess_risk_and_size", risk)
    monkeypatch.setattr(se, "_place_order_and_notify", execute)
    result = await se._execute_if_approved(
        SimpleNamespace(broker=object(), risk_manager=object()),
        "XAUUSD",
        {
            "direction": "BUY",
            "signal_grade": "STRONG",
            "signal_strength_score": 0.9,
            "prediction_measured": True,
        },
    )
    assert result in {"refused:invalid_score", "refused:signal_grade_gate"}
    risk.assert_not_awaited()
    execute.assert_not_awaited()
