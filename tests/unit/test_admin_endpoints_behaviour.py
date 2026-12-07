"""Admin API behaviour: user management, audit export, overview, persistence reporting.

``api/admin.py`` is the operator surface. These tests exercise it through the real
router with a superadmin JWT, against a shared in-memory SQLite database that holds
the real ``User`` and ``AuditLogEntry`` tables. Redis, the mail transport and the
kill switch are replaced, so nothing outside the process is touched.

The central guarantee: banning a user through the admin API must change the SQL row
that login reads (``auth/service.py`` refuses any status other than ``active``).
"""

from __future__ import annotations

import csv
import importlib
import io
import os
import time
import types
from datetime import datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# The import below is also how the coverage gate maps this file to api/admin.py.
import api.admin as adm


# The app the module-scoped ``client`` is bound to. Other tests can replace the
# ``app`` module, so patches must reach the app that actually serves the request.
_APP_UNDER_TEST: list = []


def _admin_namespaces() -> list[dict]:
    """Every distinct namespace the running app serves ``api.admin`` handlers from.

    Other tests can purge or reload ``api.admin``, so the module imported at the top
    of this file is not necessarily the one the router calls, and the app may hold
    more than one copy. Patching every served namespace makes each patch reach the
    code under test, whichever copy answers the request.
    """
    if _APP_UNDER_TEST:
        app = _APP_UNDER_TEST[0]
    else:
        from app import app

    assert adm.router.prefix == "/api/admin"
    seen: dict[int, dict] = {}
    for route in app.routes:
        endpoint = getattr(route, "endpoint", None)
        if getattr(endpoint, "__module__", "") == "api.admin":
            seen[id(endpoint.__globals__)] = endpoint.__globals__
    assert seen, "api.admin handlers are not mounted"
    return list(seen.values())


def _set_admin(monkeypatch, name: str, value) -> None:
    for namespace in _admin_namespaces():
        if name in namespace:
            monkeypatch.setitem(namespace, name, value)


def _app_state_module():
    """``core.app_state`` the module, not the AppState object the package re-exports."""
    return importlib.import_module("core.app_state")


@pytest.fixture(scope="module")
def engine():
    from database.models import AuditLogEntry
    from database.user_models import User

    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(eng)
    AuditLogEntry.__table__.create(eng)
    return eng


@pytest.fixture()
def db(engine, monkeypatch):
    """Fresh tables per test; SessionLocal points at the same in-memory database."""
    import database.connection as dbc
    from database.models import AuditLogEntry
    from database.user_models import User

    with engine.begin() as conn:
        conn.execute(User.__table__.delete())
        conn.execute(AuditLogEntry.__table__.delete())
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(dbc, "SessionLocal", factory)
    return factory


@pytest.fixture(scope="module")
def client():
    from app import app

    _APP_UNDER_TEST[:] = [app]
    return TestClient(app, raise_server_exceptions=False)


def _token(sub: str, role: str) -> dict[str, str]:
    payload = {
        "sub": sub,
        "role": role,
        "type": "access",
        "two_factor_verified": True,
        "exp": int(time.time()) + 3600,
    }
    return {"Authorization": "Bearer " + jwt.encode(payload, os.environ["SECURITY_JWT_SECRET"], algorithm="HS256")}


@pytest.fixture()
def su():
    return _token("root-admin", "superadmin")


@pytest.fixture()
def admin_hdr():
    return _token("ops-admin", "admin")


def _add_user(factory, **kw):
    from database.user_models import User

    fields = dict(
        email="a@example.com",
        username="alice",
        hashed_password="x",
        role="trader",
        status="active",
        plan="free",
        created_at=datetime.utcnow(),
    )
    fields.update(kw)
    s = factory()
    try:
        u = User(**fields)
        s.add(u)
        s.commit()
        return u.id
    finally:
        s.close()


def _status_of(factory, user_id):
    from database.user_models import User

    s = factory()
    try:
        return s.query(User).filter_by(id=user_id).one().status
    finally:
        s.close()


# ── the ban must reach the row login checks ──────────────────────────────────


def test_ban_sets_the_sql_status_that_login_refuses(client, db, su) -> None:
    uid = _add_user(db)
    r = client.post(f"/api/v1/admin/users/{uid}/ban", json={"reason": "fraud"}, headers=su)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "user_id": uid, "status": "banned"}
    status = _status_of(db, uid)
    assert status == "banned"
    assert status != "active", "login refuses any non-active status; the ban must set one"


def test_unban_restores_active(client, db, su) -> None:
    uid = _add_user(db, status="banned")
    r = client.post(f"/api/v1/admin/users/{uid}/unban", headers=su)
    assert r.status_code == 200
    assert _status_of(db, uid) == "active"


def test_an_admin_cannot_ban_a_superadmin(client, db, admin_hdr) -> None:
    uid = _add_user(db, username="boss", email="boss@example.com", role="superadmin")
    r = client.post(f"/api/v1/admin/users/{uid}/ban", json={}, headers=admin_hdr)
    assert r.status_code == 403
    assert _status_of(db, uid) == "active"


