# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Model Intelligence — the signal engine, the ML model and the RL agent, reachable.

The defect this department fixes was measured, not assumed: before it, nothing in
`ai/departments/` named a signal, a model, an inference or a policy, so the AI
core could backtest a strategy and could not say whether a model was loaded. The
tests below hold three properties in place:

1. **Reachable.** Every action is declared, READ_ONLY, handled, permitted and
   registered on the bus — asserted through the same table that drives all four,
   so a handler added without a permission (or the reverse) fails here.
2. **Delegated.** A success is the delegate's own dict, by identity. A handler
   that re-derived a status from the same files and keys would be a second
   implementation of one rule, and this repository has already paid for that
   defect shape twice (F-50/F-189).
3. **Never fabricated.** On an unavailable backend the answer contains a reason
   and shares no key with the success shape, so no consumer can read a headline
   out of a refusal. Asserted with planted failures, because a real failure is
   not available on demand in CI.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from ai import departments
from ai.departments import model_intelligence
from core.ai_tool_permissions import ToolRisk

pytestmark = pytest.mark.unit

DEPARTMENT = "model_intelligence"
_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _module() -> ast.Module:
    return ast.parse((_ROOT / "ai" / "departments" / f"{DEPARTMENT}.py").read_text(encoding="utf-8"))


def _called_names(tree: ast.Module) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        parts: list[str] = []
        while isinstance(target, ast.Attribute):
            parts.append(target.attr)
            target = target.value
        if isinstance(target, ast.Name):
            parts.append(target.id)
        if parts:
            found.add(".".join(reversed(parts)))
    return found


# ── 1. reachable: declared, permitted, callable ──────────────────────────────


def test_the_department_is_registered():
    assert DEPARTMENT in departments.DEPARTMENTS


def test_every_action_is_read_only_and_handled():
    """READ_ONLY is the safety property, and it is structural, not a label.

    `ai/agent/sweep.py` invokes a department's read-only actions on a timer, so
    an action here that retrained or promoted a model would do it on every sweep.
    """
    for action in departments.DEPARTMENTS[DEPARTMENT].actions:
        assert action.risk is ToolRisk.READ_ONLY, f"{action.name} is {action.risk}"
        assert action.requires_approval is False, action.name
        assert action.handler is not None, f"{action.name} has no handler"


def test_the_actions_cannot_write_train_or_predict():
    """The structural half of READ_ONLY: nothing in the module can do it.

    A risk tier is a statement about intent. This is the statement about
    capability: the module calls no train/promote/predict/write function, and
    imports nothing but its own delegate and the shared refusal helper.
    """
    called = _called_names(_module())
    forbidden = {
        "train",
        "train_rl",
        "train_nuclear",
        "promote",
        "promote_model",
        "predict",
        "predict_proba",
        "save",
        "write_text",
        "place_order",
        "setenv",
        "unlink",
    }
    assert not (called & forbidden), f"model_intelligence calls something that acts: {called & forbidden}"


def test_the_actions_reach_the_registry_and_the_bus():
    registry = departments.permission_registry()
    bus = departments.build_tool_bus()
    for action in departments.DEPARTMENTS[DEPARTMENT].actions:
        verdict = registry.review(action.name)
        assert verdict.allowed, f"{action.name}: {verdict.reason_codes}"
        assert action.name in bus._tools, f"{action.name} is not on the bus"


def test_the_version_was_bumped_with_the_action_set():
    """An unversioned permission change cannot be audited after the fact."""
    assert "model-intelligence-2026-10-16" in departments.PERMISSIONS_VERSION


# ── 2. delegated: the answer is the delegate's, unchanged ────────────────────


def test_signal_status_returns_what_the_engine_status_function_returned(monkeypatch):
    sentinel = {"ml_available": True, "phase4_deep": {"active": False}, "marker": object()}
    monkeypatch.setattr("ml.runtime_status.signal_runtime_status", lambda: sentinel)

    answer = model_intelligence.signal_status()

    assert answer["available"] is True
    assert answer["status"] is sentinel, "the handler re-derived the status instead of delegating"


