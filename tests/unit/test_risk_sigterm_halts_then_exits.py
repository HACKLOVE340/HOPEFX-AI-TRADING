"""SIGTERM on the risk manager halts trading, persists the halt, then exits (A21 item 4).

Decided 2026-10-22: halt, then exit cleanly; the halt survives a restart. Before this change the
handler called sys.exit(0) from inside the signal handler, which a running server loop can swallow,
so the measured process kept serving after the halt.
"""

from __future__ import annotations

import json
import os
import signal

import pytest

import risk.manager as manager_mod
from risk.manager import RiskManager


@pytest.fixture
def halt_file(tmp_path):
    return tmp_path / "halt_state.json"


@pytest.fixture(autouse=True)
def _no_app_kill_switch(monkeypatch):
    import kill_switch

    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: None)


@pytest.fixture
def os_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(manager_mod.os, "kill", lambda pid, sig: calls.append((pid, sig)))
    return calls


@pytest.fixture
def signal_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(manager_mod._signal, "signal", lambda sig, handler: calls.append((sig, handler)))
    return calls


def test_halt_is_persisted_before_the_signal_is_passed_on(halt_file, os_calls, monkeypatch):
    rm = RiskManager(halt_state_file=halt_file)
    seen_at_chain = {}

    def previous(signum, frame):
        seen_at_chain["file_exists"] = halt_file.exists()
        seen_at_chain["halt"] = (
            json.loads(halt_file.read_text(encoding="utf-8")).get("halt") if halt_file.exists() else None
        )

    rm._previous_signal_handlers = {signal.SIGTERM: previous}
    rm._on_shutdown_signal(signal.SIGTERM, None)

    assert seen_at_chain == {"file_exists": True, "halt": True}
    assert "OS_signal:SIGTERM" in rm._halt_reason


def test_the_previous_shutdown_handler_receives_the_signal(halt_file, os_calls):
    rm = RiskManager(halt_state_file=halt_file)
    received = []
    rm._previous_signal_handlers = {signal.SIGTERM: lambda s, f: received.append(s)}

    rm._on_shutdown_signal(signal.SIGTERM, None)

    assert received == [signal.SIGTERM]
    assert os_calls == [], "no re-delivery when a previous handler took the signal"


def test_without_a_previous_handler_the_default_is_restored_and_the_signal_redelivered(
    halt_file, os_calls, signal_calls
):
    rm = RiskManager(halt_state_file=halt_file)
    rm._previous_signal_handlers = {}

    rm._on_shutdown_signal(signal.SIGTERM, None)  # must not raise SystemExit

    assert signal_calls == [(signal.SIGTERM, signal.SIG_DFL)]
    assert os_calls == [(os.getpid(), signal.SIGTERM)]


def test_a_restart_stays_halted_until_an_operator_resumes(halt_file, os_calls):
    rm = RiskManager(halt_state_file=halt_file)
    rm._previous_signal_handlers = {}
    rm._on_shutdown_signal(signal.SIGTERM, None)

    restarted = RiskManager(halt_state_file=halt_file)

    assert restarted._halt is True
    assert restarted._trading_halted is True


def test_install_records_previous_handlers_and_installs_the_new_one(halt_file, monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    prior = {signal.SIGTERM: "uvicorn-term", signal.SIGINT: "uvicorn-int"}
    installed = []
    monkeypatch.setattr(manager_mod._signal, "getsignal", lambda sig: prior[sig])
    monkeypatch.setattr(manager_mod._signal, "signal", lambda sig, handler: installed.append((sig, handler)))

    rm = RiskManager(halt_state_file=halt_file)
    installed.clear()
    rm._install_signal_handlers()

    assert rm._previous_signal_handlers == prior
    assert installed == [
        (signal.SIGTERM, rm._on_shutdown_signal),
        (signal.SIGINT, rm._on_shutdown_signal),
    ]
