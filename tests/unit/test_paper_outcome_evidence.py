"""Opening fills and invalid measurements cannot qualify as realised returns."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from brokers.oanda_paper_clock import OandaPaperClock
from execution.engine import ExecutionEngine
from execution.paper_runner import FillRecorder
from ml.train_advanced import SharpeProgressTracker


@pytest.fixture
def clock(tmp_path, monkeypatch):
    tracker = SharpeProgressTracker()
    monkeypatch.setattr(OandaPaperClock, "_init_sharpe_tracker", lambda self: tracker)
    clock = OandaPaperClock(tmp_path / "stamp.json")
    monkeypatch.setattr("brokers.oanda_paper_clock.get_clock", lambda: clock)
    return clock


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "metadata,price,quantity",
    [
        ({}, 2000.0, 2.0),
        ({"realised_pnl": None}, 2000.0, 2.0),
        ({"realised_pnl": float("nan")}, 2000.0, 2.0),
        ({"realised_pnl": True}, 2000.0, 2.0),
        ({"realised_pnl": 25.0}, 0.0, 2.0),
        ({"realised_pnl": 25.0}, 2000.0, float("inf")),
        ({"realised_pnl": 25.0}, -2000.0, -2.0),
    ],
)
async def test_engine_does_not_invent_return_from_missing_or_invalid_measurement(
    clock, metadata, price, quantity
):
    report = SimpleNamespace(metadata=metadata, average_price=price, filled_quantity=quantity)
    await ExecutionEngine._record_paper_clock_fill(None, SimpleNamespace(symbol="XAUUSD"), report)
    assert clock.sharpe_status()["n_trades"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("pnl,want", [(-40.0, -0.01), (0.0, 0.0), (40.0, 0.01)])
async def test_engine_preserves_explicit_realised_returns(clock, pnl, want):
    report = SimpleNamespace(
        metadata={"realised_pnl": pnl}, average_price=2000.0, filled_quantity=2.0
    )
    await ExecutionEngine._record_paper_clock_fill(None, SimpleNamespace(symbol="XAUUSD"), report)
    assert clock._sharpe_tracker._returns == [want]


def test_fill_recorder_keeps_fill_history_without_inventing_closed_trade_evidence(clock, tmp_path):
    path = Path(__file__).resolve().parents[2] / "research/pipeline/paper_trading_gate.py"
    spec = importlib.util.spec_from_file_location("isolated_paper_gate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    gate = module.PaperTradingGate(state_path=str(tmp_path / "gate.json"))
    recorder = FillRecorder()
    recorder._clock, recorder._gate = clock, gate
    fill = {
        "price": 2001.0,
        "mid": 2000.0,
        "direction": "BUY",
        "symbol": "XAUUSD",
        "units": 2.0,
        "type": "fill_confirmation",
    }
    recorder._record(fill)
    assert recorder.summary()["fills"] == [fill]
    assert gate.fill_count == 1
    assert gate._state["fills"][0]["pnl"] is None
    assert clock.sharpe_status()["n_trades"] == 0


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True])
def test_clock_rejects_invalid_returns_before_mutating_evidence(clock, value):
    with pytest.raises(ValueError):
        clock.record_fill(value, "XAUUSD")
    assert clock.sharpe_status()["n_trades"] == 0
