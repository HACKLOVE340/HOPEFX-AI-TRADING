# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Item 9 (second half): status pages report the kill switch the order paths obey.

* ``GET /api/superadmin/engine/status`` reported ``kill_switch_active`` from the
  persisted engine config, so a switch tripped by the risk manager, the Redis
  latch or the flag file (anything except the superadmin route) read "off".
* ``GET /api/superadmin/overview`` read the config-store key ``kill_switch_active``
  with ``bool()``; the toggle route stores the strings "1" / "0", and
  ``bool("0")`` is True, so a cleared switch read "on".
* ``GET /api/superadmin/nuclear/status`` reported ``False`` when no switch could
  be found: unknown shown as "trading allowed".

Each now reads ``kill_switch.get_kill_switch().is_active()``; a switch that cannot
be read is reported as ``None`` (unknown), never as off.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

USER = SimpleNamespace(sub="sa-1", role="superadmin")


def _install(monkeypatch, active):
    import kill_switch

    if isinstance(active, Exception):

        def _broken():
            raise active

        monkeypatch.setattr(kill_switch, "get_kill_switch", _broken)
    else:
        monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: SimpleNamespace(is_active=lambda: active))


@pytest.mark.parametrize(("persisted", "live"), [(False, True), (True, False)])
def test_engine_status_reports_the_live_switch(monkeypatch, persisted, live):
    from api.superadmin import platform

    monkeypatch.setattr(platform, "_load_engine_config", lambda: {"kill_switch_active": persisted})
    _install(monkeypatch, live)
    body = asyncio.run(platform.get_engine_status(user=USER))
    assert body["kill_switch_active"] is live


def test_engine_status_reports_unknown_when_the_switch_cannot_be_read(monkeypatch):
    from api.superadmin import platform

    monkeypatch.setattr(platform, "_load_engine_config", lambda: {"kill_switch_active": False})
    _install(monkeypatch, RuntimeError("state unreadable"))
    body = asyncio.run(platform.get_engine_status(user=USER))
    assert body["kill_switch_active"] is None


@pytest.mark.parametrize("stored", ["0", "1", None])
@pytest.mark.parametrize("live", [True, False])
def test_overview_reports_the_live_switch_not_the_stored_string(monkeypatch, stored, live):
    from api.superadmin import overview

    store = SimpleNamespace(get=lambda key: stored if key == "kill_switch_active" else None)
    monkeypatch.setattr(overview, "_get_config_store", lambda: store)
    _install(monkeypatch, live)
    body = asyncio.run(overview.get_overview(user=USER))
    assert body["kill_switch_active"] is live


def test_overview_reports_unknown_when_the_switch_cannot_be_read(monkeypatch):
    from api.superadmin import overview

    store = SimpleNamespace(get=lambda key: "0" if key == "kill_switch_active" else None)
    monkeypatch.setattr(overview, "_get_config_store", lambda: store)
    _install(monkeypatch, RuntimeError("state unreadable"))
    body = asyncio.run(overview.get_overview(user=USER))
    assert body["kill_switch_active"] is None


def test_nuclear_status_reports_unknown_without_a_switch(monkeypatch):
    from api.superadmin import nuclear_controls

    monkeypatch.setattr(nuclear_controls, "_get_kill_switch", lambda: None)
    body = asyncio.run(nuclear_controls.get_nuclear_status(user=USER))
    assert body["kill_switch_active"] is None


def test_nuclear_status_reports_unknown_when_is_active_raises(monkeypatch):
    from api.superadmin import nuclear_controls

    def _raise():
        raise RuntimeError("state unreadable")

    monkeypatch.setattr(nuclear_controls, "_get_kill_switch", lambda: SimpleNamespace(is_active=_raise))
    body = asyncio.run(nuclear_controls.get_nuclear_status(user=USER))
    assert body["kill_switch_active"] is None