def test_an_admin_cannot_ban_a_fellow_admin(client, db, admin_hdr) -> None:
    uid = _add_user(db, username="peer", email="peer@example.com", role="admin")
    r = client.post(f"/api/v1/admin/users/{uid}/ban", json={}, headers=admin_hdr)
    assert r.status_code == 403  # a peer is not strictly below the caller
    assert _status_of(db, uid) == "active"


def test_a_superadmin_cannot_ban_another_superadmin_either(client, db, su) -> None:
    uid = _add_user(db, username="other", email="other@example.com", role="superadmin")
    r = client.post(f"/api/v1/admin/users/{uid}/ban", json={}, headers=su)
    assert r.status_code == 403
    assert _status_of(db, uid) == "active"


def test_a_superadmin_can_ban_an_admin(client, db, su) -> None:
    uid = _add_user(db, username="adm", email="adm@example.com", role="admin")
    assert client.post(f"/api/v1/admin/users/{uid}/ban", json={}, headers=su).status_code == 200
    assert _status_of(db, uid) == "banned"


def test_nobody_can_ban_their_own_account(client, db, su) -> None:
    uid = _add_user(db, username="self", email="self@example.com")
    r = client.post(f"/api/v1/admin/users/{uid}/ban", json={}, headers=_token(uid, "superadmin"))
    assert r.status_code == 400
    assert _status_of(db, uid) == "active"


def test_banning_an_unknown_user_is_404(client, db, su) -> None:
    r = client.post("/api/v1/admin/users/no-such-id/ban", json={}, headers=su)
    assert r.status_code == 404


def test_a_ban_reason_is_recorded_in_the_activity_log(client, db, su) -> None:
    uid = _add_user(db, username="rs", email="rs@example.com")
    client.post(f"/api/v1/admin/users/{uid}/ban", json={"reason": "chargeback"}, headers=su)
    msgs = [e["message"] for e in _admin_namespaces()[0]["activity_log"]]
    assert any(uid in m and "chargeback" in m and "banned" in m for m in msgs)


# ── user listing, lookup and update ──────────────────────────────────────────


def test_list_users_filters_and_paginates_the_sql_table(client, db, su) -> None:
    _add_user(db, username="bob", email="bob@example.com", role="trader", status="active")
    _add_user(db, username="carol", email="carol@example.com", role="trader", status="banned")
    _add_user(db, username="dave", email="dave@example.com", role="admin", status="active")

    all_users = client.get("/api/v1/admin/users?limit=2&page=1", headers=su).json()
    assert all_users["total"] == 3 and len(all_users["users"]) == 2
    assert {"user_id", "email", "username", "role", "status", "plan", "created_at"} <= set(all_users["users"][0])

    banned = client.get("/api/v1/admin/users?status=banned", headers=su).json()
    assert [u["username"] for u in banned["users"]] == ["carol"]

    admins = client.get("/api/v1/admin/users?role=admin", headers=su).json()
    assert [u["username"] for u in admins["users"]] == ["dave"]

    search = client.get("/api/v1/admin/users?search=BOB", headers=su).json()
    assert [u["username"] for u in search["users"]] == ["bob"]


def test_get_user_returns_the_row_or_404(client, db, su) -> None:
    uid = _add_user(db, username="eve", email="eve@example.com")
    ok = client.get(f"/api/v1/admin/users/{uid}", headers=su)
    assert ok.status_code == 200 and ok.json()["email"] == "eve@example.com"
    assert client.get("/api/v1/admin/users/missing", headers=su).status_code == 404


def test_patch_rejects_bad_role_status_and_email(client, db, su) -> None:
    uid = _add_user(db, username="fay", email="fay@example.com")
    assert client.patch(f"/api/v1/admin/users/{uid}", json={"role": "wizard"}, headers=su).status_code == 400
    assert client.patch(f"/api/v1/admin/users/{uid}", json={"status": "gone"}, headers=su).status_code == 400
    assert client.patch(f"/api/v1/admin/users/{uid}", json={"email": "nope"}, headers=su).status_code == 400


def test_patch_applies_a_permitted_role_change(client, db, su) -> None:
    from database.user_models import User

    uid = _add_user(db, username="gil", email="gil@example.com")
    r = client.patch(f"/api/v1/admin/users/{uid}", json={"role": "admin", "plan": "pro"}, headers=su)
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == {"role": "admin", "plan": "pro"}
    s = db()
    try:
        row = s.query(User).filter_by(id=uid).one()
        assert (row.role, row.plan) == ("admin", "pro")
    finally:
        s.close()


def test_an_admin_cannot_grant_superadmin_or_touch_a_superadmin(client, db, admin_hdr) -> None:
    uid = _add_user(db, username="hal", email="hal@example.com")
    r = client.patch(f"/api/v1/admin/users/{uid}", json={"role": "superadmin"}, headers=admin_hdr)
    assert r.status_code == 403
    boss = _add_user(db, username="ivy", email="ivy@example.com", role="superadmin")
    r2 = client.patch(f"/api/v1/admin/users/{boss}", json={"plan": "x"}, headers=admin_hdr)
    assert r2.status_code == 403


