"""Durable order bindings must not widen tiny approvals or accept blanks."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest, ExecutionStatus

pytestmark = pytest.mark.unit


@pytest.fixture
def decision_store(monkeypatch):
    import finance.risk_decision as decision_module

    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    record = {"decision": "approved", "account_id": "acct", "symbol": "XAUUSD", "side": "BUY", "quantity": 1.0}
    service = SimpleNamespace(get_decision=lambda _: record, is_decision_valid=lambda _: True)
    monkeypatch.setattr(decision_module, "risk_decision_service", service)
    return record


def check(record, **updates):
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0, decision_id="d", account_id="acct")
    for name, value in updates.items():
        setattr(request, name, value)
    return ExecutionEngine.__new__(ExecutionEngine)._require_durable_authorisation(request, 0)


@pytest.mark.parametrize("approved,requested", [(1e-12, 5e-10), (1.0, 1.0 + 5e-10), (1.0, 1.0 - 5e-10)])
def test_nearby_but_different_quantities_cannot_share_approval(decision_store, approved, requested):
    decision_store["quantity"] = approved
    report = check(decision_store, quantity=requested)
    assert report is not None and report.status is ExecutionStatus.BLOCKED
    assert "quantity" in report.message


@pytest.mark.parametrize(
    "field,value", [("symbol", ""), ("symbol", "  "), ("symbol", 42), ("side", ""), ("side", " "), ("side", "HOLD")]
)
def test_matching_invalid_binding_is_not_valid(decision_store, field, value):
    decision_store[field] = value
    report = check(decision_store, **{field: value})
    assert report is not None and report.status is ExecutionStatus.BLOCKED
    assert field in report.message


def test_conversion_must_not_hide_extra_request_precision(decision_store):
    report = check(decision_store, quantity=Decimal("1.0000000000000000000001"))
    assert report is not None and report.status is ExecutionStatus.BLOCKED


def test_exact_valid_binding_is_still_accepted(decision_store):
    assert check(decision_store) is None
