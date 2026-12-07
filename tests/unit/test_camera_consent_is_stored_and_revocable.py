"""Camera consent is stored on disk, revocable, superadmin-only, and read by the vision gate.

Owner decision (ADR 0060): camera consent is stored and revocable, with a
privacy and retention design first. ``ai/privacy/consent.py`` had the rules but
only an in-memory store, and no route let anyone grant or withdraw it.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.privacy import consent
from ai.privacy.durable_store import RETENTION_DAYS, SqliteConsentStore
from api.auth import TokenPayload, get_current_user


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    from ai.privacy import durable_store

    monkeypatch.setenv("HOPEFX_CONSENT_STORE", str(tmp_path / "consent.sqlite3"))
    monkeypatch.setattr(durable_store, "_installed", False)
    store = SqliteConsentStore(tmp_path / "consent.sqlite3")
    consent.set_store(store)
    yield store
    consent.reset_for_testing()


def test_a_grant_survives_a_new_store_on_the_same_file(tmp_path, _store):
    consent.grant("admin-1", "camera", scope="until_revoked")
    reopened = SqliteConsentStore(tmp_path / "consent.sqlite3")
    consent.set_store(reopened)
    assert consent.check("admin-1", "camera").allowed


def test_revocation_is_kept_as_a_fact_and_refuses(_store):
    consent.grant("admin-1", "camera", scope="until_revoked", now=100.0)
    assert consent.revoke("admin-1", "camera", now=200.0)
    d = consent.check("admin-1", "camera")
    assert not d.allowed and "withdrawn" in d.reason
    history = _store.history("admin-1")
    assert [h["event"] for h in history] == ["granted", "revoked"]


def test_consent_is_per_operator(_store):
    consent.grant("admin-1", "camera", scope="until_revoked")
    assert not consent.check("admin-2", "camera").allowed


def test_retention_purges_old_history_but_never_the_current_state(_store):
    consent.grant("admin-1", "camera", scope="until_revoked", now=0.0)
    consent.revoke("admin-1", "camera", now=10.0)
    removed = _store.purge_history(now=10.0 + RETENTION_DAYS * 86400 + 1)
    assert removed == 2
    assert not consent.check("admin-1", "camera").allowed  # still revoked, not "never asked"
    assert "withdrawn" in consent.check("admin-1", "camera").reason


def test_an_unreadable_store_refuses(tmp_path):
    bad = SqliteConsentStore(tmp_path / "x.sqlite3")
    bad.path.unlink()
    bad.path.mkdir()  # a directory where the database should be
    consent.set_store(bad)
    assert not consent.check("admin-1", "camera").allowed


def _client(role: str | None, sub: str = "admin-1") -> TestClient:
    from api import privacy_consent

    app = FastAPI()
    app.include_router(privacy_consent.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub=sub, role=role)  # type: ignore[call-arg]
    return TestClient(app)


def test_routes_are_superadmin_only():
    assert _client(None).get("/api/privacy/consent").status_code == 401
    for role in ("starter", "professional", "admin"):
        assert _client(role).get("/api/privacy/consent").status_code == 403
        assert _client(role).post("/api/privacy/consent/camera", json={"scope": "session"}).status_code == 403


def test_grant_read_and_revoke_over_http():
    c = _client("superadmin")
    assert c.get("/api/privacy/consent").json()["sensors"]["camera"]["granted"] is False
    r = c.post("/api/privacy/consent/camera", json={"scope": "until_revoked"})
    assert r.status_code == 200 and r.json()["allowed"] is True
    body = c.get("/api/privacy/consent").json()
    assert body["sensors"]["camera"]["granted"] is True
    assert body["retention_days"] == RETENTION_DAYS and "frames" in body["privacy_note"]
    assert c.delete("/api/privacy/consent/camera").json()["revoked"] is True
    assert consent.check("admin-1", "camera").allowed is False


def test_one_superadmin_cannot_see_or_change_anothers_consent():
    _client("superadmin", sub="admin-1").post("/api/privacy/consent/camera", json={"scope": "until_revoked"})
    other = _client("superadmin", sub="admin-2").get("/api/privacy/consent").json()
    assert other["sensors"]["camera"]["granted"] is False


def test_unknown_sensor_or_scope_is_422():
    c = _client("superadmin")
    assert c.post("/api/privacy/consent/eyes", json={"scope": "session"}).status_code == 422
    assert c.post("/api/privacy/consent/camera", json={"scope": "forever"}).status_code == 422


def test_the_vision_route_reads_the_durable_store_after_a_restart(tmp_path, monkeypatch):
    """A grant written before a restart is the one the camera gate reads after it."""
    from ai.privacy import durable_store

    consent.grant("admin-1", "camera", scope="until_revoked")
    consent.reset_for_testing()  # the process restarted: memory store again
    monkeypatch.setattr(durable_store, "_installed", False)
    durable_store.install_durable_store()
    assert consent.check("admin-1", "camera").allowed


def test_the_camera_gate_installs_the_durable_store_before_it_checks():
    import inspect

    from api import safe_agent_platform

    src = inspect.getsource(safe_agent_platform)
    install = src.index("_install_consent_store()")
    check = src.index('_consent.check(user.sub, "camera")')
    assert install < check
