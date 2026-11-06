"""Live currency exposure against the 40% group limit, read by risk_compliance.

Spec §4 "live exposure vs rules". The status is the gate's arithmetic on the
open book. An unmeasured position or unknown equity is reported as unknown,
never as a pass.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.awareness import watchers
from ai.departments import risk_compliance as rc
from risk.manager import RiskManager


def _pos(pid: str, symbol: str, qty: float, price: float | None) -> dict:
    return {"id": pid, "symbol": symbol, "quantity": qty, "current_price": price}


def test_group_within_limit_is_reported_without_a_breach():
    # EUR notional 1.1 * 20,000 = 22,000 against equity 100,000 -> 22%, under 40%.
    status = rc.currency_exposure(positions=[_pos("a", "EURUSD", 20_000, 1.1)], equity=100_000)
    assert status["available"] is True
    assert status["breaches"] == []
    assert status["groups"]["EUR"]["share_of_equity"] == pytest.approx(0.22)


def test_group_over_limit_is_a_breach():
    # EUR notional 1.1 * 50,000 = 55,000 against 100,000 -> 55%, over 40%.
    status = rc.currency_exposure(positions=[_pos("a", "EURUSD", 50_000, 1.1)], equity=100_000)
    assert status["breaches"] == ["EUR"]


def test_exposure_adds_up_across_pairs_sharing_a_base():
    # EURUSD 25,000*1.1 = 27,500 plus EURGBP 20,000*0.86 = 17,200 -> 44,700, over 40%.
    status = rc.currency_exposure(
        positions=[_pos("a", "EURUSD", 25_000, 1.1), _pos("b", "EURGBP", 20_000, 0.86)],
        equity=100_000,
    )
    assert status["breaches"] == ["EUR"]
    assert status["groups"]["EUR"]["exposure"] == pytest.approx(44_700.0)


def test_metals_are_listed_not_limited():
    status = rc.currency_exposure(positions=[_pos("g", "XAUUSD", 100, 2000.0)], equity=100_000)
    assert status["breaches"] == []
    assert "g" in status["non_fx_positions"]
    assert status["groups"] == {}


def test_an_unpriced_position_makes_exposure_unknown_not_passing():
    status = rc.currency_exposure(positions=[_pos("p", "EURUSD", 50_000, None)], equity=100_000)
    assert status["available"] is False
    assert status["reason"] == "positions_unmeasured"
    assert status["unmeasured"] == ["p"]


def test_unknown_equity_is_unknown():
    no_equity = SimpleNamespace(open_positions=[], account_equity=None)
    status = rc.currency_exposure(risk_manager=no_equity, positions=[_pos("a", "EURUSD", 1, 1.0)], equity=None)
    assert status == {"available": False, "reason": "equity_unmeasured"}


@pytest.mark.parametrize("bad", [0, -5.0, float("nan"), float("inf"), True])
def test_non_positive_or_non_finite_equity_is_unknown(bad):
    assert rc.currency_exposure(positions=[], equity=bad)["available"] is False


def test_no_position_source_is_unavailable():
    no_positions = SimpleNamespace(open_positions=None, account_equity=100_000.0)
    assert rc.currency_exposure(risk_manager=no_positions) == {
        "available": False,
        "reason": "positions_unavailable",
    }


def test_limit_is_the_gate_limit_by_default():
    from risk.currency_exposure import MAX_CURRENCY_EXPOSURE_PCT

    status = rc.currency_exposure(positions=[], equity=100_000)
    assert status["available"] is True and status["breaches"] == []
    assert (
        rc.currency_exposure(positions=[_pos("a", "EURUSD", 1, 1.0)], equity=100_000)["limit_pct"]
        == MAX_CURRENCY_EXPOSURE_PCT
    )


def test_equity_comes_from_the_risk_manager_when_not_passed():
    manager = SimpleNamespace(open_positions=[_pos("a", "EURUSD", 50_000, 1.1)], account_equity=100_000.0)
    status = rc.currency_exposure(risk_manager=manager)
    assert status["breaches"] == ["EUR"]


# ── watcher ──────────────────────────────────────────────────────────────────


def test_watcher_fires_on_a_breach(monkeypatch):
    monkeypatch.setattr(
        rc,
        "currency_exposure",
        lambda **_: {"available": True, "breaches": ["EUR"], "limit_pct": 0.4, "groups": {}, "equity": 100.0},
    )
    obs = watchers._watch_currency_exposure()
    assert obs is not None
    assert obs.department == "risk_compliance"
    assert obs.trigger == "currency_exposure_breached"
    assert "EUR" in obs.summary


@pytest.mark.parametrize(
    "status",
    [
        {"available": True, "breaches": []},
        {"available": False, "reason": "equity_unmeasured"},
    ],
)
def test_watcher_is_silent_when_there_is_no_breach_or_no_measurement(monkeypatch, status):
    monkeypatch.setattr(rc, "currency_exposure", lambda **_: status)
    assert watchers._watch_currency_exposure() is None


def test_watcher_is_registered_for_risk_compliance():
    watchers.install_default_watchers()
    assert ("risk_compliance", "currency_exposure") in watchers.registered()


# ── risk manager ─────────────────────────────────────────────────────────────


def test_risk_manager_exposes_equity_read_only():
    rm = object.__new__(RiskManager)
    rm._state = SimpleNamespace(account_equity=1234.5)
    assert rm.account_equity == 1234.5
    with pytest.raises(AttributeError):
        rm.account_equity = 1.0  # read-only


def test_risk_manager_equity_is_none_before_state_is_set():
    rm = object.__new__(RiskManager)
    assert rm.account_equity is None
