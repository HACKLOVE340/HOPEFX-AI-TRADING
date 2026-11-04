"""The trading-pause gate fails closed when the pause store cannot be read.

`_check_trading_paused` used `config_store.get("engine_paused", "0")`. `get()`
swallows Redis and DB failures and returns its default, so a pause-store outage
read as `"0"` and the order proceeded — while the branch that returns
"pause state unavailable" could not be reached by a real outage at all. The one
test that existed patched `get` to raise, which the production method never
does: it proved the `except`, not the behaviour.

These tests drive the real method against a store that answers, answers
"paused", or does not answer, and take the conftest stub away for each one.

The endpoints are covered too: a pause that the order path cannot see must not
be reported as applied.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api import trading
from api.auth import TokenPayload, get_current_user
from api.superadmin import platform as platform_routes
from api.superadmin._shared import require_superadmin_2fa
from core.config_store import config_store

pytestmark = pytest.mark.unit


@pytest.fixture
def real_gate(monkeypatch):
    """The gate as production runs it, with the conftest stub removed."""
    monkeypatch.delattr(config_store, "get_with_status", raising=False)
    return trading._check_trading_paused


def _raises_503(call) -> HTTPException:
    with pytest.raises(HTTPException) as excinfo:
        call()
    assert excinfo.value.status_code == 503
    return excinfo.value


def test_an_unreadable_store_halts_trading(real_gate, monkeypatch):
    """No store answered. That is a halt, not permission."""
    monkeypatch.setattr(
        type(config_store),
        "get_with_status",
        lambda self, key: (None, False),
        raising=True,
    )
    detail = _raises_503(real_gate).detail
    assert "pause state unavailable" in str(detail)


def test_a_store_that_raises_halts_trading(real_gate, monkeypatch):
    def _boom(self, key):
        raise RuntimeError("redis down")

    monkeypatch.setattr(type(config_store), "get_with_status", _boom, raising=True)
    detail = _raises_503(real_gate).detail
    assert "pause state unavailable" in str(detail)


def test_a_paused_flag_halts_trading(real_gate, monkeypatch):
    monkeypatch.setattr(type(config_store), "get_with_status", lambda self, key: ("1", True), raising=True)
    detail = _raises_503(real_gate).detail
    assert "paused by an administrator" in str(detail)


@pytest.mark.parametrize("value", ["0", 0, None])
def test_an_unpaused_or_absent_flag_lets_the_order_through(real_gate, monkeypatch, value):
    """Absent is not paused — the store answered, and it holds no pause."""
    monkeypatch.setattr(type(config_store), "get_with_status", lambda self, key: (value, True), raising=True)
    assert real_gate() is None


def test_a_missing_store_object_halts_trading(monkeypatch):
    monkeypatch.setattr(trading, "config_store", None, raising=False)
    # `_check_trading_paused` imports the name inside the function, so patch the
    # module attribute the import resolves to.
    import core.config_store as cs_module

    monkeypatch.setattr(cs_module, "config_store", None, raising=True)
    detail = _raises_503(trading._check_trading_paused).detail
    assert "no shared pause store" in str(detail)


# ── The endpoints must not claim a pause the order path cannot see ────────────


def _platform_client(monkeypatch, store):
    app = FastAPI()
    app.include_router(platform_routes.router, prefix="/api")
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="owner", role="superadmin")
    app.dependency_overrides[require_superadmin_2fa] = lambda: TokenPayload(
        sub="owner", role="superadmin", two_factor_verified=True
    )
    monkeypatch.setattr(platform_routes, "_get_config_store", lambda: store)
    monkeypatch.setattr(platform_routes, "_log_superadmin_action", lambda *a, **k: None)
    monkeypatch.setattr(platform_routes, "_load_engine_config", lambda: {})
    return TestClient(app, raise_server_exceptions=False)


class _Store:
    def __init__(self, *, write_ok: bool | None = True, raises: bool = False):
        self.write_ok = write_ok
        self.raises = raises
        self.writes: list[tuple[str, object]] = []

    def set(self, key, value, changed_by="system"):
        self.writes.append((key, value))
        if self.raises:
            raise RuntimeError("store unavailable")
        return self.write_ok

    def get(self, key, default=None):
        return default


def test_pause_refuses_when_the_flag_could_not_be_written(monkeypatch):
    store = _Store(write_ok=False)
    response = _platform_client(monkeypatch, store).post(
        "/api/engine/pause", json={"reason": "drill"}
    )
    assert response.status_code == 503
    assert "not persisted" in response.json()["detail"]


def test_pause_refuses_without_a_store(monkeypatch):
    response = _platform_client(monkeypatch, None).post("/api/engine/pause", json={"reason": "drill"})
    assert response.status_code == 503
    assert "no shared pause store" in response.json()["detail"]


def test_resume_refuses_when_the_flag_could_not_be_cleared(monkeypatch):
    """A resume that did not land must not report trading as running."""
    store = _Store(raises=True)
    response = _platform_client(monkeypatch, store).post("/api/engine/resume")
    assert response.status_code == 503
    assert "could not be written" in response.json()["detail"]


def test_pause_reports_a_persisted_flag_even_when_the_config_document_failed(monkeypatch):
    store = _Store()
    client = _platform_client(monkeypatch, store)
    monkeypatch.setattr(platform_routes, "_save_engine_config", lambda cfg: False)
    body = client.post("/api/engine/pause", json={"reason": "drill"}).json()
    assert body["ok"] is True
    assert body["engine_config_persisted"] is False
    assert "still paused" in body["warning"]
    assert ("engine_paused", "1") in store.writes
