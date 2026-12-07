"""Lifting a risk halt through ``/authority/execute`` needs the operator-held token.

``POST /api/kill-switch/deactivate`` (and the nuclear/admin resume routes) require
``HOPEFX_KILL_SWITCH_TOKEN``, so a compromised session alone cannot resume trading. The
dispatcher's ``deactivate_kill_switch`` handler cleared the RiskManager halt with no such
check, and a superadmin can self-issue the approval that reaches it (Greptile P2, PR 420).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from api.action_dispatcher import ActionDispatchError, ActionDispatcher, _handler_deactivate_kill_switch

TOKEN = "operator-held-secret"  # pragma: allowlist secret


@pytest.fixture
def dispatcher():
    d = ActionDispatcher()
    d.register("deactivate_kill_switch", _handler_deactivate_kill_switch)
    return d


def _run(d, args, monkeypatch, env_token=TOKEN):
    rm = MagicMock()
    if env_token is None:
        monkeypatch.delenv("HOPEFX_KILL_SWITCH_TOKEN", raising=False)
    else:
        monkeypatch.setenv("HOPEFX_KILL_SWITCH_TOKEN", env_token)
    with patch("risk.manager.get_risk_manager", return_value=rm):
        try:
            out = d.dispatch("deactivate_kill_switch", operator_id="op", action_args=args)
        except ActionDispatchError as exc:
            return rm, exc
    return rm, out


def test_no_token_supplied_leaves_the_halt_in_place(dispatcher, monkeypatch):
    rm, out = _run(dispatcher, {"reason": "resume"}, monkeypatch)
    assert isinstance(out, ActionDispatchError)
    rm.deactivate_kill_switch.assert_not_called()


def test_wrong_token_leaves_the_halt_in_place(dispatcher, monkeypatch):
    rm, out = _run(dispatcher, {"deactivation_token": "guess"}, monkeypatch)
    assert isinstance(out, ActionDispatchError)
    rm.deactivate_kill_switch.assert_not_called()


def test_no_configured_token_means_nothing_can_lift_the_halt_here(dispatcher, monkeypatch):
    rm, out = _run(dispatcher, {"deactivation_token": ""}, monkeypatch, env_token=None)
    assert isinstance(out, ActionDispatchError)
    rm.deactivate_kill_switch.assert_not_called()


def test_correct_token_lifts_the_halt_and_is_not_echoed(dispatcher, monkeypatch):
    rm, out = _run(dispatcher, {"deactivation_token": TOKEN, "reason": "resume"}, monkeypatch)
    assert not isinstance(out, ActionDispatchError)
    rm.deactivate_kill_switch.assert_called_once_with(reason="resume")
    assert TOKEN not in repr(out) and TOKEN not in repr(dispatcher.get_audit())
