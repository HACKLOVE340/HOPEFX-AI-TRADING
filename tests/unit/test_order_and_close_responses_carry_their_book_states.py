# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The order and close responses deliver the accounting and position states to the client.

``_record_fill`` returns ``accounting_state`` / ``accounting_error`` (did the
books record the fill?) and ``position_state`` / ``position_error`` (did the
position manager?). The single close and close-all return the accounting pair
(and close-all the unrecorded position ids). But ``POST /orders``,
``DELETE /positions/{id}`` and ``DELETE /positions`` declare ``response_model``
s -- ``OrderResponse``, ``ClosePositionResponse``, ``CloseAllResponse`` -- that
did not list those fields, and FastAPI drops undeclared keys. The client never
saw them: a fill the ledger refused, or a position the platform did not record,
reached the trader as an unqualified success. The frontend's warning for exactly
those states (``describeOrderAcknowledgement``) could never fire.

These go over HTTP through ``TestClient`` and read ``resp.json()``: calling the
handler directly bypasses ``response_model`` and would pass on the broken tree.
The real paper broker and the real order lifecycle run; gates, notifications
and the ledger writer are stubbed.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user, require_kyc, require_role

pytestmark = pytest.mark.unit

USER = "u-response-book-states"


async def _async_noop(*_a, **_k):
    return None


@pytest.fixture(autouse=True)
def _clean():
    from api import trading
    from core import idempotency
    from execution.position_manager import position_manager as _pm

    idempotency.reset_for_testing()
    trading._reset_order_rl_cache()
    _pm._positions.pop("XAUUSD", None)
    yield
    _pm._positions.pop("XAUUSD", None)
    trading._reset_order_rl_cache()
    idempotency.reset_for_testing()


@pytest.fixture
def api(monkeypatch):
    from api import trading
    from brokers.paper_trading import PaperTradingBroker

    broker = PaperTradingBroker(initial_balance=100_000.0, commission_per_lot=700_000.0, slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000.0)

    async def _resolve(_user_id):
        return SimpleNamespace(broker=broker, isolated=True)

    async def _no_gate(_gates, _gate, _fn):
        return None

    writer = SimpleNamespace(answer=("posted", None), calls=[])
    import finance.fill_posting as fp

    def _spy(**kw):
        writer.calls.append(kw)
        return writer.answer

    monkeypatch.setattr(trading, "app_state", SimpleNamespace(broker=broker, ws_manager=None))
    monkeypatch.setattr(trading, "_resolve_account", _resolve)
    monkeypatch.setattr(trading, "_run_gate", lambda gates, gate, fn: None)
    monkeypatch.setattr(trading, "_run_gate_async", _no_gate)
    monkeypatch.setattr(trading, "_apply_risk_checks", _async_noop)
    monkeypatch.setattr(trading, "_record_decision", lambda *a, **k: "dec-1")
    monkeypatch.setattr(trading, "_log_compliance", lambda *a, **k: None)
    monkeypatch.setattr(trading, "risk_decision_ledger", lambda: SimpleNamespace(link_order=lambda *a, **k: True))
    monkeypatch.setattr(fp, "record_fill_in_one_transaction", _spy)
    monkeypatch.setattr(trading, "_broadcast_fill_ws", _async_noop)
    monkeypatch.setattr(trading, "_send_fill_push", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_send_fill_email", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_increment_fill_metrics", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_notify_paper_gate_and_online_learner", lambda *a, **k: None)
    monkeypatch.setattr(trading, "_journal_write_order_intent", lambda *a, **k: None)

    app = FastAPI()
    user = TokenPayload(sub=USER, role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    app.dependency_overrides[require_kyc] = lambda: user
    app.dependency_overrides[trading._order_rate_limit_dep] = lambda: None
    app.include_router(trading.router)
    client = TestClient(app, raise_server_exceptions=False)
    return SimpleNamespace(client=client, broker=broker, writer=writer)


def _order(api, side, quantity):
    resp = api.client.post("/api/trading/orders", json={"symbol": "XAUUSD", "side": side, "quantity": quantity})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_an_opening_fill_reports_its_states_to_the_client(api):
    body = _order(api, "buy", 1.0)

    assert body["accounting_state"] == "posted"
    assert body["accounting_error"] is None
    assert body["position_state"] == "recorded"
    assert body["position_error"] is None


def test_a_fill_the_books_refused_reaches_the_client_as_unconfirmed(api):
    api.writer.answer = ("unconfirmed", "ledger unavailable")

    body = _order(api, "buy", 1.0)

    assert body["accounting_state"] == "unconfirmed"
    assert body["accounting_error"] == "ledger unavailable"


def test_a_broker_proven_close_reaches_the_client_as_closed(api):
    _order(api, "buy", 1.0)
    api.broker.update_market_price("XAUUSD", 2010.0)

    body = _order(api, "sell", 1.0)

    assert body["position_state"] == "closed", body
    assert body["position_error"] is None


def test_a_reduce_reaches_the_client_as_reduced(api):
    # Re-pinned (D4): was "unresolved ... cannot lower"; the manager now follows it.
    _order(api, "buy", 2.0)
    api.broker.update_market_price("XAUUSD", 2010.0)

    body = _order(api, "sell", 0.5)

    assert body["position_state"] == "reduced"
    assert body.get("position_error") in (None, "")


def test_a_single_close_reports_its_accounting_state(api):
    _order(api, "buy", 1.0)
    position_id = api.broker.positions["XAUUSD"].id
    api.writer.answer = ("unconfirmed", "close not posted")

    resp = api.client.delete(f"/api/trading/positions/{position_id}")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "success"
    assert body["accounting_state"] == "unconfirmed"
    assert body["accounting_error"] == "close not posted"


def test_close_all_reports_its_accounting_state_and_the_unrecorded_positions(api):
    _order(api, "buy", 1.0)
    position_id = api.broker.positions["XAUUSD"].id
    api.writer.answer = ("unconfirmed", "close not posted")

    resp = api.client.delete("/api/trading/positions")

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["closed_positions"] == 1
    assert body["accounting_state"] == "unconfirmed"
    assert body["accounting_unrecorded_positions"] == [position_id]


def test_the_models_declare_the_fields_as_optional_strings():
    """Additive and permissive: an unexpected state must never turn a FILLED
    order's response into a validation 500."""
    from api.trading import ClosePositionResponse, CloseAllResponse, OrderResponse

    for model, names in (
        (OrderResponse, ("accounting_state", "accounting_error", "position_state", "position_error")),
        (ClosePositionResponse, ("accounting_state", "accounting_error")),
        (CloseAllResponse, ("accounting_state", "accounting_unrecorded_positions")),
    ):
        for name in names:
            assert name in model.model_fields, f"{model.__name__}.{name}"
            assert model.model_fields[name].default is None
    OrderResponse(status="success", order_id="o", position_state="anything-new")
