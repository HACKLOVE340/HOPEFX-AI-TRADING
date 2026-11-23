# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The master control loop sizes DOWN to the gate's cap; the cap does not move.

Owner decision: "Size down to the cap; the cap does not move."

``core/mcc/master_control._execute_signal`` sizes an order from a confidence
number (``confidence * 10`` units). F279 put the pre-trade gate in front of the
broker call, and from then every such order was refused: 8 units of XAU_USD at
3,300 is 26,400 notional, and the gate's size checks allow far less. These tests
pin the decided behaviour:

* an oversized order is reduced to exactly the largest quantity the gate's own
  limits allow, rounded DOWN to the sizing step, and the reduction is recorded;
* the reduced order is still checked by the gate;
* below the minimum quantity the order is refused, not rounded up;
* nothing about the cap itself changes.

Expected sizes are computed here from the risk manager's configuration and the
gate module's constant, not from the code under test.
"""

from __future__ import annotations

import logging
import math
import os
from decimal import ROUND_DOWN, Decimal
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("APP_ENV", "test")

PRICE = 3300.0


def _limits(rm, price: float) -> dict[str, float]:
    """The gate's two size limits for a loop order, by arithmetic.

    Every master-loop order now carries a protective stop (owner decision) placed
    ``default_stop_loss_pct`` percent from the entry, so the risk per unit is the
    stop distance, not the full price:

    position_size: quantity * price <= balance * max_position_size_pct
    risk_per_trade_cap: quantity * |entry - stop| <= equity * MAX_RISK_PCT_PER_TRADE
    """
    from risk import pre_trade_gate

    balance = float(rm.current_balance)
    stop_distance = price * rm.config.default_stop_loss_pct / 100.0
    return {
        "position_size": balance * rm.config.max_position_size_pct / price,
        "risk_per_trade_cap": balance * pre_trade_gate._MAX_RISK_PCT_PER_TRADE / stop_distance,
    }


def _expected_cap_quantity(rm, price: float) -> float:
    """Largest size the gate's two size checks allow, rounded down to the loop's step."""
    raw = min(_limits(rm, price).values())
    return float(Decimal(str(raw)).quantize(Decimal("0.01"), rounding=ROUND_DOWN))


def _expected_binding(rm, price: float) -> str:
    limits = _limits(rm, price)
    return min(limits, key=limits.__getitem__)


def _mcc(price: float | None = PRICE):
    from core.mcc.master_control import MasterControlCore, MCCConfig

    mcc = MasterControlCore(MCCConfig(max_strategies_active=5))
    if price is not None:
        mcc.current_prices["XAU_USD"] = Decimal(str(price))
    return mcc


def _fresh_rm(balance: float):
    import kill_switch as ks_module
    from risk.manager import RiskManager

    ks_module.kill_switch.reset_for_testing()
    return RiskManager(initial_balance=balance)


def _run(mcc, rm, composite, broker_mgr):
    with (
        patch("core.startup_factories.get_broker_manager", return_value=broker_mgr),
        patch("risk.manager.get_risk_manager", return_value=rm),
    ):
        return mcc._execute_signal(composite)


@pytest.fixture
def broker_mgr():
    mgr = MagicMock()
    # The loop refuses a broker path that cannot carry its stop loss; this fake
    # manager states that it can, explicitly (a MagicMock's default is not True).
    mgr.carries_protective_stop = MagicMock(return_value=True)
    mgr.place_order = MagicMock(return_value=MagicMock(order_id="ord-1"))
    return mgr


@pytest.mark.unit
class TestTheMasterLoopSizesDownToTheCap:
    def test_an_oversized_signal_is_sent_at_exactly_the_capped_size(self, broker_mgr, caplog):
        rm = _fresh_rm(100_000.0)
        expected = _expected_cap_quantity(rm, PRICE)
        requested = 8.0  # confidence 0.80 -> 8 units -> 26,400 notional
        assert requested > expected >= 1.0, "the fixture must exercise a reduction above the minimum"

        with caplog.at_level(logging.WARNING):
            record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, broker_mgr)

        broker_mgr.place_order.assert_called_once()
        sent = broker_mgr.place_order.call_args.kwargs["quantity"]
        assert sent == pytest.approx(expected, abs=1e-12)
        assert sent * PRICE <= float(rm.current_balance) * rm.config.max_position_size_pct

        assert record is not None, "the decision must be returned, not only logged"
        assert record["size_reduced"] is True
        assert record["requested_quantity"] == pytest.approx(requested)
        assert record["quantity"] == pytest.approx(expected)
        assert record["outcome"] == "submitted"
        assert record["binding_check"] == _expected_binding(rm, PRICE)
        assert any("reduced" in r.message.lower() and r.levelno >= logging.WARNING for r in caplog.records), (
            "a reduction must be visible at WARNING"
        )

    def test_the_reduced_order_is_still_checked_by_the_gate(self, broker_mgr):
        from risk.pre_trade_gate import PreTradeGate

        rm = _fresh_rm(100_000.0)
        seen: list[float] = []
        real_check = PreTradeGate.check

        def _spy(self, order):
            seen.append(order.quantity)
            return real_check(self, order)

        with patch.object(PreTradeGate, "check", _spy):
            _run(_mcc(), rm, {"action": "SELL", "confidence": 0.75, "strength": 0.7}, broker_mgr)

        assert seen == [pytest.approx(_expected_cap_quantity(rm, PRICE))], (
            "the gate must be consulted on the reduced order, exactly once"
        )
        assert broker_mgr.place_order.call_args.kwargs["quantity"] == seen[0]

    def test_a_reduction_the_gate_still_refuses_sends_nothing(self, broker_mgr):
        from risk.pre_trade_gate import PreTradeGate, TradeBlockedError

        rm = _fresh_rm(100_000.0)

        def _refuse(self, order):
            raise TradeBlockedError(reason_code="VALIDATE_TRADE", detail="refused", checks_failed=["validate_trade"])

        with patch.object(PreTradeGate, "check", _refuse):
            record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.9, "strength": 0.7}, broker_mgr)

        broker_mgr.place_order.assert_not_called()
        assert record["outcome"] == "blocked"
        assert record["size_reduced"] is True

    def test_below_the_minimum_the_order_is_refused_not_rounded_up(self, broker_mgr):
        # 20,000: even with the stop, the 5% position cap allows ~0.30 units, below 1 unit.
        rm = _fresh_rm(20_000.0)
        assert _expected_cap_quantity(rm, PRICE) < 1.0

        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, broker_mgr)

        broker_mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_below_minimum"
        assert record["quantity"] == 0.0

    def test_an_unpriceable_order_is_refused_and_not_guessed(self, broker_mgr):
        rm = _fresh_rm(1_000_000.0)
        record = _run(_mcc(price=None), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, broker_mgr)
        broker_mgr.place_order.assert_not_called()
        # No mark means no stop can be placed either; the loop refuses before the
        # gate (which would also refuse it as unpriceable).
        assert record["outcome"] == "refused_no_valid_stop"

    def test_an_order_within_the_cap_is_not_reduced(self, broker_mgr):
        rm = _fresh_rm(100_000_000.0)  # cap far above 8 units
        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, broker_mgr)
        assert broker_mgr.place_order.call_args.kwargs["quantity"] == pytest.approx(8.0)
        assert record["size_reduced"] is False


@pytest.mark.unit
class TestTheCapDoesNotMove:
    def test_sizing_down_leaves_the_cap_configuration_unchanged(self, broker_mgr):
        from risk import pre_trade_gate
        from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

        rm = _fresh_rm(1_000_000.0)
        before = (
            rm.config.max_position_size_pct,
            pre_trade_gate._MAX_RISK_PCT_PER_TRADE,
            float(rm.current_balance),
        )
        expected = _expected_cap_quantity(rm, PRICE)

        _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, broker_mgr)

        after = (
            rm.config.max_position_size_pct,
            pre_trade_gate._MAX_RISK_PCT_PER_TRADE,
            float(rm.current_balance),
        )
        assert after == before

        # And the cap still bites: one step above the permitted size is refused.
        stop = PRICE * (1.0 - rm.config.default_stop_loss_pct / 100.0)
        with pytest.raises(TradeBlockedError):
            PreTradeGate(rm).check(
                GateOrder(symbol="XAU_USD", side="BUY", quantity=expected + 0.01, price=PRICE, stop_loss=stop)
            )

    def test_the_gate_reports_the_same_limit_its_checks_enforce(self):
        from risk import pre_trade_gate
        from risk.pre_trade_gate import GateOrder, PreTradeGate, TradeBlockedError

        rm = _fresh_rm(1_000_000.0)
        gate = PreTradeGate(rm)
        limit = gate.max_quantity(GateOrder(symbol="XAU_USD", side="BUY", quantity=8.0, price=PRICE))
        assert limit is not None
        raw = min(
            1_000_000.0 * rm.config.max_position_size_pct / PRICE,
            1_000_000.0 * pre_trade_gate._MAX_RISK_PCT_PER_TRADE / PRICE,
        )
        assert limit.quantity == pytest.approx(raw)
        assert math.isfinite(limit.quantity)
        gate.check(GateOrder(symbol="XAU_USD", side="BUY", quantity=limit.quantity * 0.999, price=PRICE))
        with pytest.raises(TradeBlockedError):
            gate.check(GateOrder(symbol="XAU_USD", side="BUY", quantity=limit.quantity * 1.001, price=PRICE))


class _StubRM:
    """A risk manager reduced to the attributes the size limits read."""

    def __init__(self, *, balance=100_000.0, pct=0.05, config=True, prices=None, getter=None):
        self.current_balance = balance
        self.config = type("Cfg", (), {"max_position_size_pct": pct})() if config else None
        if prices is not None:
            self.prices = prices
        if getter is not None:
            self.get_current_gold_price = getter


@pytest.mark.unit
class TestMaxQuantityEdges:
    def _order(self, **kw):
        from risk.pre_trade_gate import GateOrder

        return GateOrder(symbol="XAU_USD", side="BUY", quantity=kw.pop("quantity", 8.0), **kw)

    def test_an_unpriceable_order_has_no_limit_to_offer(self):
        from risk.pre_trade_gate import PreTradeGate

        assert PreTradeGate(_StubRM()).max_quantity(self._order()) is None

    def test_a_market_order_is_sized_against_the_risk_managers_mark(self):
        from risk import pre_trade_gate
        from risk.pre_trade_gate import PreTradeGate

        limit = PreTradeGate(_StubRM(prices={"XAU_USD": PRICE})).max_quantity(self._order())
        assert limit.price == PRICE
        assert limit.quantity == pytest.approx(100_000.0 * pre_trade_gate._MAX_RISK_PCT_PER_TRADE / PRICE)

    def test_a_price_accessor_that_raises_is_skipped_not_fatal(self):
        from risk.pre_trade_gate import PreTradeGate

        def _broken(*_a):
            raise RuntimeError("feed down")

        def _no_symbol_then_broken(*a):
            if a:
                raise TypeError("takes no symbol")
            raise RuntimeError("feed down")

        assert PreTradeGate(_StubRM(getter=_broken)).max_quantity(self._order()) is None
        assert PreTradeGate(_StubRM(getter=_no_symbol_then_broken)).max_quantity(self._order()) is None

    def test_a_stop_loss_sizes_by_the_distance_to_the_stop(self):
        from risk import pre_trade_gate
        from risk.pre_trade_gate import PreTradeGate

        rm = _StubRM(pct=1.0)  # position cap far above the risk cap
        limit = PreTradeGate(rm).max_quantity(self._order(price=PRICE, stop_loss=PRICE - 66.0))
        assert limit.binding_check == "risk_per_trade_cap"
        assert limit.quantity == pytest.approx(100_000.0 * pre_trade_gate._MAX_RISK_PCT_PER_TRADE / 66.0)

    def test_a_stop_at_the_entry_leaves_only_the_position_cap(self):
        from risk.pre_trade_gate import PreTradeGate

        limit = PreTradeGate(_StubRM()).max_quantity(self._order(price=PRICE, stop_loss=PRICE))
        assert limit.binding_check == "position_size"
        assert limit.quantity == pytest.approx(100_000.0 * 0.05 / PRICE)

    def test_no_balance_means_no_size_to_offer(self):
        # This returned ``math.inf`` (unlimited) until an unmeasured balance
        # stopped meaning "no size check applies"; check() now refuses it.
        from risk.pre_trade_gate import PreTradeGate

        assert PreTradeGate(_StubRM(balance=0.0)).max_quantity(self._order(price=PRICE)) is None

    def test_no_config_leaves_only_the_risk_cap(self):
        from risk.pre_trade_gate import PreTradeGate

        limit = PreTradeGate(_StubRM(config=False)).max_quantity(self._order(price=PRICE))
        assert limit.binding_check == "risk_per_trade_cap"


@pytest.mark.unit
class TestTheMasterLoopRecordsEveryOutcome:
    def test_a_gate_that_cannot_run_refuses_and_records_it(self, broker_mgr):
        rm = _fresh_rm(1_000_000.0)
        with patch("risk.pre_trade_gate.PreTradeGate.max_quantity", side_effect=RuntimeError("boom")):
            record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.8, "strength": 0.7}, broker_mgr)
        broker_mgr.place_order.assert_not_called()
        assert record["outcome"] == "gate_error"
        assert "RuntimeError" in record["reason"]

    def test_a_broker_failure_is_recorded_not_reported_as_submitted(self, broker_mgr):
        rm = _fresh_rm(1_000_000.0)
        broker_mgr.place_order.side_effect = ConnectionError("venue down")
        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.8, "strength": 0.7}, broker_mgr)
        assert record["outcome"] == "broker_error"
        assert record["order_id"] is None

    def test_the_last_decision_is_kept_on_the_instance(self, broker_mgr):
        rm = _fresh_rm(1_000_000.0)
        mcc = _mcc()
        record = _run(mcc, rm, {"action": "SELL", "confidence": 0.8, "strength": 0.7}, broker_mgr)
        assert mcc.last_execution_decision is record
        assert record["order_id"] == "ord-1"
