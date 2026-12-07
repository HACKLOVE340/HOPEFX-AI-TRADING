# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Item 9: kill-switch routes answer with an error status when the switch did not move.

* ``POST /api/admin/kill-switch/global`` wrote ``global_kill_switch=true`` to the
  config store, which nothing reads, swallowed every error, and answered
  ``{"status": "activated"}``. It never touched the real kill switch: the admin
  was told trading had stopped while it had not.
* ``POST /api/superadmin/engine/kill-switch`` answered HTTP 200 with
  ``{"ok": false}`` when the transition was refused or could not be persisted, so
  any caller that reads only the status code saw success.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

pytestmark = pytest.mark.unit

USER = SimpleNamespace(sub="admin-1", role="admin")


class _Switch:
    def __init__(self, *, activate_raises=False, deactivate_raises=False, stays=None):
        self.active = False
        self.activate_raises = activate_raises
        self.deactivate_raises = deactivate_raises
        self.stays = stays  # force is_active() to this value, whatever happened
        self.reasons: list[str] = []

    def activate(self, reason=""):
        if self.activate_raises:
            raise RuntimeError("state file not writable")
        self.reasons.append(reason)
        self.active = True
        return True

    def deactivate(self, token=None):
        if self.deactivate_raises:
            raise PermissionError("deactivation token required")
        self.active = False
        return True

    def is_active(self):
        return self.active if self.stays is None else self.stays


def _install(monkeypatch, switch):
    import kill_switch

    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: switch)


# ── admin global route ──────────────────────────────────────────────────────


def _global(monkeypatch):
    from api import settings_new_endpoints as mod

    return asyncio.run(mod.global_kill_switch(user=USER))


def test_the_global_route_activates_the_real_kill_switch(monkeypatch):
    switch = _Switch()
    _install(monkeypatch, switch)
    body = _global(monkeypatch)
    assert switch.active is True, "the route said activated but the kill switch never moved"
    assert body["status"] == "activated"
    assert body["kill_switch_active"] is True
    assert switch.reasons and "admin-1" in switch.reasons[0]


def test_the_global_route_fails_when_activation_raises(monkeypatch):
    _install(monkeypatch, _Switch(activate_raises=True))
    with pytest.raises(HTTPException) as caught:
        _global(monkeypatch)
    assert caught.value.status_code == 503


def test_the_global_route_fails_when_the_switch_does_not_read_active(monkeypatch):
    _install(monkeypatch, _Switch(stays=False))
    with pytest.raises(HTTPException) as caught:
        _global(monkeypatch)
    assert caught.value.status_code == 503


def test_the_global_route_fails_when_there_is_no_switch(monkeypatch):
    import kill_switch

    def _missing():
        raise ImportError("kill switch unavailable")

    monkeypatch.setattr(kill_switch, "get_kill_switch", _missing)
    with pytest.raises(HTTPException) as caught:
        _global(monkeypatch)
    assert caught.value.status_code == 503


# ── superadmin toggle ───────────────────────────────────────────────────────


def _toggle(monkeypatch, enabled, *, persist_raises=False):
    from api.superadmin import platform as mod

    monkeypatch.setattr(mod, "_log_superadmin_action", lambda *a, **k: None)
    if persist_raises:

        def _boom():
            raise OSError("disk full")

        monkeypatch.setattr(mod, "_load_engine_config", _boom)
    else:
        monkeypatch.setattr(mod, "_load_engine_config", lambda: {})
        monkeypatch.setattr(mod, "_save_engine_config", lambda cfg: None)
        monkeypatch.setattr(mod, "_get_config_store", lambda: None)
    return asyncio.run(mod.toggle_kill_switch(mod.KillSwitchBody(enabled=enabled), user=USER))


def test_a_refused_resume_is_an_error_status(monkeypatch):
    switch = _Switch(deactivate_raises=True)
    switch.active = True
    _install(monkeypatch, switch)
    with pytest.raises(HTTPException) as caught:
        _toggle(monkeypatch, False)
    assert caught.value.status_code == 409
    assert caught.value.detail["kill_switch_active"] is True


def test_a_failed_activation_is_an_error_status(monkeypatch):
    _install(monkeypatch, _Switch(activate_raises=True))
    with pytest.raises(HTTPException) as caught:
        _toggle(monkeypatch, True)
    assert caught.value.status_code in (409, 503)


def test_a_persistence_failure_is_an_error_status_and_stays_halted(monkeypatch):
    switch = _Switch()
    switch.active = True
    _install(monkeypatch, switch)
    with pytest.raises(HTTPException) as caught:
        _toggle(monkeypatch, False, persist_raises=True)
    assert caught.value.status_code == 503
    assert switch.active is True, "a resume whose state could not be saved must leave trading halted"


def test_a_successful_toggle_still_answers_ok(monkeypatch):
    switch = _Switch()
    _install(monkeypatch, switch)
    body = _toggle(monkeypatch, True)
    assert body == {"ok": True, "kill_switch_active": True}