# ── audit export reads the real audit table ──────────────────────────────────


def _seed_audit(factory, n: int) -> None:
    from database.models import AuditLogEntry

    s = factory()
    try:
        for i in range(n):
            s.add(
                AuditLogEntry(
                    sequence_number=i + 1,
                    timestamp=datetime.utcnow() - timedelta(minutes=i),
                    created_at=datetime.utcnow() - timedelta(minutes=i),
                    level="INFO",
                    category="SYSTEM",
                    actor="system",
                    action=f"action {i}",
                    hash_chain=f"{i:064d}",
                    event_type="login_failed" if i % 2 else "user_banned",
                    user_id=f"u{i}",
                    detail=f"event {i}",
                    ip_address="10.0.0.1",
                )
            )
        s.commit()
    finally:
        s.close()


def test_audit_export_contains_the_audit_table_rows(client, db, su) -> None:
    _seed_audit(db, 3)
    r = client.get("/api/v1/admin/audit-log/export?limit=10", headers=su)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 3, "the export read nothing: the defect was an empty file"
    assert {row["event_type"] for row in rows} <= {"user_banned", "login_failed"}
    assert all(row["ip_address"] == "10.0.0.1" for row in rows)


def test_audit_export_honours_its_limit(client, db, su) -> None:
    _seed_audit(db, 5)
    rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/admin/audit-log/export?limit=2", headers=su).text)))
    assert len(rows) == 2


def test_paginated_audit_log_filters_by_event_type(client, db, su) -> None:
    _seed_audit(db, 4)
    body = client.get("/api/v1/admin/audit-log?event_type=user_banned&limit=50", headers=su).json()
    assert body["total"] == 2
    assert all(e["event_type"] == "user_banned" for e in body["events"])


# ── overview: measured values are numbers, unmeasured ones are not invented ──


def test_overview_counts_users_from_the_sql_table(client, db, su, monkeypatch) -> None:
    _add_user(db, username="j1", email="j1@example.com", last_login_at=datetime.utcnow())
    _add_user(db, username="j2", email="j2@example.com", last_login_at=datetime.utcnow() - timedelta(days=3))
    _add_user(db, username="j3", email="j3@example.com")
    _set_admin(monkeypatch, "app_state", None)
    body = client.get("/api/v1/admin/overview", headers=su).json()
    assert body["total_users"] == 3
    assert body["active_users_24h"] == 1
    assert body["platform_uptime_pct"] is None, "no availability probe exists; it must not be reported"
    # 2026-12-07: every figure this endpoint did not measure is None and named,
    # including the engine figures (no shared engine here) and ML accuracy.
    assert {"pending_withdrawals", "flagged_accounts", "ws_connections"} <= set(body["unmeasured"])
    assert {"total_trades_today", "open_positions", "ml_model_accuracy"} <= set(body["unmeasured"])
    assert "total_users" not in body["unmeasured"]


# ── persistence and delivery are reported, not assumed ───────────────────────


class _FakeRedis:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.sets: dict[str, str] = {}
        self.published: list[tuple[str, str]] = []
        self.pushed: list[str] = []

    def _check(self):
        if self.fail:
            raise ConnectionError("redis down")

    def set(self, key, value):
        self._check()
        self.sets[key] = value

    def lpush(self, key, value):
        self._check()
        self.pushed.append(value)

    def ltrim(self, *a):
        self._check()

    def publish(self, channel, value):
        self._check()
        self.published.append((channel, value))


@pytest.fixture()
def fake_redis(monkeypatch):
    import redis

    box: dict = {"client": _FakeRedis()}
    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(lambda *a, **k: box["client"]))
    return box


def test_maintenance_reports_when_other_pods_cannot_see_it(client, su, fake_redis, monkeypatch) -> None:
    import core.config_store as cs

    monkeypatch.setattr(cs.config_store, "set", lambda *a, **k: True, raising=False)
    fake_redis["client"] = _FakeRedis(fail=True)
    body = client.post("/api/v1/admin/maintenance", json={"enabled": True, "message": "deploy"}, headers=su).json()
    assert body["propagated"] is False
    assert body["persisted"] is True
    assert body["maintenance_mode"] is True


def test_maintenance_propagates_to_redis_when_available(client, su, fake_redis, monkeypatch) -> None:
    import core.config_store as cs

    monkeypatch.setattr(cs.config_store, "set", lambda *a, **k: True, raising=False)
    fake_redis["client"] = _FakeRedis()
    body = client.post("/api/v1/admin/maintenance", json={"enabled": False}, headers=su).json()
    assert body["propagated"] is True and body["ok"] is True
    assert "platform:maintenance" in fake_redis["client"].sets


