"""The execution boundary refuses malformed or contradictory AI scores."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core import signal_engine as se


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "grade,score,refusal",
    [
        ("STRONG", 0.1, "refused:signal_grade_gate"),
        ("WEAK", 0.9, "refused:signal_grade_gate"),
        ("UNKNOWN", float("nan"), "refused:signal_grade_gate"),
        ("STRONG", float("inf"), "refused:signal_grade_gate"),
        ("STRONG", None, "refused:invalid_score"),
        ("GOOD", "invalid", "refused:invalid_score"),
        ("GOOD", -1, "refused:signal_grade_gate"),
        ("STRONG", 2, "refused:signal_grade_gate"),
    ],
)
async def test_invalid_score_never_reaches_risk_or_execution(monkeypatch, grade, score, refusal):
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setenv("AUTOTRADE_MIN_SIGNAL_SCORE", "0.60")
    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    risk = AsyncMock(return_value=1)
    execute = AsyncMock()
    monkeypatch.setattr(se, "_assess_risk_and_size", risk)
    monkeypatch.setattr(se, "_place_order_and_notify", execute)
    state = SimpleNamespace(broker=object(), risk_manager=object())
    outcome = await se._execute_if_approved(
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
    # Refused at the score boundary, with the reason the engine reports.
    assert outcome == refusal


@pytest.mark.asyncio
async def test_valid_score_reaches_execution(monkeypatch):
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setenv("AUTOTRADE_MIN_SIGNAL_SCORE", "0.60")
    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    execute = AsyncMock()
    monkeypatch.setattr(se, "_assess_risk_and_size", AsyncMock(return_value=1))
    monkeypatch.setattr(se, "_place_order_and_notify", execute)
    state = SimpleNamespace(broker=object(), risk_manager=object())
    payload = {
        "direction": "buy",
        "signal_grade": "GOOD",
        "signal_strength_score": 0.8,
        # Auto-trade requires a measured, quality-gated model result.
        "prediction_measured": True,
    }
    outcome = await se._execute_if_approved(state, "XAUUSD", payload)
    execute.assert_awaited_once()
    assert outcome == "executed"
    # The order goes out in the risk manager's size, with the side normalised.
    broker, app_state, symbol, direction, quantity, sent_payload = execute.await_args.args
    assert (broker, app_state, symbol, direction, quantity) == (state.broker, state, "XAUUSD", "BUY", 1)
    assert sent_payload is payload


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "threshold,refusal",
    [
        ("nan", "refused:signal_grade_gate"),
        ("inf", "refused:signal_grade_gate"),
        ("invalid", "refused:invalid_score"),
        ("-1", "refused:signal_grade_gate"),
        ("2", "refused:signal_grade_gate"),
    ],
)
async def test_invalid_threshold_blocks_execution(monkeypatch, threshold, refusal):
    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setenv("AUTOTRADE_MIN_SIGNAL_SCORE", threshold)
    monkeypatch.setattr(se, "_AUTO_TRADE", True)
    monkeypatch.setattr(se, "_check_live_trading_gate", lambda: True)
    risk = AsyncMock(return_value=1)
    execute = AsyncMock()
    monkeypatch.setattr(se, "_assess_risk_and_size", risk)
    monkeypatch.setattr(se, "_place_order_and_notify", execute)
    outcome = await se._execute_if_approved(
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
    # A STRONG 0.9 signal is refused only because the threshold is unusable.
    assert outcome == refusal
