# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""``finance/__init__.py`` registers the ``financial_integrity_loop`` startup hook.

``tests/unit/test_reconciliation_integration.py`` proves the hook is REGISTERED. Nothing ran the
registered function, so what it hands to ``finance.reconciliation.run_forever`` — the interval,
the broker, the risk manager and the stop event that ends the loop — was untested: a typo in any
of them would leave the broker/ledger reconciliation loop running on the wrong interval, or
unable to be stopped, with every existing test green.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import finance
from core.startup_factories import _startup_hook


class _Recorder:
    def __init__(self):
        self.kwargs = None

    async def __call__(self, **kwargs):
        self.kwargs = kwargs
        return "loop-finished"


@pytest.fixture
def recorder(monkeypatch):
    from finance import reconciliation

    rec = _Recorder()
    monkeypatch.setattr(reconciliation, "run_forever", rec)
    return rec


def test_the_registered_hook_is_the_function_this_package_defines():
    assert _startup_hook("financial_integrity_loop") is finance._financial_integrity_loop


def test_the_loop_gets_the_state_broker_risk_manager_and_the_default_interval(recorder, monkeypatch):
    monkeypatch.delenv("RECONCILIATION_INTERVAL_SECONDS", raising=False)
    broker, risk = object(), object()
    stop = asyncio.Event()

    out = asyncio.run(
        finance._financial_integrity_loop(SimpleNamespace(broker=broker, risk_manager=risk), stop_event=stop)
    )

    assert out == "loop-finished"  # the loop's own result is returned, not swallowed
    assert recorder.kwargs["interval_seconds"] == 300.0
    assert recorder.kwargs["broker"] is broker and recorder.kwargs["risk_manager"] is risk
    assert recorder.kwargs["stop_event"] is stop  # the caller's event is the one that stops it


def test_the_interval_comes_from_the_environment(recorder, monkeypatch):
    monkeypatch.setenv("RECONCILIATION_INTERVAL_SECONDS", "45.5")

    asyncio.run(finance._financial_integrity_loop(SimpleNamespace(), stop_event=asyncio.Event()))

    assert recorder.kwargs["interval_seconds"] == 45.5


def test_an_unparseable_interval_fails_loudly_rather_than_reconciling_on_a_guess(recorder, monkeypatch):
    monkeypatch.setenv("RECONCILIATION_INTERVAL_SECONDS", "often")

    with pytest.raises(ValueError):
        asyncio.run(finance._financial_integrity_loop(SimpleNamespace(), stop_event=asyncio.Event()))

    assert recorder.kwargs is None  # the loop never started


def test_state_without_a_broker_or_risk_manager_passes_none_and_a_fresh_stop_event(recorder):
    asyncio.run(finance._financial_integrity_loop(SimpleNamespace()))

    assert recorder.kwargs["broker"] is None and recorder.kwargs["risk_manager"] is None
    assert isinstance(recorder.kwargs["stop_event"], asyncio.Event)
    assert not recorder.kwargs["stop_event"].is_set()