def test_broadcast_reports_delivery_failure(client, su, fake_redis) -> None:
    fake_redis["client"] = _FakeRedis(fail=True)
    body = client.post("/api/v1/admin/broadcast", json={"title": "Hi", "body": "x"}, headers=su).json()
    assert body["delivered"] is False and body["ok"] is False
    assert body["message_id"]


def test_broadcast_publishes_when_redis_is_up(client, su, fake_redis) -> None:
    fake_redis["client"] = _FakeRedis()
    body = client.post("/api/v1/admin/broadcast", json={"title": "Hi", "type": "warning"}, headers=su).json()
    assert body["delivered"] is True
    assert fake_redis["client"].published and fake_redis["client"].published[0][0] == "platform:broadcast"


def test_broadcast_requires_a_title(client, su) -> None:
    assert client.post("/api/v1/admin/broadcast", json={"body": "x"}, headers=su).status_code == 400


def test_system_settings_report_a_refused_write_as_failure(client, su, monkeypatch) -> None:
    import core.config_store as cs

    monkeypatch.setattr(cs.config_store, "set", lambda *a, **k: False, raising=False)
    body = client.post("/api/v1/admin/settings/system", json={"log_level": "DEBUG"}, headers=su).json()
    assert body["ok"] is False and body["persisted"] is False
    assert body["updated"] == {"log_level": "DEBUG"}


def test_system_settings_ignore_unknown_keys(client, su, monkeypatch) -> None:
    import core.config_store as cs

    monkeypatch.setattr(cs.config_store, "set", lambda *a, **k: True, raising=False)
    body = client.post("/api/v1/admin/settings/system", json={"not_a_setting": 1, "debug_mode": True}, headers=su)
    assert body.json()["updated"] == {"debug_mode": True}


def test_system_settings_read_back_defaults(client, su, monkeypatch) -> None:
    import core.config_store as cs

    monkeypatch.setattr(cs.config_store, "get", lambda *a, **k: None, raising=False)
    body = client.get("/api/v1/admin/settings/system", headers=su).json()
    assert body["maintenance_mode"] is False and body["enable_live_trading"] is False


def test_maintenance_read_returns_the_stored_state(client, su, monkeypatch) -> None:
    import core.config_store as cs

    monkeypatch.setattr(cs.config_store, "get", lambda *a, **k: {"maintenance_mode": True, "maintenance_message": "x"})
    assert client.get("/api/v1/admin/maintenance", headers=su).json()["maintenance_mode"] is True


# ── KYC ──────────────────────────────────────────────────────────────────────


@pytest.fixture()
def kyc_state(db, monkeypatch):
    cas = _app_state_module()
    state = types.SimpleNamespace(db_session_factory=db)
    monkeypatch.setattr(cas, "app_state", state)
    return state


def test_kyc_pending_lists_only_submitted_records(client, db, su, kyc_state) -> None:
    _add_user(db, username="p1", email="p1@example.com", kyc_status="pending")
    _add_user(db, username="p2", email="p2@example.com", kyc_status="approved")
    body = client.get("/api/v1/admin/kyc/pending", headers=su).json()
    assert body["count"] == 1 and body["users"][0]["kyc_status"] == "pending"


def test_kyc_decide_approve_updates_the_row_and_notifies(client, db, su, kyc_state, monkeypatch) -> None:
    import core.email_service as es

    sent: list[str] = []
    monkeypatch.setattr(es, "_send", lambda to, subject, html, text: sent.append(to) or True)
    uid = _add_user(db, username="k1", email="k1@example.com", kyc_status="pending")
    r = client.post("/api/v1/admin/kyc/decide", json={"user_id": uid, "action": "approve"}, headers=su)
    assert r.status_code == 200, r.text
    assert r.json()["kyc_status"] == "approved"
    assert sent == ["k1@example.com"]
    got = client.get(f"/api/v1/admin/kyc/{uid}", headers=su).json()
    assert got["kyc_status"] == "approved" and got["email"] == "k1@example.com"


def test_kyc_decide_rejects_unknown_actions_and_users(client, db, su, kyc_state) -> None:
    uid = _add_user(db, username="k2", email="k2@example.com")
    assert (
        client.post("/api/v1/admin/kyc/decide", json={"user_id": uid, "action": "maybe"}, headers=su).status_code == 400
    )
    r = client.post("/api/v1/admin/kyc/decide", json={"user_id": "nope", "action": "reject"}, headers=su)
    assert r.status_code == 404


def test_kyc_routes_report_503_without_a_database(client, su, monkeypatch) -> None:
    cas = _app_state_module()
    monkeypatch.setattr(cas, "app_state", None)
    assert client.get("/api/v1/admin/kyc/pending", headers=su).status_code == 503


def test_kyc_status_for_an_unknown_user_is_404(client, su, kyc_state) -> None:
    assert client.get("/api/v1/admin/kyc/nobody", headers=su).status_code == 404


# ── password reset is caused, never performed ────────────────────────────────


