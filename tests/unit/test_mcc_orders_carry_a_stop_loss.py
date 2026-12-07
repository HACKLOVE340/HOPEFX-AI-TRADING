# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Every order the master control loop submits carries a stop loss.

Owner decision: "the master control loop attaches a STOP LOSS to every order."

Before this, ``core/mcc/master_control._execute_signal`` sent a bare market
order. The pre-trade gate's risk-per-trade check then had to treat the full
notional as the risk, so 1% of a 100,000 account allowed about 0.30 units of
XAU_USD at 3,300 — below the loop's one-unit minimum — and the loop placed
nothing. These tests pin the decided behaviour:

* the stop comes from the risk manager's own stop calculator
  (``RiskManager.calculate_stop_loss``, ``RiskConfig.default_stop_loss_pct``),
  is on the protective side of the entry for BUY and SELL, and is refused when
  it is missing, non-finite, at the entry or on the wrong side;
* the gate sizes and checks the order WITH that stop, so risk per unit is
  ``|entry - stop|``; the 1% cap itself does not move;
* the stop reaches the broker as ``stop_loss`` (not ``stop_price``, which is a
  stop-ENTRY trigger) and the paper broker stores it on the position;
* a broker path that cannot carry a stop is refused before anything is sent,
  and a broker answer that is not an order is never recorded as ``submitted``.

Expected sizes are computed here from the configuration, not from the code
under test.
"""

from __future__ import annotations

import math
import os
from decimal import ROUND_DOWN, Decimal
from unittest.mock import MagicMock, patch

import pytest

os.environ.setdefault("APP_ENV", "test")

PRICE = 3300.0


def _fresh_rm(balance: float):
    import kill_switch as ks_module
    from risk.manager import RiskManager

    ks_module.kill_switch.reset_for_testing()
    return RiskManager(initial_balance=balance)


def _expected_stop(rm, price: float, side: str) -> float:
    pct = rm.config.default_stop_loss_pct / 100.0
    return price * (1.0 - pct) if side == "BUY" else price * (1.0 + pct)


def _expected_quantity(rm, price: float, stop: float) -> float:
    """Largest size the gate's two size checks allow WITH a stop, by arithmetic."""
    from risk import pre_trade_gate

    balance = float(rm.current_balance)
    by_position = balance * rm.config.max_position_size_pct / price
    by_risk = balance * pre_trade_gate._MAX_RISK_PCT_PER_TRADE / abs(price - stop)
    raw = min(by_position, by_risk)
    return float(Decimal(str(raw)).quantize(Decimal("0.01"), rounding=ROUND_DOWN))


def _mcc(price: float | None = PRICE):
    from core.mcc.master_control import MasterControlCore, MCCConfig

    mcc = MasterControlCore(MCCConfig(max_strategies_active=5))
    if price is not None:
        mcc.current_prices["XAU_USD"] = Decimal(str(price))
    return mcc


def _mock_mgr(*, carries_stop=True, returns=None):
    mgr = MagicMock()
    mgr.carries_protective_stop = MagicMock(return_value=carries_stop)
    mgr.place_order = MagicMock(return_value=returns if returns is not None else MagicMock(order_id="ord-1"))
    return mgr


def _run(mcc, rm, composite, broker_mgr):
    with (
        patch("core.startup_factories.get_broker_manager", return_value=broker_mgr),
        patch("risk.manager.get_risk_manager", return_value=rm),
    ):
        return mcc._execute_signal(composite)


