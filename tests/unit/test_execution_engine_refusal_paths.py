# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
Refusal paths of ExecutionEngine's pre-submission and pre-trade gates.

Each test pins one way an order must be blocked before it reaches the broker:
kill switch, stopped engine, live broker without LIVE_MODE_CONFIRMED, circuit
breaker open, pre-trade gate refusal, gate timeout/error, risk-manager error,
and self-trade prevention. Broker submission is spied so a refused order can
be shown to never reach it.
"""

import pytest


@pytest.fixture(autouse=True)
def _allow_clean_durable_fill_store(monkeypatch):
    from execution import unreconciled_fills

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", lambda _symbol: None)


from execution.engine import ExecutionStatus
from risk.pre_trade_gate import RiskManagerError, TradeBlockedError
from tests.unit.test_execution_engine import (  # noqa: F401 - autouse safety fixture
    _data_layer_reports_safe,
    _bounded_market_request,
    _make_broker_manager,
    _make_risk_manager,
)
from execution.engine import ExecutionEngine


@pytest.mark.asyncio
async def test_durable_unreconciled_fill_blocks_canonical_engine_submission(monkeypatch):
    from execution import unreconciled_fills

    broker = _make_broker_manager()
    engine = ExecutionEngine(broker, _make_risk_manager())
    await engine.start()

    def blocked(_symbol):
        raise unreconciled_fills.UnreconciledFillBlocked("order ord-9 unresolved")

    monkeypatch.setattr(unreconciled_fills, "ensure_symbol_unblocked", blocked)
    report = await engine._check_pre_submission_guards(_bounded_market_request(), 0.0)
    assert report is not None
    assert report.status == ExecutionStatus.BLOCKED
    assert "UNRECONCILED_FILL" in report.message
    assert "ord-9" in report.message


def _spy_broker():
    broker = _make_broker_manager()
    calls = []
    original = broker.place_order

    def _spy(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    broker.place_order = _spy
    return broker, calls


@pytest.mark.asyncio
async def test_refused_order_never_reaches_broker_when_gate_blocks(monkeypatch):
    broker, calls = _spy_broker()
    engine = ExecutionEngine(broker, _make_risk_manager())
    await engine.start()

    async def _blocked(_request):
        return "[MAX_DRAWDOWN] test refusal"

    monkeypatch.setattr(engine, "_run_pre_trade_gate", _blocked)
    report = await engine.execute(_bounded_market_request())

    assert report.status == ExecutionStatus.BLOCKED
    assert "[MAX_DRAWDOWN] test refusal" in report.message
    assert calls == []


@pytest.mark.asyncio
async def test_gate_timeout_blocks_with_gate_error(monkeypatch):
    broker, calls = _spy_broker()
    engine = ExecutionEngine(broker, _make_risk_manager())
    await engine.start()

    async def _timeout(_request):
        raise TimeoutError("gate too slow")

    monkeypatch.setattr(engine, "_run_pre_trade_gate", _timeout)
    report = await engine.execute(_bounded_market_request())

    assert report.status == ExecutionStatus.BLOCKED
    assert "[GATE_ERROR]" in report.message
    assert calls == []


@pytest.mark.asyncio
async def test_open_circuit_breaker_blocks_before_gate(monkeypatch):
    broker, calls = _spy_broker()
    engine = ExecutionEngine(broker, _make_risk_manager())
    await engine.start()

    async def _open():
        raise RuntimeError("engine breaker open")

    gate_called = []

    async def _gate(_request):
        gate_called.append(True)

    monkeypatch.setattr(engine._circuit_breaker, "check", _open)
    monkeypatch.setattr(engine, "_run_pre_trade_gate", _gate)
    report = await engine.execute(_bounded_market_request())

    assert report.status == ExecutionStatus.BLOCKED
    assert "[CIRCUIT_BREAKER]" in report.message
    assert gate_called == []
    assert calls == []


@pytest.mark.asyncio
async def test_run_pre_trade_gate_maps_trade_blocked_to_reason_code(monkeypatch):
    engine = ExecutionEngine(_make_broker_manager(), _make_risk_manager())

    def _refuse(self, _order):
        raise TradeBlockedError("CURRENCY_EXPOSURE", "base group over 40%")

    monkeypatch.setattr("risk.pre_trade_gate.PreTradeGate.check", _refuse)
    reason = await engine._run_pre_trade_gate(_bounded_market_request())

    assert reason == "[CURRENCY_EXPOSURE] base group over 40%"


@pytest.mark.asyncio
async def test_run_pre_trade_gate_treats_risk_manager_error_as_refusal(monkeypatch):
    engine = ExecutionEngine(_make_broker_manager(), _make_risk_manager())

    def _broken(self, _order):
        raise RiskManagerError("risk state unreadable")

    monkeypatch.setattr("risk.pre_trade_gate.PreTradeGate.check", _broken)
    reason = await engine._run_pre_trade_gate(_bounded_market_request())

    assert reason is not None
    assert reason.startswith("[RISK_MANAGER_ERROR]")


@pytest.mark.asyncio
async def test_run_pre_trade_gate_passes_when_all_checks_pass(monkeypatch):
    engine = ExecutionEngine(_make_broker_manager(), _make_risk_manager())

    def _ok(self, _order):
        return None

    monkeypatch.setattr("risk.pre_trade_gate.PreTradeGate.check", _ok)
    assert await engine._run_pre_trade_gate(_bounded_market_request()) is None


@pytest.mark.asyncio
async def test_self_trade_refusal_blocks_after_gate_passes(monkeypatch):
    broker, calls = _spy_broker()
    engine = ExecutionEngine(broker, _make_risk_manager())
    await engine.start()

    async def _pass(_request):
        return None

    monkeypatch.setattr(engine, "_run_pre_trade_gate", _pass)
    monkeypatch.setattr(engine, "_check_self_trade", lambda _r: "[SELF_TRADE] crosses own order")
    report = await engine.execute(_bounded_market_request())

    assert report.status == ExecutionStatus.BLOCKED
    assert "[SELF_TRADE]" in report.message
    assert calls == []


@pytest.mark.asyncio
async def test_live_broker_without_confirmation_is_refused(monkeypatch):
    monkeypatch.delenv("LIVE_MODE_CONFIRMED", raising=False)
    broker, calls = _spy_broker()
    engine = ExecutionEngine(broker, _make_risk_manager())
    await engine.start()
    monkeypatch.setattr(engine, "_is_live_broker", lambda: True)

    report = await engine.execute(_bounded_market_request())

    assert report.status == ExecutionStatus.BLOCKED
    assert "LIVE_MODE_NOT_CONFIRMED" in report.message
    assert calls == []


@pytest.mark.asyncio
async def test_submission_guard_reports_kill_switch_reason():
    class _Kill:
        _reason = "operator halt"

        def is_active(self):
            return True

    engine = ExecutionEngine(_make_broker_manager(), _make_risk_manager(), kill_switch=_Kill())
    await engine.start()
    import time

    report = await engine._check_pre_submission_guards(_bounded_market_request(), time.perf_counter())

    assert report is not None
    assert "[KILL_SWITCH] operator halt" in report.message


@pytest.mark.asyncio
async def test_submission_guard_passes_clean_state():
    engine = ExecutionEngine(_make_broker_manager(), _make_risk_manager())
    await engine.start()
    import time

    assert await engine._check_pre_submission_guards(_bounded_market_request(), time.perf_counter()) is None
