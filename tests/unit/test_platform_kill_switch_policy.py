"""Exercise the operator emergency switch against its shared runtime latch."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api.superadmin import platform


@pytest.fixture
def switch_environment(monkeypatch):
    import app

    saved = []
    flags = []
    events = []
    switch = SimpleNamespace(
        activate=lambda reason: events.append(("activate", reason)),
        deactivate=lambda token=None: events.append(("deactivate", token)),
        _flag_file=SimpleNamespace(unlink=lambda **kw: flags.append("flag")),
        _state_file=SimpleNamespace(unlink=lambda **kw: flags.append("state")),
    )
    monkeypatch.setattr(app, "kill_switch", switch)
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
async def test_emergency_deactivation_clears_both_persistent_flags(switch_environment, monkeypatch):
    _switch, saved, flags, events = switch_environment
    monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", "authorized-test-token")
    result = await platform.toggle_kill_switch(platform.KillSwitchBody(enabled=False), user="owner")
    assert result == {"ok": True, "kill_switch_active": False}
    assert saved[-1]["engine_status"] == "running"
    assert flags == ["flag", "state"]
    assert ("deactivate", "authorized-test-token") in events


@pytest.mark.asyncio
async def test_emergency_deactivation_refusal_is_reported(switch_environment):
    switch, _saved, flags, _events = switch_environment

    def refuse(*, token):
        raise PermissionError("token required")

    switch.deactivate = refuse
    result = await platform.toggle_kill_switch(platform.KillSwitchBody(enabled=False), user="owner")
    assert result["ok"] is False
    assert result["kill_switch_active"] is True
    assert flags == []
