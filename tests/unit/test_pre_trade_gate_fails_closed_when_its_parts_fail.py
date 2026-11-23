# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The pre-trade gate blocks when a part of it breaks, including its error reporting.

Design invariant 1 of ``risk/pre_trade_gate.py``: any exception inside the gate
BLOCKS the trade. These pin the paths where the failure is in the machinery
around a check rather than in the order: a check that raises while Sentry itself
fails, a CVaR metric that cannot be computed, and a mark published as a quote
dict rather than a number.
"""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

os.environ.setdefault("APP_ENV", "test")

PRICE = 3300.0


def _rm():
    import kill_switch as ks_module
    from risk.manager import RiskManager

    ks_module.kill_switch.reset_for_testing()
    return RiskManager(initial_balance=1_000_000.0)


def _order(**kw):
    from risk.pre_trade_gate import GateOrder

    return GateOrder(symbol="XAU_USD", side="BUY", quantity=kw.pop("quantity", 0.1), **kw)


@pytest.mark.unit
class TestABrokenCheckBlocksEvenWhenReportingFails:
    def test_a_raising_check_blocks_when_sentry_also_fails(self):
        from risk.pre_trade_gate import PreTradeGate, RiskManagerError

        rm = _rm()
        with (
            patch.object(rm, "validate_trade", side_effect=RuntimeError("risk store down")),
            patch("risk.pre_trade_gate._SENTRY", True),
            patch("sentry_sdk.capture_exception", side_effect=OSError("sentry unreachable")),
            pytest.raises(RiskManagerError, match="validate_trade"),
        ):
            PreTradeGate(rm).check(_order(price=PRICE))

    def test_a_raising_metric_check_blocks_when_sentry_also_fails(self):
        from risk.pre_trade_gate import PreTradeGate, RiskManagerError

        rm = _rm()
        with (
            patch.object(rm, "check_cvar_pre_trade", side_effect=RuntimeError("returns unreadable"), create=True),
            patch("risk.pre_trade_gate._SENTRY", True),
            patch("sentry_sdk.capture_exception", side_effect=OSError("sentry unreachable")),
            pytest.raises(RiskManagerError, match="cvar_pre_trade"),
        ):
            PreTradeGate(rm).check(_order(price=PRICE))


@pytest.mark.unit
class TestMetricsAndMarks:
    def test_an_uncomputable_cvar_value_is_reported_as_none_not_a_number(self):
        from risk.pre_trade_gate import PreTradeGate

        rm = _rm()
        rm._returns_history = [0.001] * 12
        with (
            patch.object(rm, "check_cvar_pre_trade", return_value=(True, "ok"), create=True),
            patch.object(rm, "_compute_cvar", side_effect=ValueError("degenerate"), create=True),
        ):
            result = PreTradeGate(rm).check(_order(price=PRICE))
        assert result.cvar is None

    def test_a_quote_dict_mark_prices_a_market_order(self):
        from risk.pre_trade_gate import PreTradeGate

        rm = _rm()
        rm.prices = {"XAU_USD": {"mid": PRICE}}
        limit = PreTradeGate(rm).max_quantity(_order())
        assert limit is not None
        assert limit.price == PRICE

    def test_a_non_numeric_balance_disables_only_the_size_cap(self):
        from risk.pre_trade_gate import PreTradeGate

        class _RM:
            current_balance = "unknown"
            initial_balance = None
            config = type("Cfg", (), {"max_position_size_pct": 0.05})()

        limit = PreTradeGate(_RM()).max_quantity(_order(price=PRICE))
        assert limit.binding_check is None
