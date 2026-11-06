"""Readiness must refuse degraded or unmeasured critical dependencies."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import health_check_service as health

pytestmark = pytest.mark.unit


def _status(value: str) -> health.ComponentStatus:
    return health.ComponentStatus(status=value, latency_ms=1.0, detail=f"test:{value}")


def _critical_results(**overrides: str) -> dict[str, health.ComponentStatus]:
    results = {name: _status("ok") for name in health._CRITICAL_CHECKS}
    results.update({name: _status(value) for name, value in overrides.items()})
    return results


@pytest.mark.parametrize("status", ["degraded", "error", "unknown"])
@pytest.mark.parametrize("component", sorted(health._CRITICAL_CHECKS))
def test_any_non_ok_critical_component_makes_aggregate_unhealthy(component: str, status: str) -> None:
    results = _critical_results(**{component: status})

    assert health._aggregate_status(results) == "unhealthy"


def test_missing_critical_component_is_unhealthy_not_implicitly_ok() -> None:
    results = _critical_results()
    del results["data_feed"]

    assert health._aggregate_status(results) == "unhealthy"


def test_stale_feed_readiness_returns_503_with_component_evidence(monkeypatch: pytest.MonkeyPatch) -> None:
    async def check_ok() -> health.ComponentStatus:
        return _status("ok")

    async def check_stale_feed() -> health.ComponentStatus:
        return health.ComponentStatus(
            status="degraded",
            latency_ms=2.0,
            detail="Last tick 45.0s ago (threshold 30.0s)",
        )

    monkeypatch.setattr(health, "_check_redis", check_ok)
    monkeypatch.setattr(health, "_check_database", check_ok)
    monkeypatch.setattr(health, "_check_data_feed", check_stale_feed)

    app = FastAPI()
    app.include_router(health.health_router)
    response = TestClient(app).get("/health/ready")

    assert response.status_code == 503
    body = response.json()["detail"]
    assert body["status"] == "unhealthy"
    assert body["components"]["data_feed"]["status"] == "degraded"
    assert "45.0s ago" in body["components"]["data_feed"]["detail"]


def test_tick_without_timestamp_is_degraded_with_freshness_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.app_state import app_state

    source = SimpleNamespace(get_last_price=lambda _symbol: SimpleNamespace(timestamp=None))
    monkeypatch.setattr(app_state, "price_engine", source)
    monkeypatch.setattr(app_state, "multi_source_feed", None)

    result = asyncio.run(health._check_data_feed())

    assert result.status == "degraded"
    assert "freshness is unknown" in result.detail


def test_noncritical_degradation_is_reported_without_failing_readiness() -> None:
    results = _critical_results()
    results["broker"] = _status("degraded")

    assert health._aggregate_status(results) == "degraded"