def test_reset_password_sends_to_the_registered_address(client, db, su, kyc_state, monkeypatch) -> None:
    import auth.password_reset as pr

    uid = _add_user(db, username="r1", email="r1@example.com")
    sent: list[str] = []
    monkeypatch.setattr(pr, "send_password_reset_for_email", lambda email: sent.append(email) or True)
    body = client.post(f"/api/v1/admin/users/{uid}/reset-password", headers=su).json()
    assert body["ok"] is True and sent == ["r1@example.com"]
    assert "token" not in body, "an admin must not receive the reset token"


def test_reset_password_for_an_unknown_user_reports_failure(client, su, kyc_state) -> None:
    body = client.post("/api/v1/admin/users/ghost/reset-password", headers=su).json()
    assert body["ok"] is False


# ── admin status, risk settings, kill switch ─────────────────────────────────


def test_admin_status_503_when_the_app_is_not_initialised(client, su, monkeypatch) -> None:
    _set_admin(monkeypatch, "app_state", None)
    assert client.get("/api/v1/admin/status", headers=su).status_code == 503


def test_admin_status_reports_each_component(client, su, monkeypatch) -> None:
    state = types.SimpleNamespace(
        config=object(),
        db_engine=object(),
        cache=None,
        broker=object(),
        risk_manager=object(),
        strategy_brain=None,
        brain=None,
        hourly_trainer=None,
        nuclear_streamer=None,
        price_engine=None,
        data_engine=None,
    )
    _set_admin(monkeypatch, "app_state", state)
    comps = client.get("/api/v1/admin/status", headers=su).json()["components"]
    assert comps["config"] is True and comps["database"] is True and comps["cache"] is False
    assert comps["broker"] is True and comps["risk_manager"] is True and comps["brain"] is False


def test_pause_and_resume_drive_the_kill_switch(client, su, monkeypatch) -> None:
    import kill_switch as ks

    calls: list[tuple] = []

    class _KS:
        def activate(self, reason):
            calls.append(("activate", reason))

        def deactivate(self, token):
            calls.append(("deactivate", token))

    monkeypatch.setattr(ks, "get_kill_switch", lambda: _KS())
    monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", "tok")
    assert client.post("/api/v1/admin/pause", headers=su).json() == {"status": "paused"}
    assert client.post("/api/v1/admin/resume", headers=su).json() == {"status": "resumed"}
    assert calls[0][0] == "activate" and calls[1] == ("deactivate", "tok")


def test_resume_reports_503_when_the_kill_switch_refuses(client, su, monkeypatch) -> None:
    import kill_switch as ks

    class _KS:
        def deactivate(self, token):
            raise PermissionError("token missing")

    monkeypatch.setattr(ks, "get_kill_switch", lambda: _KS())
    assert client.post("/api/v1/admin/resume", headers=su).status_code == 503


def test_alerts_include_the_kill_switch_when_active(client, su, monkeypatch) -> None:
    import kill_switch as ks

    monkeypatch.setattr(ks, "get_kill_switch", lambda: types.SimpleNamespace(is_active=lambda: True))
    _set_admin(monkeypatch, "app_state", None)
    body = client.get("/api/v1/admin/alerts", headers=su).json()
    assert any(a["id"] == "kill-switch-active" for a in body["alerts"])


def test_risk_settings_503_without_a_risk_manager(client, su, monkeypatch) -> None:
    _set_admin(monkeypatch, "app_state", None)
    assert client.post("/api/v1/admin/risk-settings", json={"max_drawdown": 0.1}, headers=su).status_code == 503


class _RiskMgr:
    def __init__(self, halted: bool = False, daily_pnl: float = -12.5) -> None:
        self.config = types.SimpleNamespace(max_drawdown=0.1, max_open_positions=4)
        self._halted = halted
        self._pnl = daily_pnl

    def get_status(self) -> dict:
        return {
            "trading_halted": self._halted,
            "halt_reason": "daily loss" if self._halted else None,
            "daily_pnl": self._pnl,
            "drawdown_pct": 2.0,
            "kill_switch_active": False,
            "balance": 10_000.0,
        }


def _enforced_cfg() -> types.SimpleNamespace:
    # Field names mirror RiskConfig: the *_pct fields are what decisions are checked against.
    return types.SimpleNamespace(
        max_drawdown=0.2,
        max_drawdown_pct=0.1,
        max_daily_loss_pct=0.05,
        daily_loss_limit_pct=0.05,
        max_position_size_pct=0.02,
        max_open_positions=4,
    )


