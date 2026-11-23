# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""``RiskManager.validate_trade`` compared units with dollars.

``qty > equity * max_position_size_pct`` put a unit count against a dollar
limit: at 100,000 equity and a 5% limit the bound was 5,000, so 8 units of
XAU_USD (about 26,400 notional at 3,300) passed. The notional ``qty * price``
is now compared with the dollar limit, using a price the caller passes; with no
usable price the trade is refused.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.unit


def _rm():
    from risk.manager import RiskConfig, RiskManager

    rm = RiskManager(RiskConfig(max_position_size_pct=0.05))
    rm.update_equity(100_000.0)
    return rm


def test_eight_units_at_3300_exceed_a_5pct_limit():
    ok, reason = _rm().validate_trade("XAU_USD", size=8.0, side="BUY", price=3300.0)
    assert not ok
    assert reason.startswith("size_too_large")


def test_one_unit_at_3300_fits():
    ok, reason = _rm().validate_trade("XAU_USD", size=1.0, side="BUY", price=3300.0)
    assert ok, reason


@pytest.mark.parametrize("price", [None, 0.0, -1.0, math.nan, math.inf, "3300"])
def test_no_usable_price_refuses(price):
    ok, reason = _rm().validate_trade("XAU_USD", size=1.0, side="BUY", price=price)
    assert not ok
    assert "price" in reason


def test_no_price_argument_at_all_refuses():
    ok, reason = _rm().validate_trade("XAU_USD", size=1.0, side="BUY")
    assert not ok
    assert "price" in reason


@pytest.mark.parametrize("qty", [math.nan, math.inf])
def test_a_non_finite_quantity_refuses(qty):
    ok, _ = _rm().validate_trade("XAU_USD", size=qty, side="BUY", price=3300.0)
    assert not ok


def test_price_is_keyword_only():
    with pytest.raises(TypeError):
        _rm().validate_trade("XAU_USD", 1.0, "buy", 3300.0)  # type: ignore[misc]
