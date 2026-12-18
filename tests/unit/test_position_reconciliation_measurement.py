"""Reconciliation must not turn unmeasured positions into flat positions."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ai.departments.markets_execution import sync_positions


def _read(remote, local):
    return sync_positions(
        broker=SimpleNamespace(get_positions=lambda: remote),
        position_tracker=SimpleNamespace(get_all_positions=lambda: local),
    )


def test_missing_tracker_refuses_without_calling_broker():
    broker = SimpleNamespace(get_positions=Mock(return_value=[]))
    result = sync_positions(broker=broker)
    assert result == {"available": False, "reason": "position_tracker_unavailable"}
    broker.get_positions.assert_not_called()


@pytest.mark.parametrize(
    "bad",
    [
        None,
        False,
        "",
        {},
        [None],
        [{"symbol": "XAUUSD"}],
        [{"symbol": "XAUUSD", "quantity": "broken", "side": "buy"}],
        [{"symbol": "XAUUSD", "quantity": float("nan"), "side": "buy"}],
        [{"symbol": "XAUUSD", "quantity": float("inf"), "side": "buy"}],
        [{"symbol": "XAUUSD", "quantity": True, "side": "buy"}],
        [{"symbol": "XAUUSD", "quantity": 1}],
        [{"symbol": "XAUUSD", "net_units": 1, "side": "short"}],
        [{"quantity": 1, "side": "buy"}],
    ],
)
def test_unmeasured_broker_snapshot_never_reports_agreement(bad):
    result = _read(bad, [])
    assert result["available"] is False
    assert "in_agreement" not in result
    assert "only_local" not in result


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [None],
        [{"symbol": "XAUUSD", "quantity": 1}],
        [{"symbol": "XAUUSD", "quantity": float("nan"), "side": "buy"}],
    ],
)
def test_unmeasured_local_snapshot_never_reports_agreement(bad):
    result = _read([], bad)
    assert result["available"] is False
    assert "in_agreement" not in result
    assert "only_at_broker" not in result


def test_empty_measured_snapshots_are_distinct_from_unavailable():
    result = _read([], {})
    assert result["available"] is True
    assert result["matching_reported_net_quantities"] == 0
    assert result["comparison"] == "reported_signed_net_quantity_by_symbol"
    assert result["unit_compatibility"] == "unverified"
    assert "in_agreement" not in result


def test_opposite_sides_are_not_equal_and_matching_shorts_are_equal():
    local = [SimpleNamespace(symbol="XAUUSD", quantity=2, side="long")]
    remote = [SimpleNamespace(symbol="XAUUSD", quantity=2, side="short")]
    result = _read(remote, local)
    assert result["quantity_mismatch"] == {"XAUUSD": {"local": 2, "broker": -2}}
    assert result["matching_reported_net_quantities"] == 0
    local[0].side = "short"
    result = _read(remote, local)
    assert result["matching_reported_net_quantities"] == 1
    assert result["quantity_mismatch"] == {}


def test_supported_oanda_ibkr_and_keyed_tracker_positions():
    remote = [{"instrument": "XAUUSD", "net_units": -2}, {"symbol": "EURUSD", "position": 3}]
    local = {
        "XAUUSD": SimpleNamespace(symbol="XAUUSD", side="sell", quantity=2),
        "EURUSD": SimpleNamespace(symbol="EURUSD", side="buy", quantity=3),
    }
    result = _read(remote, local)
    assert result["available"] is True
    assert result["matching_reported_net_quantities"] == 2
    assert result["quantity_mismatch"] == {}
