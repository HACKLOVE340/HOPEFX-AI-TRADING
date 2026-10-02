# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_every_watcher_tells_unmeasured_from_fine.py
============================================================
Every department watcher (``ai/awareness/watchers.py``) states the same
three-way rule in its docstring: a check that could not run is NOT a finding
(None), a check that ran and read fine is None, and only a measured problem
raises an Observation. Most watchers' "could not run" and "fine" branches had
never executed under a test — the module sat below the coverage gate — so the
rule was a sentence. This drives each watcher's department handler through all
three states and asserts the rule.

Written when the chat assistant's watcher was added beside them (2026-10-02).
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

# watcher name -> (department module, handler, unavailable, fine, finding, expected trigger)
CASES = {
    "_watch_broker_connection": (
        "markets_execution",
        "query_broker_status",
        {"available": False, "reason": "down"},
        {"available": True},
        {"available": False, "reason": "down"},
        "broker_unavailable",
    ),
    "_watch_drawdown": (
        "risk_compliance",
        "check_drawdown",
        {"available": False},
        {"available": True, "passed": True},
        {"available": True, "passed": False, "reason": "12% > 10%"},
        "drawdown_limit_breached",
    ),
    "_watch_regime_shift": (
        "research",
        "score_regime",
        {"available": False},
        {"available": True, "regime": "trending"},
        {"available": True, "regime": "HIGH_VOL"},
        "volatility_regime_shift",
    ),
    "_watch_broken_imports": (
        "platform_engineering",
        "check_broken_imports",
        {"available": False},
        {"available": True, "broken": []},
        {"available": True, "broken": ["a.b"]},
        "broken_imports_detected",
    ),
    "_watch_voice_providers": (
        "voice_interface",
        "voice_status",
        {"available": False},
        {"available": True, "providers": {"elevenlabs": True}},
        {"available": True, "providers": {"elevenlabs": False}},
        "no_voice_provider",
    ),
    "_watch_host_pressure": (
        "system_ops",
        "host_resources",
        {"available": False},
        {"available": True, "readings": {"cpu": {"measured": True, "value": 10.0}, "ram": {"measured": False}}},
        {"available": True, "readings": {"cpu": {"measured": True, "value": 99.0}}},
        "resource_pressure",
    ),
    "_watch_camera_consent_withdrawn": (
        "vision_ops",
        "vision_status",
        {"available": False},
        {"available": True, "vendor_configured": False},
        {"available": True, "vendor_configured": True, "camera_consent": False, "consent_reason": "withdrawn"},
        "camera_consent_withdrawn",
    ),
}


def _patch(monkeypatch, module_name: str, handler: str, value: dict) -> None:
    import importlib

    module = importlib.import_module(f"ai.departments.{module_name}")
    monkeypatch.setattr(module, handler, lambda *a, **k: dict(value))


@pytest.mark.parametrize("watcher", sorted(CASES))
def test_unmeasured_is_not_a_finding(monkeypatch, watcher):
    from ai.awareness import watchers

    module, handler, unavailable, _fine, _finding, _trigger = CASES[watcher]
    if watcher == "_watch_broker_connection":
        pytest.skip("for the broker an unavailable connection IS the finding")
    _patch(monkeypatch, module, handler, unavailable)
    assert getattr(watchers, watcher)() is None


@pytest.mark.parametrize("watcher", sorted(CASES))
def test_fine_is_not_a_finding(monkeypatch, watcher):
    from ai.awareness import watchers

    module, handler, _unavailable, fine, _finding, _trigger = CASES[watcher]
    _patch(monkeypatch, module, handler, fine)
    assert getattr(watchers, watcher)() is None


@pytest.mark.parametrize("watcher", sorted(CASES))
def test_a_measured_problem_is_raised(monkeypatch, watcher):
    from ai.awareness import watchers

    module, handler, _unavailable, _fine, finding, trigger = CASES[watcher]
    _patch(monkeypatch, module, handler, finding)
    seen = getattr(watchers, watcher)()
    assert seen is not None and seen.trigger == trigger and seen.summary.strip()


def test_an_observation_must_be_readable_and_graded():
    from ai.awareness.watchers import Observation

    with pytest.raises(ValueError, match="severity"):
        Observation(department="assistant", trigger="t", severity="loud", summary="x")
    with pytest.raises(ValueError, match="summary"):
        Observation(department="assistant", trigger="t", severity="info", summary="   ")


def test_a_watcher_for_an_unknown_department_is_refused():
    from ai.awareness.watchers import register

    with pytest.raises(ValueError, match="unknown department"):
        register("no_such_department", "x", lambda: None)