@pytest.mark.unit
class TestTheStopReachesTheBroker:
    @pytest.mark.parametrize(("action", "confidence"), [("BUY", 0.80), ("SELL", 0.75)])
    def test_the_broker_call_carries_a_stop_on_the_protective_side(self, action, confidence):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()

        record = _run(_mcc(), rm, {"action": action, "confidence": confidence, "strength": 0.7}, mgr)

        mgr.place_order.assert_called_once()
        kwargs = mgr.place_order.call_args.kwargs
        stop = kwargs.get("stop_loss")
        assert stop is not None, f"the order was sent without a stop loss: {kwargs}"
        assert math.isfinite(stop)
        if action == "BUY":
            assert stop < PRICE
        else:
            assert stop > PRICE
        assert stop == pytest.approx(_expected_stop(rm, PRICE, action))
        assert kwargs.get("stop_price") is None, "stop_price is a stop-ENTRY trigger, not a protective stop"
        assert record["stop_loss"] == stop
        assert record["stop_source"] == "risk_manager.calculate_stop_loss(default_stop_loss_pct)"
        assert record["stop_sent"] is True
        assert record["outcome"] == "submitted"

    def test_the_gate_evaluates_the_order_with_the_stop_it_is_sent_with(self):
        from risk.pre_trade_gate import PreTradeGate

        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()
        seen = []
        real_check = PreTradeGate.check

        def _spy(self, order):
            seen.append(order)
            return real_check(self, order)

        with patch.object(PreTradeGate, "check", _spy):
            _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        assert len(seen) == 1
        sent = mgr.place_order.call_args.kwargs
        assert seen[0].stop_loss == sent["stop_loss"]
        assert seen[0].quantity == sent["quantity"]


@pytest.mark.unit
class TestTheStopLetsTheDefaultAccountTrade:
    def test_the_cap_constant_is_unchanged(self):
        from risk import pre_trade_gate

        assert pytest.approx(0.01) == pre_trade_gate._MAX_RISK_PCT_PER_TRADE

    def test_a_100k_account_sizes_at_least_one_unit_with_the_stop(self):
        rm = _fresh_rm(100_000.0)
        balance = float(rm.current_balance)
        # Without a stop, the 1% cap treats full notional as the risk: 0.30 units.
        from risk import pre_trade_gate

        assert balance * pre_trade_gate._MAX_RISK_PCT_PER_TRADE / PRICE < 1.0

        mgr = _mock_mgr()
        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        expected = _expected_quantity(rm, PRICE, _expected_stop(rm, PRICE, "BUY"))
        assert expected >= 1.0
        mgr.place_order.assert_called_once()
        assert mgr.place_order.call_args.kwargs["quantity"] == pytest.approx(expected, abs=1e-12)
        assert record["quantity"] == pytest.approx(expected)
        assert record["outcome"] == "submitted"

    def test_an_account_where_one_unit_does_not_fit_even_with_the_stop_is_refused(self):
        rm = _fresh_rm(20_000.0)  # 5% of 20k = 1,000 notional -> 0.30 units at 3,300
        mgr = _mock_mgr()
        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_below_minimum"


