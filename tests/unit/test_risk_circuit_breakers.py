# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Tests for risk/circuit_breakers.py — CircuitBreaker, RiskLimits, CircuitState."""

from __future__ import annotations

import json
import logging
from datetime import timezone
from unittest.mock import MagicMock

import pytest

from risk.circuit_breakers import (
    CircuitBreaker,
    CircuitState,
    RiskLimits,
    get_circuit_breakers,
    register_circuit_breaker,
)

UTC = timezone.utc


def _logged(caplog, level: str | None = None) -> list[str]:
    """Messages the circuit-breaker module logged, optionally at one level."""
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == "risk.circuit_breakers" and (level is None or r.levelname == level)
    ]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_broker(balance: float = 100_000.0) -> MagicMock:
    broker = MagicMock()
    broker.get_balance.return_value = balance
    broker.get_positions.return_value = []
    broker.cancel_all_orders.return_value = None
    broker.close_position.return_value = None
    return broker


def _make_cb(balance: float = 100_000.0) -> CircuitBreaker:
    broker = _make_broker(balance)
    return CircuitBreaker(broker=broker, redis_client=None)


# ---------------------------------------------------------------------------
# RiskLimits
# ---------------------------------------------------------------------------


class TestRiskLimits:
    def test_defaults(self):
        rl = RiskLimits()
        assert rl.max_daily_drawdown_pct == pytest.approx(0.03)
        assert rl.max_total_drawdown_pct == pytest.approx(0.10)
        assert rl.max_orders_per_minute == 10
        assert rl.max_leverage_ratio == pytest.approx(10.0)

    def test_custom_values(self):
        rl = RiskLimits(max_daily_drawdown_pct=0.05, max_orders_per_minute=20)
        assert rl.max_daily_drawdown_pct == pytest.approx(0.05)
        assert rl.max_orders_per_minute == 20


# ---------------------------------------------------------------------------
# CircuitState
# ---------------------------------------------------------------------------


class TestCircuitState:
    def test_values(self):
        assert CircuitState.CLOSED.value == "closed"
        assert CircuitState.OPEN.value == "open"
        assert CircuitState.HALF_OPEN.value == "half_open"


# ---------------------------------------------------------------------------
# CircuitBreaker construction
# ---------------------------------------------------------------------------


class TestCircuitBreakerInit:
    def test_initial_state_closed(self):
        cb = _make_cb()
        assert cb.state == CircuitState.CLOSED

    def test_initial_pnl_zero(self):
        cb = _make_cb()
        assert cb.daily_pnl == 0.0
        assert cb.total_pnl == 0.0

    def test_peak_balance_set_from_broker(self):
        cb = _make_cb(balance=50_000.0)
        assert cb.peak_balance == pytest.approx(50_000.0)

    def test_no_redis_no_crash(self):
        cb = _make_cb()
        assert cb.redis is None


# ---------------------------------------------------------------------------
# pre_trade_check
# ---------------------------------------------------------------------------


