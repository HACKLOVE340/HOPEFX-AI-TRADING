"""D2: one user's personal paper loss tripped the GLOBAL kill switch.

`api/trading.py::_risk_authority_for` gives each isolated paper account its own
`RiskManager`. Its auto-halt called `RiskManager._halt_trading`, which always
activates the process-wide kill switch, so one trader's own daily-loss breach
refused every other account with 503.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


class _Switch:
    def __init__(self):
        self.reasons: list[str] = []

    def is_active(self):
        return bool(self.reasons)

    def activate(self, reason=""):
        self.reasons.append(reason)


@pytest.fixture
def switch(monkeypatch):
    import kill_switch

    s = _Switch()
    monkeypatch.setattr(kill_switch, "get_kill_switch", lambda: s)
    return s


def test_a_personal_account_halt_does_not_trip_the_global_switch(switch):
    from risk.manager import RiskManager

    personal = RiskManager(initial_balance=10_000.0, account_scope="user-1")
    personal._halt_trading("auto_halt:daily_loss=6%>=5%")
    assert personal._halt is True, "the account's own manager must still halt"
    assert switch.reasons == []


def test_the_platform_manager_still_trips_the_global_switch(switch):
    from risk.manager import RiskManager

    RiskManager(initial_balance=10_000.0)._halt_trading("auto_halt:drawdown")
    assert switch.reasons == ["risk_manager:auto_halt:drawdown"]


def test_the_route_builds_personal_managers_with_the_account_scope():
    import inspect

    import api.trading as t

    src = inspect.getsource(t._risk_authority_for)
    assert "account_scope=" in src


def test_a_halted_personal_account_is_refused_by_the_route(switch, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from fastapi import HTTPException

    import api.trading as t
    from risk.manager import RiskManager

    platform = RiskManager(initial_balance=10_000.0)
    personal = RiskManager(initial_balance=10_000.0, account_scope="user-1")
    personal._halt_trading("auto_halt:daily_loss")
    broker = SimpleNamespace(initial_balance=10_000.0, _personal_risk_manager=personal)
    resolution = SimpleNamespace(isolated=True, broker=broker, user_id="user-1")
    monkeypatch.setattr(t, "app_state", SimpleNamespace(risk_manager=platform))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(t._risk_authority_for(resolution, []))
    assert exc.value.status_code == 403
    assert switch.reasons == []
    assert platform._halt is False