def test_risk_settings_push_known_keys_to_the_live_manager(client, su, monkeypatch) -> None:
    # update_risk_settings also writes a module-level cache; give this test its own,
    # or the test values leak into every later settings save in the process.
    _set_admin(monkeypatch, "_risk_settings", {})
    cfg = _enforced_cfg()
    _set_admin(monkeypatch, "app_state", types.SimpleNamespace(risk_manager=types.SimpleNamespace(config=cfg)))
    _set_admin(monkeypatch, "_save_risk_settings", lambda *a, **k: True)
    body = client.post(
        "/api/v1/admin/risk-settings",
        json={"max_drawdown": 5.0, "max_daily_loss": 2.0, "max_risk_per_trade": 1.0},
        headers=su,
    ).json()
    assert body["status"] == "success"
    # The enforced fields change, not only the alias (the defect this guards against).
    assert cfg.max_drawdown_pct == pytest.approx(0.05)
    assert cfg.max_daily_loss_pct == pytest.approx(0.02)
    assert cfg.daily_loss_limit_pct == pytest.approx(0.02)
    assert cfg.max_position_size_pct == pytest.approx(0.01)


def test_risk_settings_rejects_unknown_keys_and_applies_nothing(client, su, monkeypatch) -> None:
    _set_admin(monkeypatch, "_risk_settings", {})
    cfg = _enforced_cfg()
    saved: list = []
    _set_admin(monkeypatch, "app_state", types.SimpleNamespace(risk_manager=types.SimpleNamespace(config=cfg)))
    _set_admin(monkeypatch, "_save_risk_settings", lambda s, **k: saved.append(s) or True)
    resp = client.post("/api/v1/admin/risk-settings", json={"max_drawdown": 5.0, "unknown": 1}, headers=su)
    assert resp.status_code == 422
    assert "unknown" in resp.text
    assert saved == []
    assert cfg.max_drawdown_pct == 0.1


@pytest.mark.parametrize(
    "payload",
    [
        {"max_drawdown": 80.0},  # above the 50% ceiling
        {"max_risk_per_trade": 0},  # zero is excluded
        {"max_open_positions": 2.5},  # not a whole number
        {"max_open_positions": 0},  # below the floor
        {"max_daily_loss": True},  # bool is not a number
        {"paper_trading_mode": "yes"},  # not a bool
    ],
)
def test_risk_settings_rejects_out_of_range_values(client, su, monkeypatch, payload) -> None:
    _set_admin(monkeypatch, "_risk_settings", {})
    cfg = _enforced_cfg()
    saved: list = []
    _set_admin(monkeypatch, "app_state", types.SimpleNamespace(risk_manager=types.SimpleNamespace(config=cfg)))
    _set_admin(monkeypatch, "_save_risk_settings", lambda s, **k: saved.append(s) or True)
    assert client.post("/api/v1/admin/risk-settings", json=payload, headers=su).status_code == 422
    assert saved == []
    assert cfg.max_drawdown_pct == 0.1


def test_risk_settings_refuses_paper_to_live_switch(client, su, monkeypatch) -> None:
    _set_admin(monkeypatch, "_risk_settings", {})
    _set_admin(monkeypatch, "_get_risk_settings", lambda: {"paper_trading_mode": True})
    saved: list = []
    _set_admin(
        monkeypatch, "app_state", types.SimpleNamespace(risk_manager=types.SimpleNamespace(config=_enforced_cfg()))
    )
    _set_admin(monkeypatch, "_save_risk_settings", lambda s, **k: saved.append(s) or True)
    assert client.post("/api/v1/admin/risk-settings", json={"paper_trading_mode": False}, headers=su).status_code == 400
    assert saved == []


def test_settings_save_refuses_paper_to_live_switch(client, su, monkeypatch) -> None:
    _set_admin(monkeypatch, "_risk_settings", {})
    _set_admin(monkeypatch, "_get_risk_settings", lambda: {"paper_trading_mode": True})
    saved: list = []
    _set_admin(monkeypatch, "_save_risk_settings", lambda s, **k: saved.append(s) or True)
    assert client.post("/api/v1/admin/settings", json={"paper_trading_mode": False}, headers=su).status_code == 400
    assert saved == []


def test_settings_save_reports_a_failed_write_as_an_error(client, su, monkeypatch) -> None:
    _set_admin(monkeypatch, "_save_risk_settings", lambda *a, **k: False)
    resp = client.post("/api/v1/admin/settings", json={"max_drawdown": 10.0}, headers=su)
    assert resp.status_code == 503
    assert "nothing was applied" in resp.text


def test_settings_save_and_read_round_trip(client, su, monkeypatch) -> None:
    _set_admin(monkeypatch, "_risk_settings", {})
    store: dict = {}
    _set_admin(monkeypatch, "_get_risk_settings", lambda: dict(store))
    _set_admin(monkeypatch, "_save_risk_settings", lambda s, changed_by="": store.update(s) or True)
    assert (
        client.post("/api/v1/admin/settings-data", json={"max_daily_loss": 0.02}, headers=su).json()["status"] == "ok"
    )
    assert client.get("/api/v1/admin/settings-data", headers=su).json()["max_daily_loss"] == 0.02


# ── read-only views and HTML pages render ────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/logs",
        "/api/v1/admin/activity",
        "/api/v1/admin/system-info",
        "/api/v1/admin/system-metrics",
        "/api/v1/admin/dashboard-data",
    ],
)
def test_read_only_views_answer_for_an_admin(client, su, monkeypatch, path) -> None:
    _set_admin(monkeypatch, "app_state", None)
    assert client.get(path, headers=su).status_code == 200


