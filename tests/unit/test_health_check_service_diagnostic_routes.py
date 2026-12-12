"""health_check_service: the diagnostic routes need an admin token (T0-02, owner
decision 2026-11-27), and the component checks behind them report what they saw.

``/health/detailed`` and ``/health/ledger`` expose internals (balances, component
state). ``/health`` and ``/health/ready`` stay open: orchestrators probe them without
credentials. ``/health/invariants`` is polled by ``scripts/invariant_soak.py`` without
a token, so it stays open until the owner decides.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import health_check_service as hcs
from api.auth import get_current_user


def _client(role: str | None) -> TestClient:
    app = FastAPI()
    app.include_router(hcs.health_router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(sub="u", role=role)
    return TestClient(app, raise_server_exceptions=False)


def _ok() -> hcs.ComponentStatus:
    return hcs.ComponentStatus(status="ok", latency_ms=1.0, detail="ok")


@pytest.fixture
def all_ok(monkeypatch):
    async def run():
        return {n: _ok() for n in ("redis", "database", "data_feed", "broker", "event_bus", "kill_switch", "disk")}

    monkeypatch.setattr(hcs, "_run_all_checks", run)


@pytest.mark.parametrize("path", ("/health/detailed", "/health/ledger"))
def test_diagnostic_routes_refuse_anonymous_and_non_admin_callers(path, all_ok):
    assert _client(None).get(path).status_code == 401
    assert _client("trader").get(path).status_code == 403


def test_an_admin_reads_the_detailed_report(all_ok):
    body = _client("admin").get("/health/detailed").json()
    assert body["status"] == "healthy"
    assert set(body["components"]) >= {"redis", "database", "data_feed"}


def test_an_admin_reads_the_ledger_and_an_unready_database_is_unavailable_not_zero(monkeypatch):
    import database.connection as conn

    monkeypatch.setattr(conn, "get_db_manager", lambda: None)
    body = _client("admin").get("/health/ledger").json()
    assert body["status"] == "unavailable"


def test_liveness_and_readiness_stay_open_for_probes(all_ok):
    assert _client(None).get("/health").status_code == 200
    # Readiness answers 200 or 503 from its own checks; what matters here is that
    # it never asks the probe for a token.
    assert _client(None).get("/health/ready").status_code not in (401, 403)


def test_invariants_report_and_an_unhealthy_engine_is_503(monkeypatch):
    import invariants.enforcement as enf

    monkeypatch.setattr(enf, "status", lambda: {"engine_healthy": True, "mode": "monitor"})
    assert _client(None).get("/health/invariants").status_code == 200
    monkeypatch.setattr(enf, "status", lambda: {"engine_healthy": False})
    assert _client(None).get("/health/invariants").status_code == 503


# ── component checks ─────────────────────────────────────────────────────────


@pytest.fixture
def state(monkeypatch):
    from core.app_state import app_state

    for name in ("price_engine", "multi_source_feed", "broker", "db_engine"):
        monkeypatch.setattr(app_state, name, None, raising=False)
    return app_state


def _run(coro):
    return asyncio.run(coro)


def test_data_feed_reports_each_kind_of_missing_and_freshness(state, monkeypatch):
    assert _run(hcs._check_data_feed()).detail == "Data feed not initialised"

    monkeypatch.setattr(state, "price_engine", SimpleNamespace(get_last_price=lambda s: None))
    assert _run(hcs._check_data_feed()).detail == "No tick received yet"

    monkeypatch.setattr(state, "price_engine", SimpleNamespace(get_last_price=lambda s: SimpleNamespace()))
    assert "freshness is unknown" in _run(hcs._check_data_feed()).detail

    stale = SimpleNamespace(timestamp=time.time() - 10_000)
    monkeypatch.setattr(state, "price_engine", SimpleNamespace(get_last_price=lambda s: stale))
    assert _run(hcs._check_data_feed()).status == "degraded"

    fresh = SimpleNamespace(timestamp=time.time())
    monkeypatch.setattr(state, "price_engine", SimpleNamespace(get_last_price=lambda s: fresh))
    assert _run(hcs._check_data_feed()).status == "ok"

    synthetic = SimpleNamespace(timestamp=time.time(), source="synthetic_preview")
    monkeypatch.setattr(state, "price_engine", SimpleNamespace(get_last_price=lambda s: synthetic))
    result = _run(hcs._check_data_feed())
    assert result.status == "degraded"
    assert result.detail == "Synthetic preview tick is not production feed readiness"


def test_broker_check(state, monkeypatch):
    assert _run(hcs._check_broker()).status == "degraded"

    async def info():
        return {"balance": 100.0}

    monkeypatch.setattr(state, "broker", SimpleNamespace(get_account_info=info))
    result = _run(hcs._check_broker())
    assert result.status == "ok" and result.detail == "balance=100.0"

    async def boom():
        raise RuntimeError("down")

    monkeypatch.setattr(state, "broker", SimpleNamespace(get_account_info=boom))
    assert _run(hcs._check_broker()).status == "degraded"


def test_database_without_an_engine_is_degraded(state):
    assert _run(hcs._check_database()).detail == "DB engine not initialised"


def test_kill_switch_active_is_degraded(monkeypatch):
    import kill_switch

    fake = SimpleNamespace(is_active=lambda: True, _reason="drill")
    monkeypatch.setattr(kill_switch, "kill_switch", fake)
    result = _run(hcs._check_kill_switch())
    assert result.status == "degraded" and "drill" in result.detail

    monkeypatch.setattr(kill_switch, "kill_switch", SimpleNamespace(is_active=lambda: False))
    assert _run(hcs._check_kill_switch()).detail == "inactive"


def test_disk_below_the_warning_is_degraded(monkeypatch):
    monkeypatch.setattr(hcs, "_DISK_WARN_GB", 10**9)
    assert _run(hcs._check_disk()).status == "degraded"


def test_aggregate_status_never_passes_an_unknown_critical_check():
    assert hcs._aggregate_status({}) == "unhealthy"
    ok = {n: _ok() for n in ("redis", "database", "data_feed")}
    assert hcs._aggregate_status(ok) == "healthy"
    ok["disk"] = hcs.ComponentStatus(status="degraded", latency_ms=0.0, detail="low")
    assert hcs._aggregate_status(ok) == "degraded"


def test_the_standalone_check_exits_one_when_a_critical_check_fails(monkeypatch, capsys):
    async def bad():
        return hcs.ComponentStatus(status="error", latency_ms=0.0, detail="x")

    async def good():
        return _ok()

    monkeypatch.setattr(hcs, "_check_redis", bad)
    monkeypatch.setattr(hcs, "_check_database", good)
    monkeypatch.setattr(hcs, "_check_data_feed", good)
    assert _run(hcs._standalone_check()) == 1
    monkeypatch.setattr(hcs, "_check_redis", good)
    assert _run(hcs._standalone_check()) == 0


def test_redis_and_event_bus_failures_are_reported_not_hidden(monkeypatch):
    import contextlib

    import cache.redis_pool as pool
    import core.event_bus as eb

    @contextlib.contextmanager
    def broken():
        raise ConnectionError("refused")
        yield  # pragma: no cover

    monkeypatch.setattr(pool, "borrow_client", broken)
    assert _run(hcs._check_redis()).status == "error"

    class _Bus:
        async def publish(self, *_a, **_k):
            raise RuntimeError("bus down")

    monkeypatch.setattr(eb, "bus", _Bus())
    assert _run(hcs._check_event_bus()).status == "degraded"
