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


@pytest.fixture(autouse=True)
def _clear_kill_switch():
    import kill_switch as ks_module

    ks_module.kill_switch.reset_for_testing()
    yield
    ks_module.kill_switch.reset_for_testing()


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

    def test_a_non_numeric_balance_leaves_no_size_to_offer(self):
        # This asserted ``binding_check is None`` (an unlimited quantity) until the
        # gate stopped reading an unmeasured balance as "no limit applies".
        from risk.pre_trade_gate import PreTradeGate

        class _RM:
            current_balance = "unknown"
            initial_balance = None
            config = type("Cfg", (), {"max_position_size_pct": 0.05})()

        assert PreTradeGate(_RM()).max_quantity(_order(price=PRICE)) is None


# ---------------------------------------------------------------------------
# A kill switch the gate cannot read is a refusal, not a pass.
# ---------------------------------------------------------------------------


class _Switch:
    def __init__(self, answer=False, raises=None):
        self._answer = answer
        self._raises = raises
        self._reason = "test"

    def is_active(self):
        if self._raises is not None:
            raise self._raises
        return self._answer


def _blocked(rm, order):
    from risk.pre_trade_gate import PreTradeGate, TradeBlockedError

    with pytest.raises(TradeBlockedError) as caught:
        PreTradeGate(rm).check(order)
    return caught.value


@pytest.mark.unit
class TestAnUnreadableKillSwitchRefuses:
    def test_an_unimportable_kill_switch_module_refuses(self):
        import sys

        rm = _rm()
        with patch.dict(sys.modules, {"kill_switch": None}):
            err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "KILL_SWITCH_UNAVAILABLE"
        assert err.checks_failed == ["kill_switch"]

    def test_a_missing_switch_refuses(self):
        rm = _rm()
        with patch("kill_switch.get_kill_switch", return_value=None):
            err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "KILL_SWITCH_UNAVAILABLE"

    def test_a_raising_accessor_refuses(self):
        rm = _rm()
        with patch("kill_switch.get_kill_switch", side_effect=RuntimeError("redis down")):
            err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "KILL_SWITCH_UNAVAILABLE"

    def test_a_raising_is_active_refuses(self):
        rm = _rm()
        with patch("kill_switch.get_kill_switch", return_value=_Switch(raises=OSError("flag file"))):
            err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "KILL_SWITCH_UNREADABLE"

    @pytest.mark.parametrize("answer", [None, 0, 1, "no", "false", 0.0])
    def test_a_non_bool_answer_refuses(self, answer):
        rm = _rm()
        with patch("kill_switch.get_kill_switch", return_value=_Switch(answer=answer)):
            err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "KILL_SWITCH_UNREADABLE"

    def test_a_non_bool_answer_from_a_wired_switch_refuses(self):
        rm = _rm()
        rm._kill_switch = _Switch(answer=0)
        err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "KILL_SWITCH_UNREADABLE"

    def test_the_process_switch_is_read_even_when_one_is_wired(self):
        # A switch wired onto the risk manager that says "inactive" does not
        # hide the process-wide switch that an operator engaged.
        rm = _rm()
        rm._kill_switch = _Switch(answer=False)
        with patch("kill_switch.get_kill_switch", return_value=_Switch(answer=True)):
            err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "KILL_SWITCH_ACTIVE"

    def test_an_explicit_false_passes(self):
        from risk.pre_trade_gate import PreTradeGate

        rm = _rm()
        with patch("kill_switch.get_kill_switch", return_value=_Switch(answer=False)):
            result = PreTradeGate(rm).check(_order(price=PRICE))
        assert "kill_switch" in result.checks_passed


# ---------------------------------------------------------------------------
# A reference price is used only for the order's own instrument.
# ---------------------------------------------------------------------------