@pytest.mark.parametrize(
    "path", ["/api/v1/admin/", "/api/v1/admin/strategies", "/api/v1/admin/settings-page", "/api/v1/admin/monitoring"]
)
def test_html_pages_render(client, su, path) -> None:
    r = client.get(path, headers=su)
    assert r.status_code == 200 and "<html" in r.text.lower()


def test_the_test_smtp_endpoint_reports_no_transport(client, su, monkeypatch) -> None:
    import core.email_service as es

    monkeypatch.setattr(es, "active_transport", lambda: None)
    body = client.post("/api/v1/admin/settings/test-smtp", json={"email": "ops@example.com"}, headers=su).json()
    assert body["ok"] is False and "No mail transport" in body["error"]


def test_the_test_smtp_endpoint_reports_a_refused_delivery(client, su, monkeypatch) -> None:
    import core.email_service as es

    monkeypatch.setattr(es, "active_transport", lambda: "smtp")
    monkeypatch.setattr(es, "_send", lambda to, subject, html, text: False)
    body = client.post("/api/v1/admin/settings/test-smtp", json={"email": "ops@example.com"}, headers=su).json()
    assert body["ok"] is False and body["transport"] == "smtp"


# ── populated application state: status, dashboard, overview engine ──────────


class _Streamer:
    def __init__(self, running: bool) -> None:
        self._running = running

    def status(self) -> dict:
        return {"is_running": self._running}


def test_admin_status_reports_streamer_and_engine_components(client, su, monkeypatch) -> None:
    import core.signal_engine as se
    import research.pipeline.online_learning as ol

    monkeypatch.setattr(se, "get_signal_engine_status", lambda: {"ml_available": True}, raising=False)
    monkeypatch.setattr(ol, "list_online_learners", lambda: ["learner-1"], raising=False)
    state = types.SimpleNamespace(
        config=object(),
        db_engine=None,
        cache=object(),
        broker=None,
        risk_manager=_RiskMgr(),
        strategy_brain=object(),
        hourly_trainer=object(),
        nuclear_streamer=_Streamer(running=True),
    )
    _set_admin(monkeypatch, "app_state", state)
    comps = client.get("/api/v1/admin/status", headers=su).json()["components"]
    assert comps["data_feed"] is True and comps["signal_engine"] is True
    assert comps["online_learner"] is True and comps["hourly_trainer"] is True
    assert comps["brain"] is True and comps["database"] is False and comps["broker"] is False


def test_dashboard_data_summarises_a_live_state(client, su, monkeypatch) -> None:
    import core.signal_engine as se
    import research.pipeline.paper_trading_gate as ptg
    from monitoring import trade_logger as tlm

    monkeypatch.setattr(se, "get_signal_engine_status", lambda: {"ml_available": False}, raising=False)
    monkeypatch.setattr(tlm, "get_trade_logger", lambda: types.SimpleNamespace(get_stats=lambda: {"total_fills": 7}))
    monkeypatch.setattr(ptg, "get_gate", lambda: types.SimpleNamespace(fill_count=3))
    strategies = {
        "a": types.SimpleNamespace(status="RUNNING"),
        "b": types.SimpleNamespace(status="stopped", is_running=True),
        "c": types.SimpleNamespace(status="stopped", is_running=False),
    }
    state = types.SimpleNamespace(
        broker=types.SimpleNamespace(_cached_positions=[1, 2]),
        risk_manager=_RiskMgr(halted=True),
        db_engine=object(),
        cache=types.SimpleNamespace(symbol_count=5, last_update="now"),
        strategies=strategies,
        nuclear_streamer=_Streamer(running=False),
        config=object(),
    )
    _set_admin(monkeypatch, "app_state", state)
    body = client.get("/api/v1/admin/dashboard-data", headers=su).json()
    assert body["trading_stats"]["open_positions"] == 2
    assert body["trading_stats"]["total_trades"] == 7 and body["trading_stats"]["paper_fill_count"] == 3
    assert body["trading_stats"]["total_strategies"] == 3 and body["trading_stats"]["active_strategies"] == 2
    assert body["risk_status"]["trading_halted"] is True
    assert body["module_status"]["brokers"] is True and body["module_status"]["database"] is True
    assert body["market_data"]["data_feed"] == "Nuclear Streamer" and body["market_data"]["status"] == "degraded"
    assert body["market_data"]["cached_symbols"] == 5


def test_dashboard_data_survives_every_collaborator_failing(client, su, monkeypatch) -> None:
    import core.signal_engine as se
    import research.pipeline.paper_trading_gate as ptg
    from monitoring import trade_logger as tlm

    def boom(*a, **k):
        raise RuntimeError("collaborator down")

    monkeypatch.setattr(se, "get_signal_engine_status", boom, raising=False)
    monkeypatch.setattr(tlm, "get_trade_logger", boom)
    monkeypatch.setattr(ptg, "get_gate", boom)
    _set_admin(monkeypatch, "app_state", types.SimpleNamespace(risk_manager=object(), cache=None, strategies=None))
    r = client.get("/api/v1/admin/dashboard-data", headers=su)
    assert r.status_code == 200
    assert r.json()["module_status"]["signal_engine"] is False