class TestPreTradeCheck:
    def test_allows_normal_order(self):
        cb = _make_cb()
        order = {"symbol": "XAUUSD", "side": "buy", "size": 1.0, "price": 1900.0}
        allowed, reason = cb.pre_trade_check(order)
        assert allowed is True
        assert reason is None

    def test_blocks_when_open(self):
        cb = _make_cb()
        cb.state = CircuitState.OPEN
        cb.breach_history.append({"reason": "TEST", "message": "test"})
        order = {"symbol": "XAUUSD", "side": "buy", "size": 1.0, "price": 1900.0}
        allowed, reason = cb.pre_trade_check(order)
        assert allowed is False
        assert reason is not None

    def test_blocks_oversized_order(self):
        cb = _make_cb()
        # notional = 1000 * 2000 = 2_000_000 > default max_order_size 100_000
        order = {"symbol": "XAUUSD", "side": "buy", "size": 1000.0, "price": 2000.0}
        allowed, reason = cb.pre_trade_check(order)
        assert allowed is False
        assert "size" in reason.lower() or "limit" in reason.lower()

    def test_records_order_timestamp(self):
        cb = _make_cb()
        order = {"symbol": "XAUUSD", "side": "buy", "size": 0.1, "price": 1900.0}
        cb.pre_trade_check(order)
        assert len(cb.orders_last_minute) == 1

    def test_half_open_reduces_size(self):
        cb = _make_cb()
        cb.state = CircuitState.HALF_OPEN
        order = {"symbol": "XAUUSD", "side": "buy", "size": 2.0, "price": 1900.0}
        allowed, _ = cb.pre_trade_check(order)
        assert allowed is True
        assert order["size"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# update_trade_result
# ---------------------------------------------------------------------------


class TestUpdateTradeResult:
    def test_loss_increments_streak(self):
        cb = _make_cb()
        cb.update_trade_result(-500.0)
        assert cb.consecutive_losses == 1
        assert cb.loss_streak_amount == pytest.approx(500.0)

    def test_win_resets_streak(self):
        cb = _make_cb()
        cb.update_trade_result(-500.0)
        cb.update_trade_result(200.0)
        assert cb.consecutive_losses == 0
        assert cb.loss_streak_amount == pytest.approx(0.0)

    def test_multiple_losses_accumulate(self):
        cb = _make_cb()
        cb.update_trade_result(-100.0)
        cb.update_trade_result(-200.0)
        assert cb.consecutive_losses == 2
        assert cb.loss_streak_amount == pytest.approx(300.0)


# ---------------------------------------------------------------------------
# manual_override
# ---------------------------------------------------------------------------


class TestManualOverride:
    def test_enable_override(self):
        cb = _make_cb()
        cb.manual_override(enable=True, reason="ops decision", authorized_by="admin")
        assert cb._manual_override is True
        assert cb._override_reason == "ops decision"

    @pytest.mark.asyncio
    async def test_disable_override(self):
        cb = _make_cb()
        cb.manual_override(enable=True, reason="test", authorized_by="admin")
        cb.manual_override(enable=False, reason="cleared", authorized_by="admin")
        assert cb._manual_override is False
        assert cb._override_reason is None

    def test_audit_trail_recorded(self):
        cb = _make_cb()
        cb.manual_override(enable=True, reason="test", authorized_by="admin")
        assert len(cb.state_changes) >= 1
        assert cb.state_changes[-1]["authorized_by"] == "admin"


# ---------------------------------------------------------------------------
# async trigger
# ---------------------------------------------------------------------------


class TestAsyncTrigger:
    @pytest.mark.asyncio
    async def test_trigger_opens_circuit(self):
        cb = _make_cb()
        await cb._trigger_circuit_breaker("TEST", "unit test trigger")
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_trigger_records_breach(self):
        cb = _make_cb()
        await cb._trigger_circuit_breaker("DAILY_DRAWDOWN", "drawdown exceeded")
        assert len(cb.breach_history) == 1
        assert cb.breach_history[0]["reason"] == "DAILY_DRAWDOWN"

    @pytest.mark.asyncio
    async def test_double_trigger_no_duplicate(self):
        cb = _make_cb()
        await cb._trigger_circuit_breaker("TEST", "first")
        await cb._trigger_circuit_breaker("TEST", "second")
        # Second call is a no-op when already OPEN
        assert len(cb.breach_history) == 1


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class TestRegistry:
    def test_register_and_retrieve(self):
        cb = _make_cb()
        register_circuit_breaker("test_broker", cb)
        registry = get_circuit_breakers()
        assert "test_broker" in registry
        assert registry["test_broker"] is cb


# ---------------------------------------------------------------------------
# get_status
# ---------------------------------------------------------------------------


class TestGetStatus:
    def test_status_keys(self):
        cb = _make_cb()
        s = cb.get_status()
        assert "state" in s
        # total_drawdown replaced the old current_drawdown key (more descriptive)
        assert "total_drawdown" in s
        assert "daily_drawdown" in s
        assert "daily_pnl" in s
        assert "consecutive_losses" in s
        assert "open_positions" in s
        assert "manual_override" in s
        assert "last_breach" in s
        assert "limits" in s

    def test_status_state_value(self):
        cb = _make_cb()
        s = cb.get_status()
        assert s["state"] == "closed"

    def test_status_last_breach_none_initially(self):
        cb = _make_cb()
        assert cb.get_status()["last_breach"] is None

    @pytest.mark.asyncio
    async def test_status_last_breach_after_trigger(self):
        cb = _make_cb()
        await cb._trigger_circuit_breaker("TEST", "test breach")
        s = cb.get_status()
        assert s["last_breach"] is not None
        assert s["last_breach"]["reason"] == "TEST"


# ---------------------------------------------------------------------------
# _check_risk_limits — async monitoring paths
# ---------------------------------------------------------------------------


class TestCheckRiskLimits:
    @pytest.mark.asyncio
    async def test_daily_drawdown_triggers_circuit(self):
        # Balance is 97k, day opened at 100k → 3% daily DD ≥ 3% limit
        broker = _make_broker(balance=97_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        cb.peak_balance = 100_000.0
        cb.day_open_balance = 100_000.0  # today opened at peak
        await cb._check_risk_limits()
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_total_drawdown_triggers_circuit(self):
        # Balance is 89k, all-time peak 100k → 11% total DD > 10% limit.
        # Today opened at 89k so daily DD = 0% (no daily breach).
        broker = _make_broker(balance=89_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        cb.peak_balance = 100_000.0
        cb.day_open_balance = 89_000.0  # today opened at current balance
        await cb._check_risk_limits()
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_order_rate_limit_triggers_circuit(self):
        from datetime import datetime, timezone

        cb = _make_cb()
        # Fill orders_last_minute with recent timestamps
        now = datetime.now(timezone.utc)
        for _ in range(cb.limits.max_orders_per_minute):
            cb.orders_last_minute.append(now)
        await cb._check_risk_limits()
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_loss_streak_triggers_circuit(self):
        cb = _make_cb(balance=100_000.0)
        cb.consecutive_losses = cb.limits.max_consecutive_losses
        cb.loss_streak_amount = cb.limits.max_loss_streak_pct * 100_000.0 + 1
        await cb._check_risk_limits()
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_no_breach_stays_closed(self):
        cb = _make_cb(balance=100_000.0)
        cb.peak_balance = 100_000.0
        await cb._check_risk_limits()
        assert cb.state == CircuitState.CLOSED


# ---------------------------------------------------------------------------
# _execute_kill_switch
# ---------------------------------------------------------------------------


class TestExecuteKillSwitch:
    @pytest.mark.asyncio
    async def test_closes_all_positions(self, caplog):
        broker = _make_broker()
        call_count = {"n": 0}

        def _get_positions():
            call_count["n"] += 1
            # First call: has positions; subsequent calls: empty
            if call_count["n"] == 1:
                return [{"symbol": "XAUUSD", "notional": 1000}]
            return []

        broker.get_positions.side_effect = _get_positions
        cb = CircuitBreaker(broker=broker, redis_client=None)
        with caplog.at_level(logging.INFO, logger="risk.circuit_breakers"):
            await cb._execute_kill_switch("TEST")
        broker.cancel_all_orders.assert_called()
        broker.close_position.assert_called()
        # Each open position is closed at market, and the closure is verified.
        assert broker.close_position.call_args_list[0].args == ({"symbol": "XAUUSD", "notional": 1000},)
        assert broker.close_position.call_args_list[0].kwargs == {"order_type": "MARKET"}
        messages = _logged(caplog)
        assert "✅ All positions closed successfully" in messages
        assert not [m for m in messages if "PARTIAL FAILURE" in m]

    @pytest.mark.asyncio
    async def test_no_positions_exits_early(self, caplog):
        broker = _make_broker()
        broker.get_positions.return_value = []
        cb = CircuitBreaker(broker=broker, redis_client=None)
        with caplog.at_level(logging.INFO, logger="risk.circuit_breakers"):
            await cb._execute_kill_switch("TEST")
        broker.cancel_all_orders.assert_not_called()
        broker.close_position.assert_not_called()
        messages = _logged(caplog)
        assert "No open positions to close" in messages
        # Nothing open means nothing to escalate.
        assert not [m for m in messages if "PARTIAL FAILURE" in m or "BROKER-LEVEL" in m]

    @pytest.mark.asyncio
    async def test_close_position_exception_continues(self, caplog):
        broker = _make_broker()
        call_count = {"n": 0}

        def _get_positions():
            call_count["n"] += 1
            if call_count["n"] == 1:
                return [{"symbol": "XAUUSD", "notional": 1000}]
            return []

        broker.get_positions.side_effect = _get_positions
        broker.close_position.side_effect = RuntimeError("broker error")
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # Should not raise
        with caplog.at_level(logging.INFO, logger="risk.circuit_breakers"):
            assert await cb._execute_kill_switch("TEST") is None
        # The failed close is reported at ERROR with the position and the cause,
        # and the loop still went on to verify (and found the book flat).
        assert _logged(caplog, "ERROR") == [
            "Failed to close position {'symbol': 'XAUUSD', 'notional': 1000}: broker error"
        ]
        assert "✅ All positions closed successfully" in _logged(caplog, "INFO")

    @pytest.mark.asyncio
    async def test_remaining_positions_triggers_broker_level_cancel(self, caplog):
        broker = _make_broker()
        # Always returns positions — never clears
        broker.get_positions.return_value = [{"symbol": "XAUUSD", "notional": 1000}]
        broker._ib = None  # not IBKR: the escalation is the generic cancel-all
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # Should not raise even with persistent positions
        with caplog.at_level(logging.INFO, logger="risk.circuit_breakers"):
            await cb._execute_kill_switch("TEST")
        # cancel_all_orders called multiple times (retries + broker-level escalation)
        assert broker.cancel_all_orders.call_count >= 1
        critical = _logged(caplog, "CRITICAL")
        assert (
            "🚨 KILL SWITCH PARTIAL FAILURE: 1 position(s) remain after 3 retries — escalating to broker-level cancel"
        ) in critical
        assert "BROKER-LEVEL CANCEL-ALL triggered. reason=TEST broker=MagicMock" in critical
        assert "broker.cancel_all_orders() executed as broker-level escalation." in critical
        assert [m for m in critical if m.startswith("EMERGENCY ALERT: Kill switch partial failure: 1 position(s)")]
        assert len([m for m in _logged(caplog, "WARNING") if "still open, retrying" in m]) == 3


# ---------------------------------------------------------------------------
# _broker_level_cancel_all
# ---------------------------------------------------------------------------


class TestBrokerLevelCancelAll:
    def test_generic_fallback_calls_cancel_all_orders(self):
        # Use a plain object so MagicMock doesn't auto-create _ib
        class _Broker:
            def get_balance(self):
                return 100_000.0

            def get_positions(self):
                return []

            def cancel_all_orders(self):
                self._cancelled = True

            def get_daily_pnl(self):
                return 0.0

        broker = _Broker()
        cb = CircuitBreaker(broker=broker, redis_client=None)
        cb._broker_level_cancel_all("TEST")
        assert getattr(broker, "_cancelled", False) is True

    def test_ibkr_path_with_ib_object(self, caplog):
        broker = _make_broker()
        ib_mock = MagicMock()
        # Explicitly set _ib so getattr finds it
        broker._ib = ib_mock
        # Remove auto-spec so hasattr works correctly
        cb = CircuitBreaker(broker=broker, redis_client=None)
        with caplog.at_level(logging.INFO, logger="risk.circuit_breakers"):
            cb._broker_level_cancel_all("TEST")
        ib_mock.reqGlobalCancel.assert_called_once()
        # The IBKR global cancel is the escalation; the generic fallback is not reached.
        assert "IBKR reqGlobalCancel() executed." in _logged(caplog, "CRITICAL")
        assert not [m for m in _logged(caplog) if "cancel_all_orders() executed" in m]

    def test_ibkr_exception_falls_through_to_generic(self, caplog):
        broker = _make_broker()
        ib_mock = MagicMock()
        ib_mock.reqGlobalCancel.side_effect = RuntimeError("ib error")
        broker._ib = ib_mock
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # Should not raise — falls through to generic cancel
        with caplog.at_level(logging.INFO, logger="risk.circuit_breakers"):
            cb._broker_level_cancel_all("TEST")
        broker.cancel_all_orders.assert_called()
        assert _logged(caplog, "ERROR") == ["IBKR reqGlobalCancel failed: ib error"]
        assert "broker.cancel_all_orders() executed as broker-level escalation." in _logged(caplog, "CRITICAL")

    def test_cancel_all_orders_exception_does_not_propagate(self, caplog):
        broker = _make_broker()
        broker.cancel_all_orders.side_effect = RuntimeError("broker down")
        # A MagicMock grows an `_ib` on access, which would take the IBKR branch
        # and never reach cancel_all_orders; this test is about the generic one.
        broker._ib = None
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # Should not raise
        with caplog.at_level(logging.INFO, logger="risk.circuit_breakers"):
            assert cb._broker_level_cancel_all("TEST") is None
        assert _logged(caplog, "ERROR") == ["broker.cancel_all_orders() escalation failed: broker down"]
        assert not [m for m in _logged(caplog) if "executed as broker-level escalation" in m]


# ---------------------------------------------------------------------------
# _persist_state / _load_state with Redis mock
# ---------------------------------------------------------------------------


class TestPersistAndLoadState:
    def test_persist_state_with_redis(self):
        redis_mock = MagicMock()
        broker = _make_broker()
        cb = CircuitBreaker(broker=broker, redis_client=redis_mock)
        redis_mock.reset_mock()
        cb.daily_pnl = -250.0
        cb.consecutive_losses = 2
        cb._persist_state()
        redis_mock.hset.assert_called()
        redis_mock.expire.assert_called()
        # The exact hash written, under the key `_load_state` reads back, with a TTL.
        key = redis_mock.hset.call_args.args[0]
        written = redis_mock.hset.call_args.kwargs["mapping"]
        assert key == "circuit_breaker:state"
        assert written["state"] == "closed"
        assert written["daily_pnl"] == -250.0
        assert written["peak_balance"] == cb.peak_balance == 100_000.0
        assert written["consecutive_losses"] == 2
        assert json.loads(written["breach_history"]) == []
        assert redis_mock.expire.call_args.args == ("circuit_breaker:state", 86400)

    def test_persist_state_redis_exception_no_crash(self, caplog):
        redis_mock = MagicMock()
        redis_mock.hset.side_effect = Exception("redis down")
        broker = _make_broker()
        cb = CircuitBreaker(broker=broker, redis_client=redis_mock)
        caplog.clear()
        with caplog.at_level(logging.ERROR, logger="risk.circuit_breakers"):
            assert cb._persist_state() is None  # should not raise
        # The lost write is reported, and the in-memory state is unaffected.
        assert _logged(caplog, "ERROR") == ["Failed to persist state: redis down"]
        assert cb.state == CircuitState.CLOSED

    def test_load_state_with_redis_data(self):
        redis_mock = MagicMock()
        redis_mock.hgetall.return_value = {
            b"daily_pnl": b"-500.0",
            b"peak_balance": b"105000.0",
            b"consecutive_losses": b"2",
        }
        broker = _make_broker(balance=100_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=redis_mock)
        # _load_state runs before _initialize_monitoring which sets peak_balance
        # from broker.get_balance(). So daily_pnl and consecutive_losses are loaded
        # but peak_balance is overwritten by _initialize_monitoring.
        assert cb.daily_pnl == pytest.approx(-500.0)
        assert cb.consecutive_losses == 2
        # peak_balance is set by _initialize_monitoring to broker.get_balance()
        assert cb.peak_balance == pytest.approx(100_000.0)

    def test_load_state_redis_exception_no_crash(self):
        redis_mock = MagicMock()
        redis_mock.hgetall.side_effect = Exception("redis down")
        broker = _make_broker()
        # Should not raise during construction
        cb = CircuitBreaker(broker=broker, redis_client=redis_mock)
        assert cb is not None

    def test_load_state_empty_data(self):
        redis_mock = MagicMock()
        redis_mock.hgetall.return_value = {}
        broker = _make_broker()
        cb = CircuitBreaker(broker=broker, redis_client=redis_mock)
        assert cb.daily_pnl == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# _calculate_daily_pnl
# ---------------------------------------------------------------------------


class TestCalculateDailyPnl:
    def test_uses_broker_get_daily_pnl(self):
        broker = _make_broker()
        broker.get_daily_pnl.return_value = -1500.0
        cb = CircuitBreaker(broker=broker, redis_client=None)
        assert cb._calculate_daily_pnl() == pytest.approx(-1500.0)

    def test_returns_zero_when_no_get_daily_pnl(self):
        broker = _make_broker()
        del broker.get_daily_pnl  # remove the attribute
        cb = CircuitBreaker(broker=broker, redis_client=None)
        assert cb._calculate_daily_pnl() == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# _calculate_total_exposure
# ---------------------------------------------------------------------------


class TestCalculateTotalExposure:
    def test_sums_notional(self):
        broker = _make_broker()
        broker.get_positions.return_value = [
            {"symbol": "XAUUSD", "notional": 5000},
            {"symbol": "EURUSD", "notional": 3000},
        ]
        cb = CircuitBreaker(broker=broker, redis_client=None)
        assert cb._calculate_total_exposure() == pytest.approx(8000.0)

    def test_empty_positions_zero_exposure(self):
        cb = _make_cb()
        assert cb._calculate_total_exposure() == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# _would_breach_correlation_limit / _is_correlated
# ---------------------------------------------------------------------------


class TestCorrelation:
    def test_correlated_pairs_detected(self):
        cb = _make_cb()
        assert cb._is_correlated("EUR/USD", "GBP/USD") is True

    def test_uncorrelated_pairs(self):
        cb = _make_cb()
        assert cb._is_correlated("EUR/USD", "XAU/USD") is False

    def test_same_symbol_correlated(self):
        cb = _make_cb()
        assert cb._is_correlated("XAU/USD", "XAG/USD") is True

    def test_correlation_limit_not_breached_with_no_positions(self):
        cb = _make_cb()
        assert cb._would_breach_correlation_limit("EUR/USD") is False

    def test_correlation_limit_breached_with_max_correlated(self):
        broker = _make_broker()
        broker.get_positions.return_value = [
            {"symbol": "EUR/USD", "notional": 1000},
            {"symbol": "GBP/USD", "notional": 1000},
            {"symbol": "AUD/USD", "notional": 1000},
        ]
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # max_correlated_positions=3, all 3 are correlated with NZD/USD
        assert cb._would_breach_correlation_limit("NZD/USD") is True


# ---------------------------------------------------------------------------
# pre_trade_check — exposure and correlation blocks
# ---------------------------------------------------------------------------


class TestPreTradeCheckAdvanced:
    def test_blocks_on_exposure_breach(self):
        broker = _make_broker(balance=100_000.0)
        broker.get_positions.return_value = [
            {"symbol": "XAUUSD", "notional": 19_000},  # 19% exposure
        ]
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # New order: 5000 notional → total 24% > 20% limit
        order = {"symbol": "EURUSD", "size": 2.5, "price": 2000.0}
        allowed, reason = cb.pre_trade_check(order)
        assert allowed is False
        assert "exposure" in reason.lower()

    def test_blocks_on_correlation_breach(self):
        broker = _make_broker(balance=100_000.0)
        broker.get_positions.return_value = [
            {"symbol": "EUR/USD", "notional": 100},
            {"symbol": "GBP/USD", "notional": 100},
            {"symbol": "AUD/USD", "notional": 100},
        ]
        cb = CircuitBreaker(broker=broker, redis_client=None)
        order = {"symbol": "NZD/USD", "size": 0.01, "price": 0.65}
        allowed, reason = cb.pre_trade_check(order)
        assert allowed is False
        assert "correlation" in reason.lower()


# ---------------------------------------------------------------------------
# on_breach callback
# ---------------------------------------------------------------------------


class TestOnBreachCallback:
    @pytest.mark.asyncio
    async def test_callback_fired_on_trigger(self):
        cb = _make_cb()
        fired = []
        cb.on_breach = lambda breach: fired.append(breach)
        await cb._trigger_circuit_breaker("TEST", "test")
        assert len(fired) == 1
        assert fired[0]["reason"] == "TEST"

    @pytest.mark.asyncio
    async def test_callback_exception_does_not_propagate(self, caplog):
        cb = _make_cb()
        cb.on_breach = lambda breach: (_ for _ in ()).throw(RuntimeError("boom"))
        # Should not raise
        with caplog.at_level(logging.ERROR, logger="risk.circuit_breakers"):
            await cb._trigger_circuit_breaker("TEST", "test")
        # A broken callback neither undoes the halt nor goes unreported.
        assert cb.state == CircuitState.OPEN
        assert cb.breach_history[-1]["reason"] == "TEST"
        assert "Breach callback error: boom" in _logged(caplog, "ERROR")


# ---------------------------------------------------------------------------
# shutdown
# ---------------------------------------------------------------------------


class TestShutdown:
    def test_shutdown_sets_flag(self):
        cb = _make_cb()
        cb.shutdown()
        assert cb._shutdown is True

    @pytest.mark.asyncio
    async def test_shutdown_cancels_monitoring_task(self):
        import asyncio

        cb = _make_cb()

        async def _dummy():
            await asyncio.sleep(100)

        task = asyncio.create_task(_dummy())
        cb._monitoring_task = task
        cb.shutdown()
        # Give the event loop a chance to process the cancellation
        await asyncio.sleep(0)
        assert task.cancelled() or task.cancelling() > 0

    def test_shutdown_no_task_no_crash(self):
        cb = _make_cb()
        cb._monitoring_task = None
        cb.shutdown()  # should not raise
        assert cb._shutdown is True


# ---------------------------------------------------------------------------
# _get_last_breach_reason
# ---------------------------------------------------------------------------


class TestGetLastBreachReason:
    def test_no_history_returns_unknown(self):
        cb = _make_cb()
        assert cb._get_last_breach_reason() == "Unknown"

    def test_returns_last_reason(self):
        cb = _make_cb()
        cb.breach_history.append({"reason": "DAILY_DRAWDOWN", "message": "test"})
        assert cb._get_last_breach_reason() == "DAILY_DRAWDOWN"


# ---------------------------------------------------------------------------
# _monitoring_loop exception handling
# ---------------------------------------------------------------------------


class TestMonitoringLoop:
    @pytest.mark.asyncio
    async def test_monitoring_loop_handles_exception(self, caplog):
        cb = _make_cb()
        cb._shutdown = False
        call_count = {"n": 0}

        async def _bad_check():
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("transient error")
            cb._shutdown = True  # stop after second iteration

        cb._check_risk_limits = _bad_check
        # Run one iteration — exception should be caught, not propagated
        with caplog.at_level(logging.ERROR, logger="risk.circuit_breakers"):
            await cb._monitoring_loop()
        assert call_count["n"] >= 1
        # The loop survived the error, reported it, and ran again; one failure is
        # below the fail-closed threshold, so the breaker stays closed.
        assert call_count["n"] == 2
        assert _logged(caplog, "ERROR") == ["Risk monitoring error (1 consecutive): transient error"]
        assert cb.state == CircuitState.CLOSED


# ---------------------------------------------------------------------------
# _schedule_recovery — manual override path
# ---------------------------------------------------------------------------


class TestScheduleRecovery:
    @pytest.mark.asyncio
    async def test_manual_override_skips_recovery(self):
        cb = _make_cb()
        cb.state = CircuitState.OPEN
        cb._manual_override = True
        # Patch cooldown to 0 so test doesn't wait 15 minutes
        cb.limits.circuit_breaker_cooldown_minutes = 0
        await cb._schedule_recovery()
        # State should remain OPEN (manual override prevented auto-recovery)
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_recovery_transitions_to_half_open(self):
        cb = _make_cb()
        cb.state = CircuitState.OPEN
        cb._manual_override = False
        cb.limits.circuit_breaker_cooldown_minutes = 0
        await cb._schedule_recovery()
        assert cb.state == CircuitState.HALF_OPEN


# ---------------------------------------------------------------------------
# _check_recovery paths
# ---------------------------------------------------------------------------


class TestCheckRecovery:
    @pytest.mark.asyncio
    async def test_recovery_closes_circuit_when_drawdown_recovered(self):
        from unittest.mock import patch

        cb = _make_cb()
        cb.state = CircuitState.HALF_OPEN
        # daily_drawdown well below 50% of daily limit (0.03 * 0.5 = 0.015)
        cb.daily_drawdown = 0.001
        # Patch sleep to avoid waiting 5 minutes
        with patch("asyncio.sleep", return_value=None):
            await cb._check_recovery()
        assert cb.state == CircuitState.CLOSED

    @pytest.mark.asyncio
    async def test_recovery_reopens_circuit_when_drawdown_persists(self):
        from unittest.mock import patch

        cb = _make_cb()
        cb.state = CircuitState.HALF_OPEN
        # daily_drawdown above 50% of daily limit (0.03 * 0.5 = 0.015)
        cb.daily_drawdown = 0.05
        with patch("asyncio.sleep", return_value=None):
            await cb._check_recovery()
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_check_recovery_exits_if_not_half_open(self):
        from unittest.mock import patch

        cb = _make_cb()
        cb.state = CircuitState.CLOSED  # not HALF_OPEN
        with patch("asyncio.sleep", return_value=None):
            await cb._check_recovery()
        assert cb.state == CircuitState.CLOSED  # unchanged


# ---------------------------------------------------------------------------
# manual_override — disable path re-evaluates limits
# ---------------------------------------------------------------------------


class TestManualOverrideDisable:
    @pytest.mark.asyncio
    async def test_disable_override_triggers_risk_check(self):
        import asyncio

        cb = _make_cb()
        cb.manual_override(enable=True, reason="test", authorized_by="admin")
        # Disable — this creates an asyncio task for _check_risk_limits
        cb.manual_override(enable=False, reason="cleared", authorized_by="admin")
        assert cb._manual_override is False
        # Give event loop a tick to process the task
        await asyncio.sleep(0)


# ---------------------------------------------------------------------------
# _send_circuit_breaker_telegram — module-level function
# ---------------------------------------------------------------------------


class TestSendCircuitBreakerTelegram:
    def test_no_alert_engine_no_crash(self, caplog):
        from unittest.mock import patch
        from risk.circuit_breakers import _send_circuit_breaker_telegram

        # Patch get_alert_engine inside the notifications module
        with (
            caplog.at_level(logging.DEBUG, logger="risk.circuit_breakers"),
            patch("notifications.get_alert_engine", return_value=None),
            patch("risk.circuit_breakers.spawn") as spawned,
        ):
            assert _send_circuit_breaker_telegram("TEST", "test message") is None
        # No engine: nothing is scheduled, and it is a clean return, not a
        # failure swallowed by the handler.
        spawned.assert_not_called()
        assert not [m for m in _logged(caplog) if "alert suppressed" in m]

    def test_import_error_no_crash(self, caplog):
        import sys
        from risk.circuit_breakers import _send_circuit_breaker_telegram

        # Temporarily replace notifications with a broken module
        import types

        broken = types.ModuleType("notifications")
        broken.get_alert_engine = None  # not callable
        old = sys.modules.get("notifications")
        sys.modules["notifications"] = broken
        try:
            with caplog.at_level(logging.DEBUG, logger="risk.circuit_breakers"):
                assert _send_circuit_breaker_telegram("TEST", "test message") is None
            # The failure is swallowed (a notification outage must not block the
            # breaker) but leaves a trace naming the cause.
            assert _logged(caplog, "DEBUG") == [
                "Circuit-breaker Telegram alert suppressed: 'NoneType' object is not callable"
            ]
        finally:
            if old is not None:
                sys.modules["notifications"] = old
            else:
                sys.modules.pop("notifications", None)


# ---------------------------------------------------------------------------
# RiskLimits — additional fields
# ---------------------------------------------------------------------------


class TestRiskLimitsAdditional:
    def test_halt_on_volatility_spike_default(self):
        rl = RiskLimits()
        assert rl.halt_on_volatility_spike is True

    def test_max_consecutive_losses_default(self):
        rl = RiskLimits()
        assert rl.max_consecutive_losses == 5

    def test_circuit_breaker_cooldown_default(self):
        rl = RiskLimits()
        assert rl.circuit_breaker_cooldown_minutes == 15


# ---------------------------------------------------------------------------
# Bug-fix regression tests
# ---------------------------------------------------------------------------


class TestZeroDivisionFix:
    """Regression: _check_risk_limits must not raise ZeroDivisionError when
    peak_balance is 0 (broker not yet connected or returns 0 on first call)."""

    @pytest.mark.asyncio
    async def test_no_zero_division_when_peak_balance_zero(self):
        """Broker returns 0 — must not raise ZeroDivisionError."""
        broker = _make_broker(balance=0.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # peak_balance is 0 after init with zero balance
        assert cb.peak_balance == 0.0
        # Should not raise
        await cb._check_risk_limits()
        assert cb.current_drawdown == pytest.approx(0.0)

    @pytest.mark.asyncio
    async def test_no_zero_division_when_day_open_balance_zero(self):
        """day_open_balance is 0 — daily_drawdown must not raise."""
        broker = _make_broker(balance=0.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        cb.day_open_balance = 0.0
        await cb._check_risk_limits()
        assert cb.daily_drawdown == pytest.approx(0.0)

    @pytest.mark.asyncio
    async def test_drawdown_computed_correctly_after_loss(self):
        """After a 5% loss, current_drawdown should be ~0.05."""
        broker = _make_broker(balance=100_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # Simulate a 5% loss
        broker.get_balance.return_value = 95_000.0
        await cb._check_risk_limits()
        assert cb.current_drawdown == pytest.approx(0.05, abs=1e-6)

    @pytest.mark.asyncio
    async def test_peak_balance_never_decreases(self):
        """peak_balance must only increase, never decrease."""
        broker = _make_broker(balance=100_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        broker.get_balance.return_value = 110_000.0
        await cb._check_risk_limits()
        assert cb.peak_balance == pytest.approx(110_000.0)
        # Balance drops — peak must stay at 110k
        broker.get_balance.return_value = 90_000.0
        await cb._check_risk_limits()
        assert cb.peak_balance == pytest.approx(110_000.0)


class TestDailyVsTotalDrawdownSeparation:
    """Regression: daily and total drawdown must be measured independently.

    Before the fix, both checks used the same ``current_drawdown`` value
    (measured from the all-time peak), so a 3% total drawdown would
    incorrectly trigger the daily limit even when today's session started
    at the current balance.
    """

    @pytest.mark.asyncio
    async def test_daily_drawdown_uses_day_open_not_peak(self):
        """Daily drawdown is from day_open_balance, not all-time peak."""
        broker = _make_broker(balance=100_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        # Simulate: account grew to 110k yesterday, today opened at 107k,
        # now at 105k.  Total DD = (110k-105k)/110k ≈ 4.5%.
        # Daily DD = (107k-105k)/107k ≈ 1.9% — below the 3% daily limit.
        cb.peak_balance = 110_000.0
        cb.day_open_balance = 107_000.0
        broker.get_balance.return_value = 105_000.0
        await cb._check_risk_limits()
        assert cb.daily_drawdown == pytest.approx(2_000 / 107_000, abs=1e-6)
        assert cb.current_drawdown == pytest.approx(5_000 / 110_000, abs=1e-6)
        # Circuit should still be CLOSED (daily DD < 3%)
        assert cb.state == CircuitState.CLOSED

    @pytest.mark.asyncio
    async def test_daily_limit_triggers_on_daily_drawdown(self):
        """A 4% daily loss triggers DAILY_DRAWDOWN even if total DD is small."""
        broker = _make_broker(balance=100_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        cb.limits.max_daily_drawdown_pct = 0.03
        # Today opened at 100k, now at 96k → 4% daily DD
        cb.day_open_balance = 100_000.0
        cb.peak_balance = 100_000.0
        broker.get_balance.return_value = 96_000.0
        await cb._check_risk_limits()
        assert cb.state == CircuitState.OPEN
        assert cb.breach_history[-1]["reason"] == "DAILY_DRAWDOWN"

    @pytest.mark.asyncio
    async def test_total_limit_triggers_on_total_drawdown(self):
        """A 12% total drawdown triggers TOTAL_DRAWDOWN even if today is flat."""
        broker = _make_broker(balance=100_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        cb.limits.max_total_drawdown_pct = 0.10
        # All-time peak was 100k, today opened at 88k (already down 12%),
        # current balance also 88k → daily DD = 0%, total DD = 12%.
        cb.peak_balance = 100_000.0
        cb.day_open_balance = 88_000.0
        broker.get_balance.return_value = 88_000.0
        await cb._check_risk_limits()
        assert cb.state == CircuitState.OPEN
        assert cb.breach_history[-1]["reason"] == "TOTAL_DRAWDOWN"

    @pytest.mark.asyncio
    async def test_daily_checked_before_total(self):
        """When both limits are breached, DAILY_DRAWDOWN is reported first."""
        broker = _make_broker(balance=100_000.0)
        cb = CircuitBreaker(broker=broker, redis_client=None)
        cb.limits.max_daily_drawdown_pct = 0.03
        cb.limits.max_total_drawdown_pct = 0.10
        # 15% total DD and 5% daily DD — both breached
        cb.peak_balance = 100_000.0
        cb.day_open_balance = 90_000.0
        broker.get_balance.return_value = 85_000.0
        await cb._check_risk_limits()
        assert cb.state == CircuitState.OPEN
        assert cb.breach_history[-1]["reason"] == "DAILY_DRAWDOWN"

    def test_get_status_exposes_both_drawdowns(self):
        """get_status() must include both daily_drawdown and total_drawdown."""
        cb = _make_cb(balance=100_000.0)
        status = cb.get_status()
        assert "daily_drawdown" in status
        assert "total_drawdown" in status
        assert "day_open_balance" in status


def test_pre_trade_check_refuses_missing_symbol():
    cb = _make_cb()

    allowed, reason = cb.pre_trade_check({"side": "buy", "size": 1.0, "price": 1900.0})

    assert allowed is False
    assert reason == "order symbol is missing or invalid"
