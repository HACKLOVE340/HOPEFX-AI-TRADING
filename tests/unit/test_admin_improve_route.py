"""The operator route for the self-improvement loop (api/admin_improve.py).

What these prove:
* every route is behind superadmin-2FA (no token, no answer);
* the halt switch fails closed: with no Redis it cannot be written, and the
  route says 503 rather than pretending a halt happened;
* every write is audited, and the audit records what was asked for;
* `run-once` reports `ran=False` with a reason when the loop is halted or has no
  Redis, rather than a clean-looking empty report.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import admin_improve
from ai.improve import cycle
from api.superadmin._shared import require_superadmin_2fa


class _FakeRedis:
    def __init__(self, halted: bool = False) -> None:
        self.store: dict[str, str] = {cycle.HALT_KEY: "1"} if halted else {}

    async def get(self, key: str):
        return self.store.get(key)

    async def set(self, key: str, value: str) -> None:
        self.store[key] = value

    async def delete(self, key: str) -> None:
        self.store.pop(key, None)


class _User:
    sub = "owner-1"


@pytest.fixture
def audit(monkeypatch):
    rows: list[tuple[str, str, object]] = []

    def _record(user, action, detail=""):
        rows.append((getattr(user, "sub", user), action, detail))

    monkeypatch.setattr(admin_improve, "_log_superadmin_action", _record)
    return rows


@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    app.include_router(admin_improve.router)
    app.dependency_overrides[require_superadmin_2fa] = lambda: _User()
    monkeypatch.delenv(cycle._ENV_VAR, raising=False)
    return TestClient(app)


def _redis(monkeypatch, fake):
    async def _get():
        return fake

    monkeypatch.setattr(admin_improve, "_redis_or_none", _get)


def test_routes_refuse_without_superadmin_2fa() -> None:
    app = FastAPI()
    app.include_router(admin_improve.router)
    c = TestClient(app)
    assert c.get("/api/admin/improve/status").status_code in (401, 403)
    assert c.post("/api/admin/improve/run-once").status_code in (401, 403)
    assert c.post("/api/admin/improve/halt", json={"halted": True}).status_code in (401, 403)


def test_status_reports_schedule_off_by_default(client, monkeypatch) -> None:
    _redis(monkeypatch, _FakeRedis())
    body = client.get("/api/admin/improve/status").json()
    assert body["scheduled"] is False
    assert body["interval_hours"] is None
    assert body["halted"] is False
    assert body["redis_available"] is True


def test_status_reflects_the_schedule_env(client, monkeypatch) -> None:
    monkeypatch.setenv(cycle._ENV_VAR, "6")
    _redis(monkeypatch, _FakeRedis())
    body = client.get("/api/admin/improve/status").json()
    assert body["scheduled"] is True
    assert body["interval_hours"] == 6.0


def test_halt_without_redis_is_refused_and_not_audited(client, monkeypatch, audit) -> None:
    _redis(monkeypatch, None)
    r = client.post("/api/admin/improve/halt", json={"halted": True})
    assert r.status_code == 503
    assert audit == []


def test_halt_then_resume_writes_and_audits(client, monkeypatch, audit) -> None:
    fake = _FakeRedis()
    _redis(monkeypatch, fake)

    r = client.post("/api/admin/improve/halt", json={"halted": True})
    assert r.status_code == 200
    assert r.json()["halted"] is True
    assert cycle.HALT_KEY in fake.store

    r = client.post("/api/admin/improve/halt", json={"halted": False})
    assert r.status_code == 200
    assert r.json()["halted"] is False
    assert cycle.HALT_KEY not in fake.store

    assert [a for _, a, _ in audit] == ["ai.improve.halt", "ai.improve.resume"]
    assert all(actor == "owner-1" for actor, _, _ in audit)


def test_run_once_is_refused_while_halted_and_says_why(client, monkeypatch, audit) -> None:
    _redis(monkeypatch, _FakeRedis(halted=True))
    body = client.post("/api/admin/improve/run-once").json()
    assert body["ran"] is False
    assert "halted" in body["reason"]
    assert [a for _, a, _ in audit] == ["ai.improve.run_once"]


def test_run_once_without_redis_fails_closed(client, monkeypatch, audit) -> None:
    _redis(monkeypatch, None)
    body = client.post("/api/admin/improve/run-once").json()
    assert body["ran"] is False
    assert "no Redis" in body["reason"]


def test_route_is_registered_in_the_router_registry() -> None:
    import core.router_registry as rr

    src = Path(rr.__file__).read_text(encoding="utf-8")
    assert "api.admin_improve import router as admin_improve_router" in src
    assert "admin_improve_router," in src