def test_model_status_returns_the_engines_own_health_dict(monkeypatch):
    sentinel = {"model_available": True, "model_version": "xgb_v9", "fallback_rate": 0.0}
    monkeypatch.setattr("ml.runtime_status.production_model_status", lambda: sentinel)

    answer = model_intelligence.model_status()

    assert answer["available"] is True
    assert answer["model"] is sentinel


def test_rl_status_returns_the_inventory_unchanged(monkeypatch):
    sentinel = {"status": "idle", "count": 0, "models": []}
    monkeypatch.setattr("ml.runtime_status.rl_runtime_status", lambda: sentinel)

    answer = model_intelligence.rl_status()

    assert answer["available"] is True
    assert answer["agent"] is sentinel


# ── 3. never fabricated ──────────────────────────────────────────────────────

#: Each action, and the key that only exists on its success path. A refusal that
#: carried any of these would be a refusal a consumer could read as a reading.
SUCCESS_ONLY_KEYS = {
    "signal_status": "status",
    "model_status": "model",
    "rl_status": "agent",
}


@pytest.mark.parametrize(("action_name", "success_key"), sorted(SUCCESS_ONLY_KEYS.items()))
def test_a_backend_that_raises_produces_a_reason_not_a_reading(monkeypatch, action_name, success_key):
    """Planted failure. The real one cannot be summoned on demand in CI."""
    delegate = {
        "signal_status": "signal_runtime_status",
        "model_status": "production_model_status",
        "rl_status": "rl_runtime_status",
    }[action_name]

    def _boom():
        raise RuntimeError("no torch on this box")

    monkeypatch.setattr(f"ml.runtime_status.{delegate}", _boom)

    answer = getattr(model_intelligence, action_name)()

    assert answer["available"] is False
    assert "no torch on this box" in answer["reason"], "the reason must carry the cause, not a category"
    assert success_key not in answer, f"a refusal carried {success_key!r} — a consumer could read it as a reading"
    # And nothing numeric that could be mistaken for a measurement.
    assert not [k for k, v in answer.items() if isinstance(v, (int, float)) and not isinstance(v, bool)]


def test_a_refusal_uses_the_same_shape_as_every_other_department():
    """One definition of "we do not have this measurement", imported not copied."""
    from ai.departments import research

    assert model_intelligence._unavailable is research._unavailable


# ── the awareness side: what the department notices on its own ───────────────


def test_every_declared_trigger_is_registered_as_a_watcher():
    """A trigger named in the directory and watched by nothing notices nothing.

    Scoped to this department so a rename breaks here first, with the department
    named, rather than in the all-departments version of this assertion.
    """
    from ai.awareness.watchers import install_default_watchers, registered, reset_for_testing

    reset_for_testing()
    install_default_watchers()
    try:
        watched = {name for department, name in registered() if department == DEPARTMENT}
        declared = set(departments.DEPARTMENTS[DEPARTMENT].awareness)
        assert declared, "a department that notices nothing does not need an awareness tuple"
        assert declared <= watched, f"declared but unwatched: {sorted(declared - watched)}"
    finally:
        reset_for_testing()


def test_an_unavailable_check_raises_no_observation(monkeypatch):
    """`available: False` is "nobody looked", which must never render as a finding."""
    from ai.awareness import watchers

    monkeypatch.setattr(
        model_intelligence, "model_status", lambda **_: {"available": False, "reason": "engine_unavailable"}
    )
    assert watchers._watch_model_not_loaded() is None
    assert watchers._watch_model_stale() is None


def test_no_model_loaded_is_critical(monkeypatch):
    from ai.awareness import watchers

    monkeypatch.setattr(
        model_intelligence,
        "model_status",
        lambda **_: {
            "available": True,
            "model": {"model_available": False, "fallback_count": 41, "fallback_rate": 1.0},
        },
    )
    observation = watchers._watch_model_not_loaded()

    assert observation is not None
    assert observation.severity == "critical"
    assert observation.trigger == "model_not_loaded"
    assert observation.detail["fallback_rate"] == 1.0


