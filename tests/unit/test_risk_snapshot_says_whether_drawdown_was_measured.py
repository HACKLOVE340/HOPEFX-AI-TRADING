"""``max_drawdown`` is 0.0 both for a flat equity curve and for no curve at all.

``get_account_risk_snapshot`` reports ``max_drawdown: 0.0`` when the broker has
fewer than two equity readings, the same value as a measured flat account. The
assistant's risk card reads this route and would show "Max drawdown 0%" for an
account whose drawdown was never measured. ``drawdown_measured`` says which.
The broker below is a SYNTHETIC stand-in; its figures are invented.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api import trading
from api.auth import TokenPayload


def _broker(history):
    class SyntheticBroker:
        async def get_account_info(self):
            return SimpleNamespace(account_id="synthetic", balance=1_000.0, equity=1_000.0)

        async def get_positions(self):
            return []

        def get_equity_history(self):
            return history

    return SyntheticBroker()


async def _value(value):
    return value


@pytest.mark.unit
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("history", "measured"), [([], False), ([(1, 1_000.0)], False), ([(1, 1_000.0), (2, 1_000.0)], True)]
)
async def test_the_snapshot_says_whether_drawdown_was_measured(monkeypatch, history, measured):
    resolution = SimpleNamespace(broker=_broker(history), isolated=True, reason=None)
    monkeypatch.setattr(trading, "_resolve_account", lambda _sub: _value(resolution))
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: None)
    snapshot = await trading.get_account_risk_snapshot(TokenPayload(sub="synthetic-user", role="trader"))
    assert snapshot["max_drawdown"] == 0.0
    assert snapshot["drawdown_measured"] is measured
