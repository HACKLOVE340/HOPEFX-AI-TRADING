# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`CircuitBreaker.pre_trade_check` refuses every order it should, and fails closed.

It is the inline check before each order, and the async monitor only samples about
once a second. Injected on a copied tree, each of these passed the whole circuit
breaker test set (836 tests): a non-positive balance accepted, the total and
daily drawdown limits ignored, the order-size cap ignored, and an unreadable
balance letting the order through. Each test below sets one condition and
checks the refusal and its reason.
"""

from __future__ import annotations

import pytest

from risk.circuit_breakers import CircuitBreaker

pytestmark = pytest.mark.unit


class _Broker:
    def __init__(self, balance: float = 100_000.0, *, fail: bool = False) -> None:
        self._balance = balance
        self._fail = fail

    def get_balance(self):
        if self._fail:
            raise RuntimeError("broker unreachable")
        return self._balance

    def get_positions(self):
        return []

    def get_daily_pnl(self):
        return 0.0


def _cb(balance: float = 100_000.0, *, fail: bool = False) -> CircuitBreaker:
    return CircuitBreaker(broker=_Broker(balance, fail=fail), redis_client=None)


def _small_order(cb: CircuitBreaker) -> dict:
    # Well inside every limit, so only the condition under test can refuse it.
    return {"symbol": "XAUUSD", "size": 0.01, "price": 2000.0}


def test_a_small_order_on_a_healthy_account_is_allowed():
    cb = _cb()
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is True and reason is None


@pytest.mark.parametrize("balance", [0.0, -5.0])
def test_a_non_positive_balance_is_refused(balance):
    cb = _cb(balance)
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is False
    assert reason == "invalid account balance"


def test_an_unreadable_balance_fails_closed():
    cb = _cb()  # construction reads the balance, so the broker fails only afterwards
    cb.broker._fail = True
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is False
    assert reason == "cannot verify account balance"


def test_a_total_drawdown_past_the_limit_is_refused():
    cb = _cb(100_000.0)
    limit = cb.limits.max_total_drawdown_pct
    cb.peak_balance = 100_000.0
    cb.broker._balance = 100_000.0 * (1 - limit * 1.5)
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is False
    assert reason.startswith("Total drawdown")


def test_a_daily_drawdown_past_the_limit_is_refused():
    cb = _cb(100_000.0)
    limit = cb.limits.max_daily_drawdown_pct
    cb.peak_balance = 100_000.0
    cb.day_open_balance = 100_000.0
    cb.broker._balance = 100_000.0 * (1 - limit * 1.5)
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is False
    assert reason.startswith("Daily drawdown")


def test_an_order_above_the_size_cap_is_refused():
    cb = _cb()
    cap = cb.limits.max_order_size
    order = {"symbol": "XAUUSD", "size": 1.0, "price": cap + 1.0}
    allowed, reason = cb.pre_trade_check(order)
    assert allowed is False
    assert reason.startswith("Order size")


def test_an_open_breaker_refuses_every_order():
    from risk.circuit_breakers import CircuitState

    cb = _cb()
    cb.state = CircuitState.OPEN
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is False
    assert reason.startswith("Circuit breaker OPEN")


def test_an_order_that_would_exceed_total_exposure_is_refused(monkeypatch):
    cb = _cb(100_000.0)
    # Existing exposure already sits at the limit, so any new notional breaches it.
    monkeypatch.setattr(cb, "_calculate_total_exposure", lambda: 100_000.0 * cb.limits.max_total_exposure_pct)
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is False
    assert reason.startswith("Exposure limit")


def test_a_correlated_symbol_is_refused(monkeypatch):
    cb = _cb()
    monkeypatch.setattr(cb, "_would_breach_correlation_limit", lambda symbol: True)
    allowed, reason = cb.pre_trade_check(_small_order(cb))
    assert allowed is False
    assert reason.startswith("Correlation limit")