class _PricedRM:
    """Every limit the gate reads, measured and inside its bound."""

    def __init__(self, **kw):
        self.config = type(
            "Cfg",
            (),
            {
                "max_position_size_pct": 0.05,
                "daily_loss_limit_pct": 0.05,
                "max_drawdown_pct": 0.10,
                "max_open_positions": 5,
            },
        )()
        self.current_balance = 100_000.0
        self.daily_pnl = 0.0
        self.daily_starting_equity = 100_000.0
        self.current_drawdown = 0.0
        self.open_positions = []
        for key, value in kw.items():
            setattr(self, key, value)

    # Measured and clean: an unimplemented check now refuses (RISK-GATE-001).
    def position_state_unknown(self):
        return False, ""

    def check_cvar_pre_trade(self):
        return True, ""


@pytest.mark.unit
class TestTheReferencePriceIsForTheOrdersOwnSymbol:
    @pytest.mark.parametrize("symbol", ["EURUSD", "XAGUSD", "BTCUSD", "US500"])
    def test_a_gold_price_does_not_price_another_instrument(self, symbol):
        from risk.pre_trade_gate import GateOrder, PreTradeGate

        rm = _PricedRM(get_current_gold_price=lambda *a, **k: PRICE)
        order = GateOrder(symbol=symbol, side="BUY", quantity=0.1)
        assert PreTradeGate(rm).max_quantity(order) is None
        err = _blocked(rm, order)
        assert err.reason_code == "POSITION_SIZE"
        assert "cannot price" in err.detail

    def test_the_real_risk_managers_gold_price_does_not_price_eurusd(self):
        from risk.pre_trade_gate import GateOrder, PreTradeGate

        rm = _rm()
        with patch.object(rm, "get_current_gold_price", return_value=PRICE):
            order = GateOrder(symbol="EUR_USD", side="BUY", quantity=1000.0)
            assert PreTradeGate(rm).max_quantity(order) is None
            err = _blocked(rm, order)
        assert err.reason_code == "POSITION_SIZE"

    @pytest.mark.parametrize("symbol", ["XAUUSD", "XAU_USD", "XAU/USD", "xauusd", "XAU-USD"])
    def test_a_gold_order_prices_from_the_gold_accessor_under_any_spelling(self, symbol):
        from risk.pre_trade_gate import GateOrder, PreTradeGate

        rm = _PricedRM(get_current_gold_price=lambda *a, **k: PRICE)
        limit = PreTradeGate(rm).max_quantity(GateOrder(symbol=symbol, side="BUY", quantity=0.1))
        assert limit is not None
        assert limit.price == PRICE

    @pytest.mark.parametrize("key", ["XAUUSD", "XAU_USD", "XAU/USD"])
    def test_a_gold_order_prices_from_the_marks_under_any_spelling(self, key):
        from risk.pre_trade_gate import PreTradeGate

        rm = _PricedRM(prices={key: PRICE})
        limit = PreTradeGate(rm).max_quantity(_order())
        assert limit is not None
        assert limit.price == PRICE

    def test_a_mark_for_another_symbol_is_not_used(self):
        from risk.pre_trade_gate import GateOrder, PreTradeGate

        rm = _PricedRM(prices={"XAU_USD": PRICE})
        assert PreTradeGate(rm).max_quantity(GateOrder(symbol="EURUSD", side="BUY", quantity=1.0)) is None

    def test_a_price_accessor_that_ignores_the_symbol_is_not_used(self):
        # `get_price()` with no argument answers for some instrument, not for
        # this order's; the old fallback called it anyway.
        from risk.pre_trade_gate import GateOrder, PreTradeGate

        rm = _PricedRM(get_price=lambda: PRICE)
        assert PreTradeGate(rm).max_quantity(GateOrder(symbol="EURUSD", side="BUY", quantity=1.0)) is None

    def test_a_boolean_mark_is_not_a_price(self):
        from risk.pre_trade_gate import PreTradeGate

        assert PreTradeGate(_PricedRM(prices={"XAU_USD": True})).max_quantity(_order()) is None

    def test_the_gate_normalises_symbols_as_the_quote_layer_does(self):
        from data_layer.quotes import canonical_symbol
        from risk.pre_trade_gate import _canonical_symbol

        for spelling in ("XAU_USD", "xau/usd", "XAU-USD", "EUR_USD", "btc-usd", "US500"):
            assert _canonical_symbol(spelling) == canonical_symbol(spelling)


# ---------------------------------------------------------------------------
# An unmeasured balance, loss or drawdown is not an unlimited one.
# ---------------------------------------------------------------------------

