"""tests/unit/test_position_event_integration.py

Verify TradeExecutor records an immutable position event for every
open and close, satisfying Invariant D (position explainability from
recorded events). The record is best-effort: a failure in the event
recording does not fail the trade.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def _make_executor():
    from execution.trade_executor import TradeExecutor

    mock_broker = MagicMock()
    mock_broker.account_id = "acc-test-1"
    mock_risk = MagicMock()
    mock_tracker = MagicMock()
    mock_store = MagicMock()

    executor = TradeExecutor(
        broker=mock_broker,
        risk_manager=mock_risk,
        position_tracker=mock_tracker,
        state_store=mock_store,
    )
    return executor


def _install_fake_position_events():
    """Install a fake finance.position_events module that captures calls."""
    recorded: list[dict] = []

    class _FakeService:
        def __init__(self, session_factory=None):
            pass

        def record_event(self, **kwargs):
            recorded.append(kwargs)
            return {"event_id": "fake-event-id", **kwargs}

    mod = types.ModuleType("finance.position_events")
    mod.PositionEventService = _FakeService

    saved = sys.modules.get("finance.position_events")
    sys.modules["finance.position_events"] = mod
    return recorded, saved


def test_record_position_event_open():
    """The open path records an event with type='open' and positive qty."""
    recorded, saved_events = _install_fake_position_events()

    executor = _make_executor()

    executor._record_position_event(
        order_ref="ORD-OPEN-1",
        account_id="acc-1",
        symbol="XAUUSD",
        event_type="open",
        quantity_change=1.0,
        entry_price=2350.0,
    )

    assert len(recorded) == 1
    ev = recorded[0]
    assert ev["event_type"] == "open"
    assert ev["account_id"] == "acc-1"
    assert ev["instrument"] == "XAUUSD"
    assert ev["quantity_change"] == 1.0
    assert ev["entry_price"] == 2350.0
    assert ev["reference"] == "ORD-OPEN-1"

    if saved_events is not None:
        sys.modules["finance.position_events"] = saved_events
    else:
        del sys.modules["finance.position_events"]


def test_record_position_event_close():
    """The close path records an event with type='close' and negative qty."""
    recorded, saved_events = _install_fake_position_events()

    executor = _make_executor()

    executor._record_position_event(
        order_ref="POS-CLOSE-1",
        account_id="acc-1",
        symbol="XAUUSD",
        event_type="close",
        quantity_change=-1.0,
        entry_price=2360.0,
    )

    assert len(recorded) == 1
    ev = recorded[0]
    assert ev["event_type"] == "close"
    assert ev["quantity_change"] == -1.0
    assert ev["reference"] == "POS-CLOSE-1"

    if saved_events is not None:
        sys.modules["finance.position_events"] = saved_events
    else:
        del sys.modules["finance.position_events"]


def test_record_position_event_failure_does_not_propagate():
    """A recording failure is logged and swallowed — it does not raise."""
    saved_events = sys.modules.get("finance.position_events")

    mod = types.ModuleType("finance.position_events")

    class _FailingService:
        def __init__(self, session_factory=None):
            pass

        def record_event(self, **kwargs):
            raise RuntimeError("DB write failed")

    mod.PositionEventService = _FailingService
    sys.modules["finance.position_events"] = mod

    executor = _make_executor()

    # Must not raise
    executor._record_position_event(
        order_ref="ORD-X",
        account_id="acc-1",
        symbol="XAUUSD",
        event_type="open",
        quantity_change=1.0,
        entry_price=2350.0,
    )

    if saved_events is not None:
        sys.modules["finance.position_events"] = saved_events
    else:
        del sys.modules["finance.position_events"]
