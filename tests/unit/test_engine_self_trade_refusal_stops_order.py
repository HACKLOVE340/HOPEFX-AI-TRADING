# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""`ExecutionEngine._check_pre_trade_gate` stops an order on a self-trade refusal.

`_check_self_trade` itself is tested in test_execution_engine_gates.py. This file
tests the caller: with the `if stp_reason is not None` branch removed, a
self-matching order went on to the margin check and was not refused by the
engine. Injected on a copied tree (scripts/mutation_probe.py), that mutant passed
all 26 test files that reference ExecutionEngine.
"""

from __future__ import annotations

import time

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest, ExecutionStatus

pytestmark = pytest.mark.unit


class _Risk:
    def check_pre_trade(self, *_a, **_k):
        return True, ""


def _engine() -> ExecutionEngine:
    engine = ExecutionEngine(broker_manager=None, risk_manager=_Risk())
    engine._broker = None
    return engine


def _request() -> ExecutionRequest:
    return ExecutionRequest(
        symbol="XAUUSD",
        side="BUY",
        quantity=1.0,
        order_type="MARKET",
        price=1950.0,
    )


async def _no_gate_refusal(_request):
    return None


async def test_a_self_trade_refusal_blocks_the_order_before_margin(monkeypatch):
    engine = _engine()
    reason = "[SELF_TRADE_PREVENTION] Order would self-match with resting order (action=reject)"
    monkeypatch.setattr(engine, "_run_pre_trade_gate", _no_gate_refusal)
    monkeypatch.setattr(engine, "_check_self_trade", lambda _request: reason)

    async def _margin_must_not_run(*_a, **_k):
        raise AssertionError("a self-trade refusal must stop the order before the margin check")

    monkeypatch.setattr(engine, "_check_margin", _margin_must_not_run)

    report = await engine._check_pre_trade_gate(_request(), time.monotonic())

    assert report is not None
    assert report.status is ExecutionStatus.BLOCKED
    assert report.message == reason


async def test_a_pre_trade_gate_refusal_stops_before_self_trade_is_consulted(monkeypatch):
    engine = _engine()

    async def _refuse(_request):
        return "[RISK] gate refused"

    def _stp_must_not_run(_request):
        raise AssertionError("a gate refusal must stop the order before self-trade is checked")

    monkeypatch.setattr(engine, "_run_pre_trade_gate", _refuse)
    monkeypatch.setattr(engine, "_check_self_trade", _stp_must_not_run)

    report = await engine._check_pre_trade_gate(_request(), time.monotonic())

    assert report is not None
    assert report.status is ExecutionStatus.BLOCKED
    assert report.message == "[RISK] gate refused"
