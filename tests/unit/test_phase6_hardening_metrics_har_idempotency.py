"""Tests for Phase 6 hardening: SERVICE_METRICS_TOKEN, HARShadowMonitor, and Idempotency-Key."""

from __future__ import annotations

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api.idempotency import IdempotencyStore, require_idempotency_key
from risk.har_shadow_monitor import HARShadowMonitor, vol_targeting_enabled


def test_har_shadow_monitor_tracks_mae_rmse_and_keeps_vol_targeting_off_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RISK_VOL_TARGETING_ENABLED", raising=False)
    assert vol_targeting_enabled() is False

    mon = HARShadowMonitor(max_records=10)
    empty = mon.summary()
    assert empty["measured"] is False
    assert empty["mae"] is None

    mon.record("xauusd", forecast_vol=0.14, realized_vol=0.12)
    mon.record("XAUUSD", forecast_vol=0.18, realized_vol=0.14)
    snap = mon.summary(symbol="XAUUSD")
    assert snap["measured"] is True
    assert snap["paired_records"] == 2
    assert snap["mae"] == pytest.approx(0.03, abs=1e-6)
    assert snap["rmse"] > 0

    with pytest.raises(ValueError):
        mon.record("XAUUSD", forecast_vol=-0.1)


def test_idempotency_store_and_header_dependency() -> None:
    store = IdempotencyStore(ttl_s=60.0)
    assert store.get("orders:u1", "key-1") == (False, None)
    store.put("orders:u1", "key-1", {"order_id": "ord-99"})
    assert store.get("orders:u1", "key-1") == (True, {"order_id": "ord-99"})

    app = FastAPI()

    @app.post("/order")
    async def _order(idem_key: str = Depends(require_idempotency_key)) -> dict[str, str]:
        return {"key": idem_key}

    with TestClient(app) as client:
        assert client.post("/order").status_code == 400
        ok = client.post("/order", headers={"Idempotency-Key": "req-abc-123"})
        assert ok.status_code == 200
        assert ok.json() == {"key": "req-abc-123"}


def test_service_metrics_token_protects_metrics_and_invariants_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.server import _register_probe_routes

    app = FastAPI()
    _register_probe_routes(app, trading_app=None, health_checker=None)

    monkeypatch.setenv("SERVICE_METRICS_TOKEN", "svc-secret-token-123")
    with TestClient(app) as client:
        assert client.get("/metrics").status_code == 401
        assert client.get("/health/invariants").status_code == 401

        ok_header = client.get("/metrics", headers={"X-Service-Token": "svc-secret-token-123"})
        assert ok_header.status_code == 200

        ok_bearer = client.get("/metrics", headers={"Authorization": "Bearer svc-secret-token-123"})
        assert ok_bearer.status_code == 200