def test_overview_reads_engine_fills_and_revenue(client, su, monkeypatch) -> None:
    import ml.signal_filter as sf
    import monetization.analytics as an

    today = datetime.utcnow()
    fills = [types.SimpleNamespace(filled_at=today), types.SimpleNamespace(filled_at=today - timedelta(days=2))]
    engine = types.SimpleNamespace(_fill_history=fills, _open_positions={"XAUUSD": object()})
    cas = _app_state_module()
    monkeypatch.setattr(cas, "app_state", types.SimpleNamespace(hopefx_engine=engine, db_session_factory=None))
    monkeypatch.setattr(
        an,
        "revenue_analytics",
        types.SimpleNamespace(get_revenue_by_period=lambda start, end: {"stripe": 12.345, "crypto": 1.0}),
        raising=False,
    )
    monkeypatch.setattr(sf, "SignalFilter", lambda: types.SimpleNamespace(get_stats=lambda: {"accuracy": 0.61}))
    body = client.get("/api/v1/admin/overview", headers=su).json()
    assert body["total_trades_today"] == 1
    assert body["open_positions"] == 1
    assert body["revenue_today_usd"] == 13.35 and body["revenue_mtd_usd"] == 13.35
    assert body["ml_model_accuracy"] == 0.61


def test_overview_tolerates_missing_revenue_and_ml(client, su, monkeypatch) -> None:
    import ml.signal_filter as sf
    import monetization.analytics as an

    monkeypatch.setattr(
        an, "revenue_analytics", types.SimpleNamespace(get_revenue_by_period=lambda s, e: 4.5), raising=False
    )

    def no_filter():
        raise ImportError("no model")

    monkeypatch.setattr(sf, "SignalFilter", no_filter)
    body = client.get("/api/v1/admin/overview", headers=su).json()
    # A missing model is "not measured" (None with a reason), not 0.0% accuracy.
    assert body["revenue_today_usd"] == 4.5 and body["ml_model_accuracy"] is None
    assert "ml_model_accuracy" in body["unmeasured_reasons"]


def test_backup_writes_into_the_backups_tree(client, su, tmp_path, monkeypatch) -> None:
    import api.db_store as dbs

    # Redirect the backup root into tmp_path so nothing is written into the repo.
    _set_admin(monkeypatch, "__file__", str(tmp_path / "api" / "admin.py"))
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "risk.json").write_text("{}")
    monkeypatch.setattr(dbs, "db_keys_prefix", lambda prefix: ["k1"])
    monkeypatch.setattr(dbs, "db_get", lambda key: {"v": 1})
    body = client.post("/api/v1/admin/backup/trigger", headers=su).json()
    assert body["ok"] is True
    assert set(body["backed_up"]) == {"config", "db_store"}
    root = tmp_path / "backups" / body["backup_id"]
    assert (root / "config" / "risk.json").exists()
    assert "k1" in (root / "db_snapshot.json").read_text()


# ── user routes fail loudly when the store is unavailable or a write fails ──


def test_user_routes_return_503_when_the_store_is_down(client, su, monkeypatch) -> None:
    import database.connection as dbc

    def _raise():
        raise RuntimeError("database unreachable")

    monkeypatch.setattr(dbc, "SessionLocal", _raise)
    assert client.get("/api/v1/admin/users", headers=su).status_code == 503
    assert client.get("/api/v1/admin/users/x", headers=su).status_code == 503
    assert client.patch("/api/v1/admin/users/x", json={"plan": "pro"}, headers=su).status_code == 503
    assert client.post("/api/v1/admin/users/x/ban", json={}, headers=su).status_code == 503
    assert client.post("/api/v1/admin/users/x/unban", headers=su).status_code == 503


class _CommitFails:
    """Wraps a real session; the write is refused at commit."""

    def __init__(self, inner):
        self._inner = inner

    def query(self, *a, **k):
        return self._inner.query(*a, **k)

    def commit(self):
        raise RuntimeError("disk full")

    def rollback(self):
        self._inner.rollback()

    def close(self):
        self._inner.close()


def test_a_refused_write_is_a_500_not_a_success(client, db, su, monkeypatch) -> None:
    import database.connection as dbc

    uid = _add_user(db, username="wr", email="wr@example.com")
    monkeypatch.setattr(dbc, "SessionLocal", lambda: _CommitFails(db()))
    assert client.patch(f"/api/v1/admin/users/{uid}", json={"plan": "pro"}, headers=su).status_code == 500
    assert client.post(f"/api/v1/admin/users/{uid}/ban", json={}, headers=su).status_code == 500
    monkeypatch.undo()
    assert _status_of(db, uid) == "active", "a failed write must not leave the user changed"