@pytest.mark.unit
class TestAStopThatCannotBeTrustedRefuses:
    @pytest.mark.parametrize(
        "bad_stop",
        [None, float("nan"), float("inf"), 0.0, -1.0, PRICE, PRICE + 10.0, "3234"],
        ids=["none", "nan", "inf", "zero", "negative", "at_entry", "wrong_side", "not_a_number"],
    )
    def test_an_invalid_stop_for_a_buy_refuses(self, bad_stop):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()
        with patch.object(type(rm), "calculate_stop_loss", return_value=bad_stop):
            record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_no_valid_stop", record

    def test_a_wrong_side_stop_for_a_sell_refuses(self):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()
        with patch.object(type(rm), "calculate_stop_loss", return_value=PRICE - 50.0):
            record = _run(_mcc(), rm, {"action": "SELL", "confidence": 0.80, "strength": 0.7}, mgr)

        mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_no_valid_stop"

    def test_a_stop_calculator_that_raises_refuses(self):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()
        with patch.object(type(rm), "calculate_stop_loss", side_effect=RuntimeError("no config")):
            record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_no_valid_stop"

    def test_a_risk_manager_without_a_stop_calculator_refuses(self):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()
        with patch.object(type(rm), "calculate_stop_loss", None):
            record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_no_valid_stop"

    def test_no_mark_means_no_stop_and_nothing_is_sent(self):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()
        record = _run(_mcc(price=None), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_no_valid_stop"


@pytest.mark.unit
class TestABrokerPathThatDropsTheStopIsRefused:
    @pytest.mark.parametrize("answer", [False, None, MagicMock()], ids=["false", "none", "mock"])
    def test_a_manager_that_does_not_confirm_it_carries_a_stop_sends_nothing(self, answer):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr(carries_stop=answer)
        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        mgr.place_order.assert_not_called()
        assert record["outcome"] == "refused_stop_not_carried"

    def test_a_none_broker_answer_is_not_recorded_as_submitted(self):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()
        mgr.place_order.return_value = None
        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        assert record["outcome"] == "not_confirmed"

    def test_an_unawaited_coroutine_is_not_recorded_as_submitted(self):
        rm = _fresh_rm(100_000.0)
        mgr = _mock_mgr()

        async def _never_run():  # pragma: no cover - must not run
            raise AssertionError("an async broker call cannot run from the sync loop")

        mgr.place_order.return_value = _never_run()
        record = _run(_mcc(), rm, {"action": "BUY", "confidence": 0.80, "strength": 0.7}, mgr)

        assert record["outcome"] == "not_submitted"


@pytest.mark.unit
class TestBrokerManagerSaysWhetherItsAdapterCarriesAStop:
    def _mgr(self, broker):
        from brokers.manager import BrokerManager

        mgr = BrokerManager(primary_broker_name="b")
        mgr.register("b", broker)
        mgr.set_active("b")
        return mgr

    def test_the_paper_broker_carries_a_stop(self):
        from brokers.paper_trading import PaperTradingBroker

        assert self._mgr(PaperTradingBroker(initial_balance=100_000.0)).carries_protective_stop() is True

    def test_the_sync_oanda_connector_carries_a_stop(self):
        from brokers.oanda import OANDAConnector

        broker = OANDAConnector({"api_key": "x", "account_id": "101-001-1234567-001"})
        assert self._mgr(broker).carries_protective_stop() is True

    def test_an_adapter_whose_place_order_only_has_kwargs_does_not(self):
        class _Swallows:
            def place_order(self, symbol, side, order_type, quantity, **kwargs):
                return None

        assert self._mgr(_Swallows()).carries_protective_stop() is False

    def test_an_async_adapter_does_not_through_the_sync_manager(self):
        class _Async:
            async def place_order(self, symbol, side, order_type, quantity, stop_loss=None):
                return None

        assert self._mgr(_Async()).carries_protective_stop() is False

    def test_the_async_oanda_broker_does_not(self):
        from brokers.oanda import OANDABroker

        broker = OANDABroker.__new__(OANDABroker)
        assert self._mgr(broker).carries_protective_stop() is False

    def test_no_active_broker_does_not(self):
        from brokers.manager import BrokerManager

        assert BrokerManager(primary_broker_name="none").carries_protective_stop() is False


@pytest.mark.unit
class TestThePaperBrokerStoresTheStop:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("action", ["BUY", "SELL"])
    async def test_the_paper_position_carries_the_stop(self, action, monkeypatch):
        monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
        from brokers.manager import BrokerManager
        from brokers.paper_trading import PaperTradingBroker
        from core.side import normalise_side

        broker = PaperTradingBroker(initial_balance=100_000.0)
        await broker.connect()
        mgr = BrokerManager(primary_broker_name="paper")
        mgr.register("paper", broker)
        mgr.set_active("paper")
        price = float(broker.market_prices["XAU_USD"])
        rm = _fresh_rm(100_000.0)

        record = _run(_mcc(price), rm, {"action": action, "confidence": 0.80, "strength": 0.7}, mgr)

        assert record["outcome"] == "submitted", record
        assert record["stop_confirmed_by_broker"] is True
        positions = await broker.get_positions()
        assert len(positions) == 1
        position = positions[0]
        assert normalise_side(position.side) == action
        assert position.stop_loss == pytest.approx(_expected_stop(rm, price, action))
        if action == "BUY":
            assert position.stop_loss < price
        else:
            assert position.stop_loss > price
        assert position.quantity == pytest.approx(record["quantity"])
        assert position.quantity >= 1.0
        order = broker.orders[record["order_id"]]
        assert order.brackets_requested is True
        await broker.disconnect()
