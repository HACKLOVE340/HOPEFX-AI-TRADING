"""The public status page must say UNKNOWN when it could not read a component.

Defect (2026-11-22 static read, reproduced by running it): the kill-switch probe's
``except Exception`` branch returned ``{"status": "healthy", "message": "Kill switch
inactive"}``.  When the switch could not be read, the unauthenticated status
endpoint told every poller that trading was NOT halted.  The websocket probe had
the same shape ("ready (local mode)").  An unreadable control is unknown, never
healthy.  The probe vocabulary already contains ``unknown`` (system_resources) and
the React StatusPage renders it.
"""

from __future__ import annotations

import asyncio
import sys
import types

import pytest

from api import status as status_mod

_LEAK_MARKER = "message-text-that-must-not-leak-0xDEADBEEF"


def _run_checks() -> dict:
    return asyncio.run(status_mod._run_checks())


def _fake_app(monkeypatch: pytest.MonkeyPatch, kill_switch: object) -> None:
    fake = types.ModuleType("app")
    fake.kill_switch = kill_switch  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "app", fake)


class _Switch:
    def __init__(self, active: object = False, raises: Exception | None = None) -> None:
        self._active_value = active
        self._raises = raises

    def is_active(self) -> object:
        if self._raises is not None:
            raise self._raises
        return self._active_value


def _ks(monkeypatch: pytest.MonkeyPatch, switch: object) -> dict:
    _fake_app(monkeypatch, switch)
    return _run_checks()["kill_switch"]


# ── kill switch: the defect ───────────────────────────────────────────────────


def test_unreadable_kill_switch_is_unknown_not_healthy(monkeypatch):
    probe = _ks(monkeypatch, _Switch(raises=RuntimeError(_LEAK_MARKER)))
    assert probe["status"] == "unknown"
    assert "inactive" not in probe["message"].lower()


def test_unreadable_kill_switch_names_the_exception_type_never_its_message(monkeypatch):
    probe = _ks(monkeypatch, _Switch(raises=RuntimeError(_LEAK_MARKER)))
    assert probe["reason"] == "RuntimeError"
    assert _LEAK_MARKER not in repr(probe)


def test_kill_switch_module_that_cannot_be_imported_is_unknown(monkeypatch):
    monkeypatch.setitem(sys.modules, "app", None)  # `from app import ...` -> ImportError
    probe = _run_checks()["kill_switch"]
    assert probe["status"] == "unknown"
    assert probe["reason"] in ("ImportError", "ModuleNotFoundError")


def test_kill_switch_without_a_state_reader_is_unknown(monkeypatch):
    probe = _ks(monkeypatch, object())
    assert probe["status"] == "unknown"
    assert "inactive" not in probe["message"].lower()


@pytest.mark.parametrize("answer", [None, "yes", 1, "false"])
def test_kill_switch_answering_a_non_bool_is_unknown(monkeypatch, answer):
    probe = _ks(monkeypatch, _Switch(active=answer))
    assert probe["status"] == "unknown"


def test_an_unknown_kill_switch_keeps_the_overall_status_off_healthy(monkeypatch):
    _fake_app(monkeypatch, _Switch(raises=RuntimeError(_LEAK_MARKER)))
    checks = _run_checks()
    assert status_mod._overall(checks) != "healthy"


# ── kill switch: positive controls (a real read still says what it read) ──────


def test_genuinely_inactive_kill_switch_still_reads_healthy_inactive(monkeypatch):
    probe = _ks(monkeypatch, _Switch(active=False))
    assert probe["status"] == "healthy"
    assert probe["message"] == "Kill switch inactive"


def test_genuinely_active_kill_switch_still_reads_unhealthy(monkeypatch):
    probe = _ks(monkeypatch, _Switch(active=True))
    assert probe["status"] == "unhealthy"
    assert "ACTIVE" in probe["message"]


# ── websocket probe: same except-returns-healthy shape ────────────────────────


def test_event_bus_that_cannot_be_imported_is_unknown_not_ready(monkeypatch):
    monkeypatch.setitem(sys.modules, "core.event_bus", None)
    probe = _run_checks()["websocket"]
    assert probe["status"] == "unknown"
    assert probe["reason"] in ("ImportError", "ModuleNotFoundError")


def test_event_bus_that_imports_still_reads_healthy(monkeypatch):
    fake = types.ModuleType("core.event_bus")
    fake.bus = types.SimpleNamespace(_connected=True)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "core.event_bus", fake)
    assert _run_checks()["websocket"]["status"] == "healthy"
