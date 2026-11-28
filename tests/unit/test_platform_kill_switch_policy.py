"""Exercise the operator emergency switch against its shared runtime latch."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api.superadmin import platform


@pytest.fixture
def switch_environment(monkeypatch):
    import kill_switch as kill_switch_module

    saved = []
    flags = []
    events = []
    active = {"value": True}

    def activate(reason):
        active["value"] = True
        events.append(("activate", reason))

    def deactivate(token=None):
        active["value"] = False
        events.append(("deactivate", token))

    switch = SimpleNamespace(
        activate=activate,
        deactivate=deactivate,
        is_active=lambda: active["value"],
        _flag_file=SimpleNamespace(unlink=lambda **kw: flags.append("flag")),
        _state_file=SimpleNamespace(unlink=lambda **kw: flags.append("state")),
    )
    monkeypatch.setattr(kill_switch_module, "get_kill_switch", lambda: switch)
    monkeypatch.setattr(platform, "_load_engine_config", lambda: {"engine_status": "running"})
    monkeypatch.setattr(platform, "_save_engine_config", lambda cfg: saved.append(dict(cfg)))
    monkeypatch.setattr(platform, "_get_config_store", lambda: SimpleNamespace(set=lambda *args: events.append(args)))
    monkeypatch.setattr(platform, "_log_superadmin_action", lambda *args: None)
    return switch, saved, flags, events


@pytest.mark.asyncio
async def test_emergency_activation_reaches_shared_switch(switch_environment):
    _switch, saved, _flags, events = switch_environment
    result = await platform.toggle_kill_switch(platform.KillSwitchBody(enabled=True), user="owner")
    assert result == {"ok": True, "kill_switch_active": True}
    assert saved[-1]["engine_status"] == "stopped"
    assert ("activate", "Superadmin kill switch") in events
    assert ("kill_switch_active", "1") in events


@pytest.mark.asyncio
async def test_emergency_deactivation_leaves_persistent_cleanup_to_the_switch(switch_environment, monkeypatch):
    _switch, saved, flags, events = switch_environment
    monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", "authorized-test-token")
    result = await platform.toggle_kill_switch(platform.KillSwitchBody(enabled=False), user="owner")
    assert result == {"ok": True, "kill_switch_active": False}
    assert saved[-1]["engine_status"] == "running"
    assert flags == [], "the kill-switch transition itself owns its persistent-state cleanup"
    assert ("deactivate", "authorized-test-token") in events


@pytest.mark.asyncio
async def test_emergency_deactivation_refusal_is_reported(switch_environment):
    switch, _saved, flags, _events = switch_environment

    def refuse(*, token):
        raise PermissionError("token required")

    switch.deactivate = refuse
    # A refusal or failure is an error status now, not 200 {"ok": false} (item 9).
    with pytest.raises(HTTPException) as caught:
        await platform.toggle_kill_switch(platform.KillSwitchBody(enabled=False), user="owner")
    result = caught.value.detail
    assert result["ok"] is False
    assert result["kill_switch_active"] is True
    assert flags == []


@pytest.mark.asyncio
async def test_deactivation_refusal_does_not_publish_running_config(switch_environment):
    switch, saved, _flags, events = switch_environment

    def refuse(*, token):
        raise PermissionError("token required")

    switch.deactivate = refuse
    # A refusal or failure is an error status now, not 200 {"ok": false} (item 9).
    with pytest.raises(HTTPException) as caught:
        await platform.toggle_kill_switch(platform.KillSwitchBody(enabled=False), user="owner")
    result = caught.value.detail

    assert result["ok"] is False
    assert saved == [], "a refused resume must not persist engine_status=running"
    assert not any(event == ("kill_switch_active", "0") for event in events)


@pytest.mark.asyncio
async def test_engine_state_write_failure_reactivates_the_switch(switch_environment, monkeypatch):
    switch, _saved, _flags, events = switch_environment
    monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", "authorized-test-token")

    def fail_save(_cfg):
        raise OSError("injected state-store failure")

    monkeypatch.setattr(platform, "_save_engine_config", fail_save)
    # A refusal or failure is an error status now, not 200 {"ok": false} (item 9).
    with pytest.raises(HTTPException) as caught:
        await platform.toggle_kill_switch(platform.KillSwitchBody(enabled=False), user="owner")
    result = caught.value.detail

    assert result["ok"] is False
    assert switch.is_active() is True
    assert ("activate", "Resume refused: engine state persistence failed") in events


@pytest.mark.asyncio
async def test_admin_pause_and_resume_use_the_canonical_switch(monkeypatch):
    import kill_switch as kill_switch_module
    from api import admin

    transitions = []
    switch = SimpleNamespace(
        activate=lambda reason: transitions.append(("activate", reason)),
        deactivate=lambda token=None: transitions.append(("deactivate", token)),
    )
    monkeypatch.setattr(kill_switch_module, "get_kill_switch", lambda: switch)
    monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", "operator-token")
    user = SimpleNamespace(sub="operator@example.test")

    paused = await admin.pause_trading(user=user)
    resumed = await admin.resume_trading(user=user)

    assert paused == {"status": "paused"}
    assert resumed == {"status": "resumed"}
    assert transitions == [
        ("activate", "Admin pause by operator@example.test"),
        ("deactivate", "operator-token"),
    ]