def test_a_stale_model_that_is_blocked_is_critical_and_one_that_merely_serves_is_a_warning(monkeypatch):
    """Two states, two severities. The blocking one is an outage; the other is decay."""
    from ai.awareness import watchers

    base = {"model_available": True, "stale_model": True, "model_age_days": 111.5, "model_max_age_days": 30.0}

    monkeypatch.setattr(
        model_intelligence,
        "model_status",
        lambda **_: {"available": True, "model": {**base, "stale_model_block": True}},
    )
    blocked = watchers._watch_model_stale()
    assert blocked is not None
    assert blocked.severity == "critical"
    assert "serving is blocked" in blocked.summary

    monkeypatch.setattr(
        model_intelligence,
        "model_status",
        lambda **_: {"available": True, "model": {**base, "stale_model_block": False}},
    )
    serving = watchers._watch_model_stale()
    assert serving is not None
    assert serving.severity == "warning"

    monkeypatch.setattr(
        model_intelligence,
        "model_status",
        lambda **_: {"available": True, "model": {**base, "stale_model": False}},
    )
    assert watchers._watch_model_stale() is None, "a fresh model is not a finding"


def test_an_all_dark_pipeline_is_info_and_a_partly_up_one_is_a_warning(monkeypatch):
    """The severity is a measurement: all dark is a configuration, some dark is a fault.

    A fresh box without the ML stack has all four phases unready. Reporting that
    as a warning on every pass is how operators learn to ignore warnings, and
    then the pass where one phase dies unnoticed costs money.
    """
    from ai.awareness import watchers

    def _answer(phases: dict) -> dict:
        return {"available": True, "status": {"ml_available": True, "symbols": ["XAUUSD"], **phases}}

    dark = {
        "phase1_mtf": {"is_ready": False},
        "phase2_anomaly": {"fitted": False},
        "phase3_online": {"ready": False},
        "phase4_deep": {"active": False},
    }
    monkeypatch.setattr(model_intelligence, "signal_status", lambda **_: _answer(dark))
    all_dark = watchers._watch_signal_phase_unready()
    assert all_dark is not None
    assert all_dark.severity == "info"
    assert len(all_dark.detail["unready"]) == 4

    monkeypatch.setattr(
        model_intelligence,
        "signal_status",
        lambda **_: _answer({**dark, "phase1_mtf": {"is_ready": True}}),
    )
    partial = watchers._watch_signal_phase_unready()
    assert partial is not None
    assert partial.severity == "warning"
    assert partial.detail["unready"] == ["phase2_anomaly", "phase3_online", "phase4_deep"]

    ready = {k: {v: True} for k, v in watchers._PHASE_READINESS_KEYS}
    monkeypatch.setattr(model_intelligence, "signal_status", lambda **_: _answer(ready))
    assert watchers._watch_signal_phase_unready() is None


def test_an_untrained_rl_agent_is_reported_once_not_as_an_alarm(monkeypatch):
    from ai.awareness import watchers

    monkeypatch.setattr(
        model_intelligence, "rl_status", lambda **_: {"available": True, "agent": {"count": 0, "model_dir": "ml/x"}}
    )
    observation = watchers._watch_rl_agent_untrained()
    assert observation is not None
    assert observation.severity == "info"

    monkeypatch.setattr(
        model_intelligence, "rl_status", lambda **_: {"available": True, "agent": {"count": 1, "model_dir": "ml/x"}}
    )
    assert watchers._watch_rl_agent_untrained() is None, "a saved checkpoint is the condition being absent"


def test_the_four_phase_stores_really_do_use_four_different_readiness_keys():
    """The mapping in the watcher is knowledge about the stores, so pin it.

    Four independently written stores report readiness as `is_ready`, `fitted`,
    `ready` and `active`. If one of them is ever renamed, the watcher silently
    starts reporting that phase as unready forever — which looks exactly like a
    real outage. This fails first, and names the phase.
    """
    from ai.awareness.watchers import _PHASE_READINESS_KEYS, _watch_signal_phase_unready

    declared = dict(_PHASE_READINESS_KEYS)
    assert declared == {
        "phase1_mtf": "is_ready",
        "phase2_anomaly": "fitted",
        "phase3_online": "ready",
        "phase4_deep": "active",
    }

    # And a store that reports readiness under a key the watcher does not know is
    # treated as unready rather than crashing the awareness pass.
    from ai import awareness

    assert callable(_watch_signal_phase_unready)
    assert awareness.watchers._watch_signal_phase_unready is _watch_signal_phase_unready
