"""F-D17: the paper /account fallback reported unmeasured aggregates as 0.0.

With fewer than 10 closed trades there is no return series to compute CVaR from,
yet `cvar_95` stayed at its 0.0 seed -- a claim of zero tail risk. Open risk
had the same seed when it could not be computed.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


def _run(monkeypatch, closed_pnls, open_positions):
    import api.trading as t
    import database.async_connection as ac
    import database.repositories.position_repository as pr
    import database.repositories.trade_repository as tr

    class Pool:
        @asynccontextmanager
        async def session(self):
            yield object()

    trades = [SimpleNamespace(status="closed", realized_pnl=p, exit_time=None) for p in closed_pnls]

    class TR:
        async def get_by_user(self, db, user_id, limit):
            return trades

    class PR:
        async def get_open_positions(self, db, user_id, symbol):
            return open_positions

    monkeypatch.setattr(ac, "_default_pool", Pool(), raising=False)
    monkeypatch.setattr(tr, "TradeRepository", TR)
    monkeypatch.setattr(pr, "PositionRepository", PR)
    monkeypatch.setattr(t, "app_state", SimpleNamespace(broker=None))

    async def resolve(sub):
        return SimpleNamespace(isolated=False)

    async def broker_call(sub, method, *a, **k):
        return [] if method == "get_positions" else None

    monkeypatch.setattr(t, "_resolve_account", resolve)
    monkeypatch.setattr(t, "_user_broker_call", broker_call)
    monkeypatch.setattr(t, "_get_kill_switch", lambda: None)
    return asyncio.run(t.get_account(user=SimpleNamespace(sub="u1", role="trader")))


def test_cvar_with_too_few_trades_is_unknown_not_zero(monkeypatch):
    out = _run(monkeypatch, [10.0, -5.0, 3.0], [])
    assert out["cvar_95"] is None


def test_open_risk_with_no_open_positions_is_a_measured_zero(monkeypatch):
    out = _run(monkeypatch, [], [])
    assert out["open_risk_pct"] == 0.0


def test_open_risk_that_cannot_be_computed_is_unknown(monkeypatch):
    pos = SimpleNamespace(quantity=1.0, entry_price=2000.0, unrealized_pnl=0.0)
    # Equity <= 0 makes the open-risk ratio uncomputable.
    out = _run(monkeypatch, [-200_000.0], [pos])
    assert out["open_risk_pct"] is None