BAD_NUMBERS = [None, "unknown", 0.0, -5.0, float("nan"), float("inf"), True]


@pytest.mark.unit
class TestUnmeasuredAccountStateRefuses:
    @pytest.mark.parametrize("balance", BAD_NUMBERS)
    def test_an_unmeasured_balance_has_no_size_to_offer(self, balance):
        from risk.pre_trade_gate import PreTradeGate

        rm = _PricedRM(current_balance=balance)
        assert PreTradeGate(rm).max_quantity(_order(price=PRICE)) is None

    @pytest.mark.parametrize("balance", BAD_NUMBERS)
    def test_an_unmeasured_balance_refuses_the_order(self, balance):
        rm = _PricedRM(current_balance=balance)
        err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "BALANCE_UNMEASURED"

    def test_a_zero_balance_does_not_fall_back_to_the_initial_balance(self):
        rm = _PricedRM(current_balance=0.0, initial_balance=1_000_000.0)
        err = _blocked(rm, _order(price=PRICE))
        assert err.reason_code == "BALANCE_UNMEASURED"

    def test_the_initial_balance_is_used_only_when_no_current_balance_exists(self):
        from risk.pre_trade_gate import PreTradeGate

        rm = _PricedRM(initial_balance=100_000.0)
        del rm.current_balance
        assert PreTradeGate(rm).check(_order(price=PRICE)) is not None

    def test_an_unmeasured_equity_refuses_the_risk_cap_on_its_own(self):
        from risk.pre_trade_gate import PreTradeGate, TradeBlockedError

        rm = _PricedRM(current_equity=float("nan"))
        with pytest.raises(TradeBlockedError) as caught:
            PreTradeGate(rm)._check_risk_per_trade(_order(price=PRICE))
        assert caught.value.reason_code == "BALANCE_UNMEASURED"
        assert caught.value.checks_failed == ["risk_per_trade_cap"]

    def test_a_zero_balance_does_not_size_currency_exposure_on_the_initial_balance(self):
        from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

        rm = _PricedRM(current_balance=0.0, initial_balance=1_000_000.0)
        order = GateOrder(symbol="EURUSD", side="BUY", quantity=1000.0, price=1.1)
        with pytest.raises(TradeBlockedError) as caught:
            PreTradeGate(rm)._check_currency_exposure(order)
        assert caught.value.reason_code == "EQUITY_UNMEASURED"

    @pytest.mark.parametrize("pnl", [float("nan"), "x", None])
    def test_an_unmeasured_daily_pnl_refuses(self, pnl):
        err = _blocked(_PricedRM(daily_pnl=pnl), _order(price=PRICE))
        assert err.reason_code == "DAILY_LOSS_UNMEASURED"

    @pytest.mark.parametrize("start", BAD_NUMBERS)
    def test_an_unmeasured_day_open_equity_refuses(self, start):
        err = _blocked(_PricedRM(daily_starting_equity=start), _order(price=PRICE))
        assert err.reason_code == "DAILY_LOSS_UNMEASURED"

    @pytest.mark.parametrize("dd", [float("nan"), "x", None, True])
    def test_an_unmeasured_drawdown_refuses(self, dd):
        err = _blocked(_PricedRM(current_drawdown=dd), _order(price=PRICE))
        assert err.reason_code == "DRAWDOWN_UNMEASURED"

    def test_a_measured_state_passes(self):
        from risk.pre_trade_gate import PreTradeGate

        assert PreTradeGate(_PricedRM()).check(_order(price=PRICE)) is not None


@pytest.mark.unit
class TestNonFiniteOrderFields:
    @pytest.mark.parametrize("field", ["quantity", "price", "stop_loss", "take_profit"])
    @pytest.mark.parametrize("value", [float("nan"), float("inf")])
    def test_a_non_finite_order_field_is_rejected(self, field, value):
        from risk.pre_trade_gate import GateOrder

        kw = {"symbol": "XAU_USD", "side": "BUY", "quantity": 0.1, "price": PRICE}
        kw[field] = value
        with pytest.raises(ValueError, match=field):
            GateOrder(**kw)
