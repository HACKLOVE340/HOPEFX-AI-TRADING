# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One stop distance for sizing and for the stop that is attached (owner decision).

The master control loop attaches ``RiskManager.calculate_stop_loss`` (the
configured ``RiskConfig.default_stop_loss_pct``, 2% by default). ``size_order``
used to report a stop from its own ATR proxy, ``max(spread * 10, mid * 0.005)``,
about 0.5% at 3,300, so the size was computed against one stop and the order
carried another. Both now read the same configured value; a stop supplied by
the caller still takes precedence in ``size_order``, as it already did for the
risk-at-stop cap and in ``calculate_position_size``.
"""

from __future__ import annotations

import pytest

ENTRY = 3300.0


def _rm(**cfg):
    from risk.manager import RiskConfig, RiskManager

    rm = RiskManager(RiskConfig(**cfg)) if cfg else RiskManager()
    rm.update_equity(100_000.0)
    return rm


def _size(rm, direction, **extra):
    return rm.calculate_position_size(
        symbol="XAU_USD",
        entry_price=ENTRY,
        account_equity=100_000.0,
        direction=direction,
        probability=0.6,
        confidence=0.7,
        data_quality=1.0,
        **extra,
    )


@pytest.mark.parametrize(("direction", "side"), [("long", "BUY"), ("short", "SELL")])
def test_size_order_and_the_master_loop_place_the_same_stop(direction, side):
    from core.mcc.master_control import _protective_stop

    rm = _rm()
    sized = _size(rm, direction)
    assert sized.quantity > 0
    loop_stop, problem = _protective_stop(rm, side, ENTRY)
    assert problem == ""
    assert sized.stop_loss_usd == pytest.approx(loop_stop)
    assert sized.stop_loss_usd == pytest.approx(rm.calculate_stop_loss(ENTRY, side))
    # The default is still 2%.
    assert abs(ENTRY - sized.stop_loss_usd) == pytest.approx(ENTRY * 0.02)
    assert sized.risk_usd == pytest.approx(sized.quantity * ENTRY * 0.02, rel=1e-3)


def test_changing_the_setting_moves_both():
    from core.mcc.master_control import _protective_stop

    rm = _rm(default_stop_loss_pct=1.0)
    sized = _size(rm, "long")
    loop_stop, _ = _protective_stop(rm, "BUY", ENTRY)
    assert loop_stop == pytest.approx(ENTRY * 0.99)
    assert sized.stop_loss_usd == pytest.approx(loop_stop)


@pytest.mark.parametrize("pct", [0.0, -1.0, float("nan"), 100.0])
def test_an_unusable_setting_refuses_instead_of_inventing_a_stop(pct):
    sized = _size(_rm(default_stop_loss_pct=pct), "long")
    assert sized.quantity == 0.0


def test_an_upper_case_buy_is_a_long_with_a_stop_below_entry():
    """_compute_stop_take read anything but exact "long" as a short."""
    rm = _rm()
    sized = _size(rm, "BUY")
    assert sized.quantity > 0
    assert sized.stop_loss_usd == pytest.approx(ENTRY * 0.98)
    assert sized.take_profit_usd > ENTRY


def test_the_default_target_keeps_the_default_payoff():
    from risk.manager import _DEFAULT_REWARD_RISK

    sized = _size(_rm(), "short")
    assert abs(sized.take_profit_usd - ENTRY) / abs(sized.stop_loss_usd - ENTRY) == pytest.approx(_DEFAULT_REWARD_RISK)


def test_a_caller_supplied_stop_still_takes_precedence():
    sized = _size(_rm(), "long", stop_loss_price=3250.0, take_profit_price=3400.0)
    assert sized.stop_loss_usd == pytest.approx(3250.0)


def test_the_risk_per_trade_cap_constant_is_unchanged():
    from risk import pre_trade_gate

    assert pytest.approx(0.01) == pre_trade_gate._MAX_RISK_PCT_PER_TRADE
