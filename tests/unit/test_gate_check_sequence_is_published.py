"""The pre-trade gate's published check sequence must be the sequence it runs.

`GET /api/trading/risk-limits` tells a trader which checks stand between the ticket
and a fill.  That answer is only worth anything while the list it publishes is the
list the gate actually runs, so the gate now proves it: `GATE_CHECKS` is the
published contract and `PreTradeGate.check()` raises `RiskManagerError` (blocking
the order) when the names it ran are not that tuple.

Three properties are asserted here, each with the defect it catches:

1. a real gate run over a permissive risk manager reports exactly `GATE_CHECKS`,
   in order — catches a check being added, removed or reordered without updating
   the published list;
2. a check that silently disappears raises — catches the "one check stopped
   running and nobody noticed" case, which is invisible in any test that only
   asserts the passing path;
3. an unrecognised check name raises — catches an unnamed/ad-hoc check being
   inserted, which would make the published list describe a different gate.

The failure message must name both sequences: the operator's next action is to
reconcile the list, and that is impossible if the error only says "mismatch".
"""

from __future__ import annotations

import pytest

from risk.manager import RiskConfig, RiskManager
from risk.pre_trade_gate import GATE_CHECKS, GateOrder, PreTradeGate, RiskManagerError


def _permissive_gate() -> PreTradeGate:
    """A real gate over a real risk manager — no stubs, so the sequence is the shipped one."""
    manager = RiskManager(config=RiskConfig(), initial_balance=100_000.0)
    return PreTradeGate(manager)


def _order() -> GateOrder:
    return GateOrder(symbol="EURUSD", side="BUY", quantity=0.1, price=1.08, strategy_id="test")


def test_the_published_sequence_is_what_runs() -> None:
    result = _permissive_gate().check(_order())

    assert tuple(result.checks_passed) == GATE_CHECKS
    assert len(GATE_CHECKS) == 12, (
        "Twelve checks run: the original eleven plus `currency_exposure`, inserted "
        "after `position_size` (the owner's per-currency gross-exposure decision). "
        "If this count changed, the published list and the comment blocks both need "
        "updating together."
    )


def test_a_check_that_stops_running_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected defect: `loss_streak` no longer runs (e.g. the call was deleted)."""
    original = PreTradeGate._run_check

    def _dropping(self, name, fn, checks_passed):
        if name == "loss_streak":
            return
        return original(self, name, fn, checks_passed)

    monkeypatch.setattr(PreTradeGate, "_run_check", _dropping)

    with pytest.raises(RiskManagerError) as excinfo:
        _permissive_gate().check(_order())

    message = str(excinfo.value)
    assert "loss_streak" in message, f"the error must name the missing check, got: {message}"
    assert "GATE_CHECKS" in message, f"the error must point at the published list, got: {message}"


def test_an_unnamed_check_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected defect: an extra check runs that the published list does not mention."""
    original = PreTradeGate._run_check

    def _extra(self, name, fn, checks_passed):
        result = original(self, name, fn, checks_passed)
        checks_passed.append("bonus_check")
        return result

    monkeypatch.setattr(PreTradeGate, "_run_check", _extra)

    with pytest.raises(RiskManagerError) as excinfo:
        _permissive_gate().check(_order())

    assert "bonus_check" in str(excinfo.value)


def test_a_reordered_sequence_is_caught(monkeypatch: pytest.MonkeyPatch) -> None:
    """Injected defect: two checks swap places — same names, different order."""
    original = PreTradeGate._run_check

    def _reordering(self, name, fn, checks_passed):
        result = original(self, name, fn, checks_passed)
        if len(checks_passed) == len(GATE_CHECKS):
            checks_passed[0], checks_passed[1] = checks_passed[1], checks_passed[0]
        return result

    monkeypatch.setattr(PreTradeGate, "_run_check", _reordering)

    with pytest.raises(RiskManagerError):
        _permissive_gate().check(_order())


def test_the_published_list_has_no_duplicates_and_names_are_snake_case() -> None:
    """The names are reported verbatim by the API, so they are part of the wire format."""
    assert len(set(GATE_CHECKS)) == len(GATE_CHECKS)
    assert all(name == name.lower() and " " not in name for name in GATE_CHECKS)
