"""An unmeasurable quantity cannot satisfy a durable decision binding."""

import sys
import time
import types
from types import SimpleNamespace

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest, ExecutionStatus


@pytest.mark.parametrize("recorded", [float("nan"), float("inf"), float("-inf"), "nan", "bad", True, 0, -1])
def test_nonfinite_or_invalid_recorded_quantity_cannot_authorize(monkeypatch, recorded):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    module = types.ModuleType("finance.risk_decision")
    module.risk_decision_service = SimpleNamespace(
        get_decision=lambda _id: {
            "decision": "approved",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": recorded,
            "account_id": "acct",
        },
        is_decision_valid=lambda _id: True,
    )
    monkeypatch.setitem(sys.modules, "finance.risk_decision", module)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1, decision_id="decision", account_id="acct")
    report = ExecutionEngine.__new__(ExecutionEngine)._require_durable_authorisation(request, time.monotonic())
    assert report is not None and report.status is ExecutionStatus.BLOCKED


@pytest.mark.parametrize("quantity", [float("nan"), float("inf"), True])
def test_nonfinite_or_boolean_order_quantity_cannot_authorize(monkeypatch, quantity):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    module = types.ModuleType("finance.risk_decision")
    module.risk_decision_service = SimpleNamespace(
        get_decision=lambda _id: {
            "decision": "approved",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": 1,
            "account_id": "acct",
        },
        is_decision_valid=lambda _id: True,
    )
    monkeypatch.setitem(sys.modules, "finance.risk_decision", module)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1, decision_id="decision", account_id="acct")
    # Exercise the binding check independently of construction-time validation.
    request.quantity = quantity
    report = ExecutionEngine.__new__(ExecutionEngine)._require_durable_authorisation(request, time.monotonic())
    assert report is not None and report.status is ExecutionStatus.BLOCKED


@pytest.mark.parametrize("account", ["", " ", None, False, 123])
def test_missing_or_invalid_account_cannot_authorize_a_durable_order(monkeypatch, account):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    module = types.ModuleType("finance.risk_decision")
    module.risk_decision_service = SimpleNamespace(
        get_decision=lambda _id: {
            "decision": "approved",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": 1,
            "account_id": "acct",
        },
        is_decision_valid=lambda _id: True,
    )
    monkeypatch.setitem(sys.modules, "finance.risk_decision", module)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1, decision_id="decision", account_id=account)
    report = ExecutionEngine.__new__(ExecutionEngine)._require_durable_authorisation(request, time.monotonic())
    assert report is not None and report.status is ExecutionStatus.BLOCKED
    assert "account" in report.message.lower()


@pytest.mark.parametrize("account", [None, "", " ", False, 123])
def test_missing_or_invalid_decision_account_cannot_authorize(monkeypatch, account):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    module = types.ModuleType("finance.risk_decision")
    module.risk_decision_service = SimpleNamespace(
        get_decision=lambda _id: {
            "decision": "approved",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": 1,
            "account_id": account,
        },
        is_decision_valid=lambda _id: True,
    )
    monkeypatch.setitem(sys.modules, "finance.risk_decision", module)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1, decision_id="decision", account_id="acct")
    report = ExecutionEngine.__new__(ExecutionEngine)._require_durable_authorisation(request, time.monotonic())
    assert report is not None and report.status is ExecutionStatus.BLOCKED
    assert "account" in report.message.lower()


@pytest.mark.parametrize("validity", ["true", 1, object(), None, False])
def test_decision_validity_requires_an_explicit_true(monkeypatch, validity):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    module = types.ModuleType("finance.risk_decision")
    module.risk_decision_service = SimpleNamespace(
        get_decision=lambda _id: {
            "decision": "approved",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": 1,
            "account_id": "acct",
        },
        is_decision_valid=lambda _id: validity,
    )
    monkeypatch.setitem(sys.modules, "finance.risk_decision", module)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1, decision_id="decision", account_id="acct")
    report = ExecutionEngine.__new__(ExecutionEngine)._require_durable_authorisation(request, time.monotonic())
    assert report is not None and report.status is ExecutionStatus.BLOCKED
