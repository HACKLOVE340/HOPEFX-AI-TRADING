"""The compatibility API must not open a second unguarded execution route."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import trading
from api.auth import TokenPayload, get_current_user, require_role
from api.server import _register_trading_routes
from brokers.paper_trading import PaperTradingBroker
from core.account_registry import reset_account_registry
from core.app_state import app_state
from risk.manager import RiskManager


@pytest.fixture
def legacy(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("BROKER_TYPE", "paper")
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    reset_account_registry()
    shared = PaperTradingBroker(slippage_model="zero")
    shared.connected = True
    shared.update_market_price("XAUUSD", 2000)
    monkeypatch.setattr(trading, "app_state", app_state)
    monkeypatch.setattr(app_state, "broker", shared)
    monkeypatch.setattr(app_state, "risk_manager", RiskManager(initial_balance=10000))
    monkeypatch.setattr(app_state, "price_engine", None)
    monkeypatch.setattr(app_state, "db_session_factory", None)
    monkeypatch.setattr(trading, "_order_rl_cache", {})
    user = TokenPayload(sub="alice", role="trader")
    app = FastAPI()
    app.dependency_overrides[get_current_user] = lambda: user
    _register_trading_routes(
        app, SimpleNamespace(broker=shared), lambda: user, require_role("trader"), {"XAUUSD"}, 100
    )
    yield TestClient(app), shared, user
    reset_account_registry()


def test_legacy_orders_observe_kill_switch(legacy, monkeypatch):
    client, shared, _ = legacy
    monkeypatch.setattr(
        trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: True, reason="stop")
    )
    response = client.post(
        "/api/v1/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 1}
    )
    assert response.status_code == 503
    assert not shared.orders


def test_legacy_orders_cannot_trade_on_shared_paper_account(legacy, monkeypatch):
    client, shared, _ = legacy
    monkeypatch.setattr(
        trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False)
    )
    response = client.post(
        "/api/v1/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.1}
    )
    assert response.status_code == 201, response.text
    assert response.json()["filled_quantity"] == 0.1
    assert not shared.orders
    positions = client.get("/api/v1/positions").json()
    assert positions["count"] == 1
    assert client.delete("/api/v1/positions/XAUUSD").status_code == 200
    assert client.get("/api/v1/positions").json()["count"] == 0


def test_legacy_orders_preserve_real_role_guard(legacy):
    client, shared, user = legacy
    user.role = "starter"
    response = client.post(
        "/api/v1/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 1}
    )
    assert response.status_code == 403
    assert not shared.orders


def test_legacy_orders_require_authentication(legacy):
    client, shared, _ = legacy
    client.app.dependency_overrides.clear()
    response = client.post(
        "/api/v1/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 1}
    )
    assert response.status_code in (401, 403)
    assert not shared.orders


def test_legacy_orders_observe_independent_risk_halt(legacy, monkeypatch):
    from risk.manager import RiskManager

    client, shared, _ = legacy
    manager = RiskManager(initial_balance=10000)
    manager._halt = True
    manager._halt_reason = "independent risk refusal"
    monkeypatch.setattr(app_state, "risk_manager", manager)
    monkeypatch.setattr(
        trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False)
    )
    response = client.post(
        "/api/v1/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 1}
    )
    assert response.status_code == 403
    assert "independent risk refusal" in response.text
    assert not shared.orders


def test_legacy_orders_observe_live_deployment_gate(legacy, monkeypatch):
    client, shared, _ = legacy
    monkeypatch.setenv("BROKER_TYPE", "oanda")
    monkeypatch.setattr(
        trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False)
    )
    monkeypatch.setattr(trading, "_read_oos_meta", lambda: {})
    response = client.post(
        "/api/v1/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 1}
    )
    assert response.status_code == 503
    assert "Sharpe gate" in response.text
    assert not shared.orders


def test_live_gate_observes_in_memory_singleton_without_disk_state(monkeypatch):
    import kill_switch as switches
    from core.live_trading_gate import LiveTradingGate

    # A memory-only halt is valid even when its disk/Redis propagation failed.
    monkeypatch.setattr(switches.kill_switch, "_active", True)
    monkeypatch.setattr(switches.kill_switch, "_reason", "memory-only emergency stop")
    passed, reason = LiveTradingGate()._check_kill_switch()
    assert not passed
    assert "memory-only emergency stop" in reason
